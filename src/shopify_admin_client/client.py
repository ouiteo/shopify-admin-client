import asyncio
import csv
import json
import logging
import os
import re
import uuid
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from io import StringIO
from types import TracebackType
from typing import Any, Literal, Self, cast
from urllib.parse import urlencode

import httpx
from graphql_query import Argument, Field, Operation, Query, Variable
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .exceptions import (
    BulkMutationInProgress,
    BulkOperationError,
    BulkQueryInProgress,
    CollectionReorderUserError,
    ForbiddenException,
    InternalServerErrorException,
    MetafieldUserError,
    MissingScopeError,
    QueryError,
    ReorderOutcomeUnknownError,
    RetriableException,
    ShopifyClientError,
    ShopifyQLUnavailableError,
    ShopifyTimeoutException,
    ShopUnavailableException,
    ThrottledException,
    TokenExpiredException,
    TokenGrantRejected,
    UserError,
)
from .queries import (
    bulk_operation_run_query,
    cancel_bulk_operation,
    cancel_subscription_query,
    collection_reorder_products_mutation,
    collection_source_selections_query,
    collection_sources_query,
    collection_update_sources_mutation,
    create_manual_collection_mutation,
    create_subscription_query,
    delete_collection_query,
    duplicate_collection_mutation,
    entity_count_query,
    get_bulk_mutation_query,
    get_bulk_operation_query,
    get_bulk_sub_query,
    get_metafield_definition_create_query,
    get_metafield_definition_delete_query,
    get_metafield_definitions_query,
    get_metafield_delete_mutation,
    get_metafield_update_mutation,
    get_paginated_query,
    get_shop_info_query,
    get_stage_mutation_query,
    get_subscription_query,
    get_url_redirect_import_mutation,
    get_url_redirect_import_submit_mutation,
    get_webhook_subscription_create_query,
    get_webhook_subscription_delete_query,
    inventory_item_update_mutation,
    list_access_scopes_query,
    list_active_subscriptions_query,
    metaobject_create_mutation,
    metaobject_delete_mutation,
    metaobject_update_mutation,
    metaobjects_query,
    product_update_mutation,
    product_variants_bulk_reorder_mutation,
    product_variants_bulk_update_mutation,
    publishable_publish_mutation,
    publishable_unpublish_mutation,
    recent_bulk_operations,
    tags_add_mutation,
    tags_remove_mutation,
    update_collection_mutation,
)
from .types import (
    AccessTokenResponse,
    BulkOperation,
    ChargeData,
    CollectionInput,
    CompareAndSetResult,
    DeletedMetafield,
    FieldsT,
    HttpMethod,
    JobResult,
    MetafieldDefinitionResult,
    MetafieldIdentifierInput,
    MetafieldInput,
    MetafieldOwnerType,
    MetafieldResult,
    MetaobjectField,
    MetaobjectResult,
    MimeType,
    MoveInput,
    RedirectRow,
    ShopifyEntityCounts,
    ShopifyqlColumn,
    ShopifyqlResult,
    ShopifyResource,
    ShopifyWebhookTopic,
    ShopInfoResult,
    SubscriptionResult,
    VariantPositionInput,
    WebhookSubscriptionInput,
    WebhookSubscriptionResult,
)
from .utils import chunker, find_connection, get_error_codes, normalize_shop_domain

logger = logging.getLogger(__name__)


BULK_IN_PROGRESS_CODE = "OPERATION_IN_PROGRESS"
# Per app, per shop, per operation type (API 2026-01+).
MAX_CONCURRENT_BULK_OPERATIONS = 5


def _shopify_proxy() -> str | None:
    """A proxy for Shopify's API only, leaving the process's other traffic alone."""
    return os.environ.get("SHOPIFY_PROXY") or None


def _bulk_in_progress(user_errors: list[dict[str, Any]]) -> bool:
    """A bulk submit rejected because the concurrency limit is full for this shop+app.

    Shopify reports it as a userError code rather than an HTTP error, and only
    after the staged upload — so it slips past the pre-submit ``is_bulk_job_running``
    check when two callers race. Callers retry on ``Bulk*InProgress``; surfacing
    contention this way keeps the racing loser retriable instead of hard-failing.
    """
    return any(error.get("code") == BULK_IN_PROGRESS_CODE for error in user_errors)


# Cloudflare 52x: transient origin-side failures, same retriable class as the 5xx above.
CLOUDFLARE_ORIGIN_ERRORS = [520, 521, 522, 523, 524]

retry_on_status = [
    HTTPStatus.TOO_MANY_REQUESTS.value,
    HTTPStatus.BAD_GATEWAY.value,
    HTTPStatus.SERVICE_UNAVAILABLE.value,
    HTTPStatus.GATEWAY_TIMEOUT.value,
    HTTPStatus.INTERNAL_SERVER_ERROR.value,
    *CLOUDFLARE_ORIGIN_ERRORS,
]
shop_unavailable_status = [
    HTTPStatus.PAYMENT_REQUIRED.value,
    HTTPStatus.NOT_FOUND.value,
    HTTPStatus.LOCKED.value,
]


# Returns a new access token.
TokenRefreshCallback = Callable[[], Awaitable[str]]


METAFIELD_SET_MAX_BATCH = 25
COLLECTION_SELECTIONS_MAX_BATCH = 250
METAFIELD_DELETE_MAX_BATCH = 250


def _metafield_input_payload(metafield: MetafieldInput) -> dict[str, Any]:
    """Drop ``compareDigest`` unless the caller set it explicitly.

    Sending ``compareDigest: null`` turns a write into a claim-only-if-absent, so a
    defaulted value must not reach the wire — only an explicit one does.
    """
    payload = metafield.model_dump()
    if "compareDigest" not in metafield.model_fields_set:
        payload.pop("compareDigest", None)
    return payload


SHOPIFY_ADMIN_API_VERSION = "2026-10"
OFFLINE_ACCESS_TOKEN_TYPE = "urn:shopify:params:oauth:token-type:offline-access-token"
NON_EXPIRING_TOKEN_REJECTED = "Non-expiring access tokens are no longer accepted"
OAUTH_ERROR_PATTERN = re.compile(r"Oauth error\s+([\w-]+)\s*:\s*([^<\r\n]+)", re.IGNORECASE)


def _token_grant_rejection_details(response: httpx.Response) -> tuple[str | None, str | None]:
    """Read the OAuth error code and description from a rejected token grant.

    Shopify usually replies with JSON, but can serve an HTML error page whose visible
    message reads ``Oauth error invalid_grant: <description>``.
    """
    error_code: str | None = None
    error_description: str | None = None
    try:
        body = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        body = None
    if isinstance(body, dict):
        code = body.get("error")
        description = body.get("error_description")
        error_code = code if isinstance(code, str) else None
        error_description = description if isinstance(description, str) else None

    if error_code is None or error_description is None:
        match = OAUTH_ERROR_PATTERN.search(response.text)
        if match:
            error_code = error_code or match.group(1)
            error_description = error_description or match.group(2).strip()
    return error_code, error_description


def _own_sources(collection: dict[str, Any]) -> list[dict[str, Any]]:
    """The sources that pick products for this collection alone. Other kinds have no ``shareable``."""
    return [s for s in collection["sources"] if s.get("shareable") is False and s["targetType"] == "PRODUCTS"]


def _hand_picked_source_id(sources: list[dict[str, Any]]) -> str | None:
    return next((source["id"] for source in sources if not source["inclusion"]["conditions"]), None)


def _selection_change(source_id: str, change: str, selections: list[dict[str, str]]) -> dict[str, Any]:
    return {"sourcesToUpdate": [{"condition": {"id": source_id, "inclusion": {change: selections}}}]}


class ShopifyClient:
    def __init__(
        self,
        shop_name: str,
        access_token: str,
        version: str = SHOPIFY_ADMIN_API_VERSION,
        timeout: float = 60.0,
        token_refresh_callback: TokenRefreshCallback | None = None,
    ) -> None:
        """
        Args:
            shop_name: "my-shop" or "my-shop.myshopify.com".
            access_token: An Admin API access token.
            version: The Admin API version to call.
            timeout: Seconds to wait on each request.
            token_refresh_callback: Called when Shopify answers 401. Returns a new token, and the request is sent again.
        """
        domain = normalize_shop_domain(shop_name)
        self.shop_name = domain.removesuffix(".myshopify.com")
        self.access_token = access_token
        self.version = version
        self._timeout = timeout
        self._token_refresh_callback = token_refresh_callback
        self._refresh_lock = asyncio.Lock()
        self.base_url = f"https://{domain}/admin/api/{version}/graphql.json"
        self.session = httpx.AsyncClient(
            proxy=_shopify_proxy(),
            timeout=httpx.Timeout(timeout),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Shopify-Access-Token": access_token,
            },
        )

    async def __aenter__(self) -> Self:
        await self.session.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_value: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        await self.session.__aexit__(exc_type, exc_value, traceback)

    async def _refresh_token(self, callback: TokenRefreshCallback, rejected: str) -> None:
        """Replace a rejected token, once however many requests it was rejected for."""
        async with self._refresh_lock:
            if self.access_token != rejected:
                return
            self.access_token = await callback()
            self.session.headers["X-Shopify-Access-Token"] = self.access_token

    @staticmethod
    def generate_redirect_url(client_id: str, scopes: list[str], store: str, state: str, redirect_uri: str) -> str:
        return f"https://{normalize_shop_domain(store)}/admin/oauth/authorize?" + urlencode(
            {
                "client_id": client_id,
                "scope": ",".join(scopes),
                "redirect_uri": redirect_uri,
                "state": state,
            }
        )

    @staticmethod
    async def _token_grant(store: str, client_id: str, client_secret: str, **grant: str) -> AccessTokenResponse:
        """POST a grant to Shopify's token endpoint, which every grant type shares.

        A 400/401 means the grant itself is dead (used or expired refresh token, retired subject token,
        spent code) and raises ``TokenGrantRejected``; other failures raise ``httpx.HTTPStatusError``.
        """
        url = f"https://{normalize_shop_domain(store)}/admin/oauth/access_token"
        async with httpx.AsyncClient(proxy=_shopify_proxy(), timeout=30) as client:
            response = await client.post(url, json={"client_id": client_id, "client_secret": client_secret, **grant})
        if response.status_code in (HTTPStatus.BAD_REQUEST.value, HTTPStatus.UNAUTHORIZED.value):
            error_code, error_description = _token_grant_rejection_details(response)
            raise TokenGrantRejected(
                f"Token grant rejected for {store}: {response.text}",
                status_code=response.status_code,
                error_code=error_code,
                error_description=error_description,
            )
        response.raise_for_status()
        return cast(AccessTokenResponse, response.json())

    @classmethod
    async def exchange_code(cls, store: str, code: str, client_id: str, client_secret: str) -> AccessTokenResponse:
        """Exchange an authorization code for an expiring offline token pair."""
        return await cls._token_grant(store, client_id, client_secret, code=code, expiring="1")

    @classmethod
    async def refresh_access_token(
        cls, store: str, refresh_token: str, client_id: str, client_secret: str
    ) -> AccessTokenResponse:
        """Refresh an expiring offline token. Shopify rotates the refresh token, so store the new one."""
        return await cls._token_grant(
            store, client_id, client_secret, grant_type="refresh_token", refresh_token=refresh_token
        )

    @classmethod
    async def migrate_to_expiring_token(
        cls, store: str, access_token: str, client_id: str, client_secret: str
    ) -> AccessTokenResponse:
        """Exchange a non-expiring offline token for an expiring pair.

        Irreversible: Shopify retires the old token for the Admin API. Repeating the call with the same
        old token within seven days returns the same pair, so a lost response is recoverable.
        """
        return await cls._token_grant(
            store,
            client_id,
            client_secret,
            grant_type="urn:ietf:params:oauth:grant-type:token-exchange",
            subject_token=access_token,
            subject_token_type=OFFLINE_ACCESS_TOKEN_TYPE,
            requested_token_type=OFFLINE_ACCESS_TOKEN_TYPE,
            expiring="1",
        )

    def _check_response_status(self, response: httpx.Response) -> None:
        """Raise on non-success HTTP status codes (except 401 which is handled by the caller)."""
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS.value:
            raise ThrottledException(f"retrying http {response.status_code}")
        if response.status_code in retry_on_status:
            raise RetriableException(f"retrying http {response.status_code}")
        if response.status_code in shop_unavailable_status:
            raise ShopUnavailableException(f"Shop not available : {self.base_url}")
        if response.status_code == HTTPStatus.FORBIDDEN.value:
            # From 1 April 2027 Shopify refuses non-expiring tokens with a 403; that's a token problem to
            # reconnect, not a missing scope.
            if NON_EXPIRING_TOKEN_REJECTED in response.text:
                raise TokenExpiredException(f"Non-expiring token rejected : {self.base_url}")
            raise ForbiddenException(f"Forbidden : {self.base_url}")
        if response.status_code >= 400:
            logger.error("Shopify %d for %s: %s", response.status_code, self.base_url, response.text)
        response.raise_for_status()

    def _log_query_cost(self, query: Operation, data: dict[str, Any]) -> None:
        """Log the query cost Shopify reports with every Admin GraphQL response.

        ``requestedQueryCost`` is what the query asked for, ``actualQueryCost`` what
        it was charged, and the throttle balance the remaining headroom.
        """
        cost = (data.get("extensions") or {}).get("cost") or {}
        if not cost:
            return
        throttle = cost.get("throttleStatus") or {}
        logger.info(
            "graphql_cost shop=%s operation=%s requested=%s actual=%s available=%s",
            self.shop_name,
            getattr(query, "name", None) or "anonymous",
            cost.get("requestedQueryCost"),
            cost.get("actualQueryCost"),
            throttle.get("currentlyAvailable"),
            extra={
                "shop": self.shop_name,
                "operation": getattr(query, "name", None) or "anonymous",
                "requested": cost.get("requestedQueryCost"),
                "actual": cost.get("actualQueryCost"),
                "available": throttle.get("currentlyAvailable"),
            },
        )

    @staticmethod
    def _check_graphql_errors(data: dict[str, Any]) -> None:
        """Raise on GraphQL-level error codes in the response body."""
        error_codes = get_error_codes(data)
        if error_codes:
            if "THROTTLED" in error_codes:
                raise ThrottledException(data.get("errors") or data.get("error"))
            elif "INTERNAL_SERVER_ERROR" in error_codes:
                raise InternalServerErrorException(data.get("errors") or data.get("error"))
            elif "TIMEOUT" in error_codes:
                raise ShopifyTimeoutException(data.get("errors") or data.get("error"))
            else:
                raise QueryError(data.get("errors") or data.get("error"))

    @retry(
        wait=wait_exponential(multiplier=2, min=4, max=60),
        retry=retry_if_exception_type(
            (
                RetriableException,
                httpx.RemoteProtocolError,
                httpx.ReadTimeout,
                httpx.ReadError,
                httpx.ConnectTimeout,
                httpx.ConnectError,
                httpx.PoolTimeout,
            )
        ),
        stop=stop_after_attempt(7),
        # Re-raise the underlying error on exhaustion instead of wrapping it in a
        # tenacity.RetryError, so callers can classify the real exception type.
        reraise=True,
    )
    async def graphql(self, query: Operation, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute a GraphQL query against the Shopify API.

        Args:
            query: An Operation instance that defines the query structure
            variables: Variables to pass to the query

        Returns
        -------
            The parsed JSON response from the API

        Raises
        ------
            QueryError: If the query contains errors
            RetriableException: If the request should be retried due to temporary issues
        """
        return await self._graphql_once(query, variables or {})

    async def _graphql_once(self, query: Operation, variables: dict[str, Any]) -> dict[str, Any]:
        json_data = {"query": query.render(), "variables": variables}
        token = self.access_token
        response = await self.session.post(self.base_url, json=json_data)
        if response.status_code == HTTPStatus.UNAUTHORIZED and self._token_refresh_callback:
            await self._refresh_token(self._token_refresh_callback, rejected=token)
            response = await self.session.post(self.base_url, json=json_data)
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            raise TokenExpiredException(f"Token expired : {self.base_url}")

        self._check_response_status(response)
        data = cast(dict[str, Any], response.json())
        self._log_query_cost(query, data)
        self._check_graphql_errors(data)
        return data

    async def run_shopifyql(self, query: str) -> ShopifyqlResult:
        """Execute a ShopifyQL analytics query via the `shopifyqlQuery` GraphQL field.

        ShopifyQL runs against Shopify's analytics warehouse (the same data that
        powers Shopify admin dashboards) and returns pre-aggregated tabular
        results in ~1s regardless of store size. Use it for presentational
        analytics instead of hand-aggregating orders.

        Requires the `read_reports` OAuth scope. If the store's token lacks it,
        `MissingScopeError("read_reports")` is raised so the caller can prompt
        the store to reconnect.

        See: https://shopify.dev/docs/api/admin-graphql/latest/queries/shopifyqlQuery
        """
        query_var = Variable(name="query", type="String!")
        operation = Operation(
            type="query",
            name="ShopifyqlQuery",
            variables=[query_var],
            queries=[
                Query(
                    name="shopifyqlQuery",
                    arguments=[Argument(name="query", value="$query")],
                    fields=[
                        "parseErrors",
                        Field(
                            name="tableData",
                            fields=[
                                Field(name="columns", fields=["name", "dataType", "displayName"]),
                                "rows",
                            ],
                        ),
                    ],
                )
            ],
        )

        try:
            response = await self.graphql(operation, variables={"query": query})
        except QueryError as exc:
            # ACCESS_DENIED on a ShopifyQL call comes from two very different
            # root causes, and callers need to handle them differently:
            #
            #   1. Token is missing `read_reports` — merchant can fix by
            #      reinstalling with the new scope. Raise MissingScopeError.
            #   2. App isn't approved for Level 2 protected customer data —
            #      merchant cannot fix; the app has to apply via Shopify
            #      Partners. Raise ShopifyQLUnavailableError so callers don't
            #      show a misleading reconnect CTA.
            raw = str(exc)
            message = raw.lower()
            is_access_denied = "access_denied" in message or "access denied" in message
            is_protected_data = "customer data" in message or "protected customer" in message or "level 2" in message
            if is_access_denied and is_protected_data:
                raise ShopifyQLUnavailableError(raw) from exc
            if is_access_denied or "read_reports" in message:
                raise MissingScopeError("read_reports", raw) from exc
            raise

        payload = cast(dict[str, Any], response.get("data", {}).get("shopifyqlQuery") or {})
        parse_errors = payload.get("parseErrors") or []
        if parse_errors:
            raise QueryError(f"ShopifyQL parse error: {parse_errors}")

        table = payload.get("tableData") or {"columns": [], "rows": []}
        columns = cast(list[ShopifyqlColumn], table.get("columns") or [])
        rows = cast(list[dict[str, Any]], table.get("rows") or [])
        return {"columns": columns, "rows": rows}

    async def graphql_call_with_pagination(
        self, query: Operation, variables: dict[str, Any] | None = None, max_limit: int | None = None
    ) -> list[dict[str, Any]]:
        """Run a query for every page of its connection and return all the nodes.

        The query must pass a ``$cursor`` variable as the connection's ``after``, and read ``pageInfo``
        with ``hasNextPage`` and ``endCursor``. The connection can be nested, as in ``shop { channels }``,
        and can read ``edges`` or ``nodes``.
        """
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            page_variables = {**(variables or {}), **({"cursor": cursor} if cursor else {})}
            response = await self.graphql(query, page_variables)
            connection = find_connection(response["data"])
            if connection is None:
                return results
            if "nodes" in connection:
                results.extend(connection["nodes"])
            else:
                results.extend(edge["node"] for edge in connection["edges"])
            if max_limit and len(results) >= max_limit:
                return results[:max_limit]

            page_info = connection.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                return results
            if not page_info.get("endCursor") or page_info["endCursor"] == cursor:
                raise QueryError("Pagination did not advance: pass $cursor as `after`, and read pageInfo.endCursor")
            cursor = page_info["endCursor"]

    async def fetch(
        self,
        entity: str,
        fields: FieldsT,
        *,
        query: str = "",
        sort_key: str | None = None,
        page_size: int = 250,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Read every matching node of a top-level connection, such as ``products`` or ``orders``.

        Args:
            entity: The connection's name.
            fields: The fields to read from each node.
            query: A search in Shopify's syntax, e.g. "status:active".
            sort_key: The connection's ``sortKey``, e.g. "UPDATED_AT".
            page_size: Nodes per page, up to 250. Lower it when nested connections make the query cost too much.
            limit: Stop after this many nodes.
        """
        page_size = min(page_size, limit or page_size)
        operation = get_paginated_query(entity, fields, search=bool(query), sort_key=sort_key, page_size=page_size)
        return await self.graphql_call_with_pagination(operation, {"query": query} if query else {}, max_limit=limit)

    async def fetch_bulk(self, entity: str, fields: FieldsT, *, query: str = "") -> list[dict[str, Any]]:
        """``fetch`` through a bulk operation, which suits large reads.

        Waits for the operation, then returns its rows as Shopify writes them: the nodes of a nested
        connection are rows of their own, with the parent's ID in ``__parentId``. Nested connections
        must be read through ``edges`` and ``node``.
        """
        operation = await self.run_bulk_operation_query(get_bulk_sub_query(entity, fields, query))
        return await self.download_bulk_jsonl(operation.url) if operation.url else []

    async def is_bulk_job_running(self, job_type: Literal["QUERY", "MUTATION"]) -> bool:
        """Check whether any bulk operation of this type is active."""
        return bool(await self._active_bulk_operations(job_type))

    async def is_bulk_job_capacity_full(self, job_type: Literal["QUERY", "MUTATION"]) -> bool:
        """Check whether every bulk-operation slot for this type is occupied."""
        return len(await self._active_bulk_operations(job_type)) >= MAX_CONCURRENT_BULK_OPERATIONS

    async def _active_bulk_operations(self, job_type: Literal["QUERY", "MUTATION"]) -> list[dict[str, Any]]:
        query = recent_bulk_operations(MAX_CONCURRENT_BULK_OPERATIONS)
        search = f"operation_type:{job_type.lower()} (status:created OR status:running)"
        response = await self.graphql(query, {"query": search})
        nodes = response["data"]["bulkOperations"]["nodes"]
        return [node for node in nodes if node["status"] in ("CREATED", "RUNNING")]

    async def get_bulk_operation_by_id(self, operation_id: str) -> dict[str, Any] | None:
        """Fetch a specific bulk operation by GID via the Relay node query.

        Use this when you have the GID and need the canonical state of that exact
        job (e.g. progress polling).

        Returns ``None`` if the node lookup is null (unknown or stale GID).
        """
        response = await self.graphql(get_bulk_operation_query(), variables={"id": operation_id})
        node: dict[str, Any] | None = response.get("data", {}).get("node")
        return node

    async def poll_until_complete(
        self,
        job_id: str,
        job_type: Literal["QUERY", "MUTATION"],
    ) -> httpx.URL | None:
        """Poll the bulk operation until it is complete.

        Returns
        -------
            httpx.URL: The URL of the download if it is complete
            None: If the bulk operation has no download url
        """
        # Start with 1 second, max 30 seconds, exponential backoff
        wait_time = 1.0
        max_wait_time = 30.0
        max_attempts = 300  # ~2.5 hours with exponential backoff
        attempt = 0

        while attempt < max_attempts:
            operation = await self.get_bulk_operation_by_id(job_id)

            if operation is None:
                raise BulkOperationError(f"Job {job_id} not found")

            status = operation["status"]
            objectCount = operation["objectCount"]

            if status in ["CREATED", "RUNNING"]:
                logger.debug(
                    f"Job {job_id} {job_type} is {status}, objectCount:{objectCount}, waiting {wait_time} seconds"
                )
                await asyncio.sleep(wait_time)

                # Exponential backoff: double wait time up to max
                wait_time = min(wait_time * 1.5, max_wait_time)
                attempt += 1
                continue

            elif status == "COMPLETED":
                data_url = operation["url"]
                return httpx.URL(data_url) if data_url else None

            else:
                raise BulkOperationError(f"Job failed with status {status} [{operation}]")

        raise BulkOperationError(f"Job {job_id} timed out after {max_attempts} attempts")

    async def cancel_bulk_operation(self, operation_id: str) -> bool:
        """Request cancellation of an in-flight bulk operation.

        Cancellation is async on Shopify's side — the operation moves
        CANCELING → CANCELED over a few seconds.
        """
        response = await self.graphql(cancel_bulk_operation(), {"id": operation_id})
        user_errors = response["data"]["bulkOperationCancel"]["userErrors"]
        if user_errors:
            logger.warning({"event": "BULK_OPERATION_CANCEL_USER_ERRORS", "errors": user_errors})
            return False
        return True

    async def run_bulk_operation_query(
        self, sub_query: Query, variables: dict[str, Any] | None = None, wait: bool = True
    ) -> BulkOperation:
        if await self.is_bulk_job_capacity_full(job_type="QUERY"):
            raise BulkQueryInProgress("Bulk query concurrency limit reached")

        query = bulk_operation_run_query(sub_query)
        response = await self.graphql(query, variables)

        user_errors = response["data"]["bulkOperationRunQuery"]["userErrors"]
        if user_errors:
            if _bulk_in_progress(user_errors):
                raise BulkQueryInProgress("Bulk query job already running")
            raise UserError(user_errors)

        job_id: str = response["data"]["bulkOperationRunQuery"]["bulkOperation"]["id"]
        if wait:
            return BulkOperation(job_id, await self.poll_until_complete(job_id, "QUERY"))
        return BulkOperation(job_id)

    async def _staged_upload(
        self, resource: ShopifyResource, mime_type: MimeType, filename: str, content: str
    ) -> tuple[str, str]:
        """Upload a file for Shopify to read, and return the storage URL and the file's path in it."""
        upload = {"resource": resource, "filename": filename, "mimeType": mime_type, "httpMethod": HttpMethod.POST}
        response = await self.graphql(get_stage_mutation_query(), {"input": [upload]})
        payload = response["data"]["stagedUploadsCreate"]
        if payload["userErrors"]:
            raise UserError(payload["userErrors"])

        target = payload["stagedTargets"][0]
        form = {parameter["name"]: parameter["value"] for parameter in target["parameters"]}
        files = {"file": (filename, content.encode(), "application/octet-stream")}
        # A separate client, so the access token isn't sent to the storage host.
        async with httpx.AsyncClient() as client:
            uploaded = await client.post(target["url"], data=form, files=files)
        uploaded.raise_for_status()
        return target["url"], form["key"]

    async def run_bulk_operation_mutation(
        self,
        query: Operation,
        rows: list[dict[str, Any]],
        key: str | None = None,
        wait: bool = True,
    ) -> BulkOperation:
        """Run a mutation once for each row, which holds the mutation's variables.

        Args:
            query: A mutation. Bulk operations allow one field in it, without an alias.
            rows: The variables for each run.
            key: Set this when the mutation takes a single variable, to pass rows without its name.
            wait: Whether to wait for the operation to finish.
        """
        if await self.is_bulk_job_capacity_full(job_type="MUTATION"):
            raise BulkMutationInProgress("Bulk mutation concurrency limit reached")

        content = "".join(json.dumps({key: row} if key else row) + "\n" for row in rows)
        _, staged_upload_path = await self._staged_upload(
            ShopifyResource.BULK_MUTATION_VARIABLES, MimeType.TEXT_JSONL, f"{uuid.uuid4()}.jsonl", content
        )

        bulk_mutation_query = get_bulk_mutation_query(query, staged_upload_path)
        response = await self.graphql(bulk_mutation_query)
        user_errors = response["data"]["bulkOperationRunMutation"]["userErrors"]
        if user_errors:
            if _bulk_in_progress(user_errors):
                raise BulkMutationInProgress("Bulk mutation job already running")
            raise UserError(user_errors)

        job_id: str = response["data"]["bulkOperationRunMutation"]["bulkOperation"]["id"]

        if wait:
            return BulkOperation(job_id, await self.poll_until_complete(job_id, "MUTATION"))
        return BulkOperation(job_id)

    async def get_shop_info(self) -> ShopInfoResult:
        """
        Get the shop information from Shopify
        """
        response = await self.graphql(get_shop_info_query())
        shop = response["data"]["shop"]
        return {
            "id": int(shop["id"].split("/")[-1]),
            "name": shop["name"],
            "email": shop["email"],
            "shop_owner": shop["shop_owner"],
            "currency": shop["currency"],
            "iana_timezone": shop["iana_timezone"],
            "phone": shop["shopAddress"]["phone"],
            "is_dev_store": shop["plan"]["partnerDevelopment"],
            "plan_name": shop["plan"]["publicDisplayName"],
        }

    async def get_entity_count(self, entity: ShopifyEntityCounts, query: str = "") -> int:
        """Count an entity, or just those matching a search. Not every count takes a search."""
        operation = entity_count_query(entity, search=bool(query))
        response = await self.graphql(operation, {"query": query} if query else {})
        return int(response["data"][entity]["count"])

    async def download_bulk_jsonl(self, url: httpx.URL) -> list[dict[str, Any]]:
        """Download JSONL from a bulk operation result URL and parse into dicts."""
        rows: list[dict[str, Any]] = []
        async with httpx.AsyncClient() as client:
            async with client.stream("GET", str(url)) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if line.strip():
                        rows.append(json.loads(line))
        return rows

    async def list_access_scopes(self) -> list[str]:
        """
        List all access scopes.
        """
        query = list_access_scopes_query()
        response = await self.graphql(query)
        data = response["data"]["appInstallation"]["accessScopes"]
        return [scope["handle"] for scope in data]

    # Webhook Subscriptions #
    #########################
    async def get_webhook_subscriptions(self) -> list[WebhookSubscriptionResult]:
        """
        Get all webhook subscriptions.
        """
        return cast(list[WebhookSubscriptionResult], await self.fetch("webhookSubscriptions", ["id", "topic", "uri"]))

    async def subscribe_to_topic(
        self, topic: ShopifyWebhookTopic, subscription: WebhookSubscriptionInput
    ) -> WebhookSubscriptionResult:
        """
        Subscribe to a webhook topic, over HTTPS, EventBridge or Pub/Sub.
        """
        variables = {"topic": topic, "webhookSubscription": subscription}
        response = await self.graphql(get_webhook_subscription_create_query(), variables)
        payload = response["data"]["webhookSubscriptionCreate"]
        if payload["userErrors"]:
            raise UserError(payload["userErrors"])
        return cast(WebhookSubscriptionResult, payload["webhookSubscription"])

    async def delete_webhook_subscription(self, subscription_id: str) -> None:
        """
        Delete a webhook subscription.
        """
        query = get_webhook_subscription_delete_query()
        response = await self.graphql(query, variables={"id": subscription_id})
        user_errors = response["data"]["webhookSubscriptionDelete"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

    #########################
    # Metafield Definitions #
    #########################
    async def get_metafield_definitions(
        self,
        owner_type: MetafieldOwnerType = "PRODUCT",
        namespace: str | None = None,
        key: str | None = None,
    ) -> list[MetafieldDefinitionResult]:
        """
        List metafield definitions for a given owner type, namespace, and key.
        """
        query = get_metafield_definitions_query(namespace=namespace, key=key)

        variables: dict[str, Any] = {"ownerType": owner_type}
        if namespace:
            variables["namespace"] = namespace
        if key:
            variables["key"] = key

        response = await self.graphql_call_with_pagination(query, variables=variables)
        return cast(list[MetafieldDefinitionResult], response)

    async def create_metafield_definition(self, input: dict[str, Any]) -> MetafieldDefinitionResult:
        """
        Create a metafield definition from a ``MetafieldDefinitionInput``.
        """
        response = await self.graphql(get_metafield_definition_create_query(), {"input": input})
        payload = response["data"]["metafieldDefinitionCreate"]
        if payload["userErrors"]:
            raise UserError(f"Error creating metafield definition: {payload['userErrors']}")
        return cast(MetafieldDefinitionResult, payload["createdDefinition"])

    async def delete_metafield_definition(
        self, definition_id: str, *, delete_associated_metafields: bool = False
    ) -> None:
        """
        Delete a metafield definition, and on request every metafield that uses it.
        """
        variables = {"id": definition_id, "deleteAllAssociatedMetafields": delete_associated_metafields}
        response = await self.graphql(get_metafield_definition_delete_query(), variables)
        user_errors = response["data"]["metafieldDefinitionDelete"]["userErrors"]
        if user_errors:
            raise UserError(f"Error deleting metafield definition: {user_errors}")

    async def set_metafields(
        self, metafield_input: list[MetafieldInput], mutation_name: str = "SetMetafields"
    ) -> list[MetafieldResult]:
        """Write metafields, 25 to a call. A refused call raises, and leaves the calls before it written."""
        query = get_metafield_update_mutation(mutation_name)
        list_response: list[MetafieldResult] = []

        for metafields_inputs in chunker(metafield_input, METAFIELD_SET_MAX_BATCH):
            variables = {"metafields": [_metafield_input_payload(mf) for mf in metafields_inputs]}
            response = await self.graphql(query=query, variables=variables)
            user_errors = response["data"]["metafieldsSet"]["userErrors"]
            if user_errors:
                raise MetafieldUserError(f"Error setting metafields: {user_errors}")

            list_response.extend(response["data"]["metafieldsSet"]["metafields"])

        return list_response

    async def compare_and_set_metafields(
        self, metafield_input: list[MetafieldInput], mutation_name: str = "CompareAndSetMetafields"
    ) -> CompareAndSetResult:
        """``metafieldsSet`` that returns the raw payload instead of raising.

        A compare-and-set claim that loses surfaces as a ``STALE_OBJECT`` ``userError``
        the caller must inspect — ``set_metafields`` raises on any error and would hide
        it. Caller passes one Shopify call's worth (≤25) with per-metafield
        ``compareDigest``, and for an exclusivity claim isolates a single owner per call
        so a lost claim cannot affect another owner's metafields. Returns the
        ``metafieldsSet`` payload (``metafields`` with ``compareDigest`` + ``userErrors``).
        """
        query = get_metafield_update_mutation(mutation_name)
        variables = {"metafields": [_metafield_input_payload(mf) for mf in metafield_input]}
        response = await self.graphql(query=query, variables=variables)
        return cast(CompareAndSetResult, response["data"]["metafieldsSet"])

    async def delete_metafields(
        self, identifiers: list[MetafieldIdentifierInput], mutation_name: str = "DeleteMetafields"
    ) -> list[DeletedMetafield]:
        """Delete metafields by owner/namespace/key. Idempotent — a missing metafield is a
        no-op with no ``userError``.

        Returns only the identifiers actually deleted: Shopify yields a ``null`` entry for
        each identifier that wasn't found, which is filtered out.
        """
        query = get_metafield_delete_mutation(mutation_name)
        deleted: list[DeletedMetafield] = []
        for batch in chunker(identifiers, METAFIELD_DELETE_MAX_BATCH):
            variables = {"metafields": [i.model_dump() for i in batch]}
            response = await self.graphql(query=query, variables=variables)
            user_errors = response["data"]["metafieldsDelete"]["userErrors"]
            if user_errors:
                raise UserError(f"Error deleting metafields: {user_errors}")
            deleted.extend(m for m in response["data"]["metafieldsDelete"]["deletedMetafields"] if m is not None)
        return deleted

    async def find_products_by_metafield(
        self, *, query: str, namespace: str, key: str, bulk: bool = False
    ) -> list[dict[str, Any]]:
        """Products matching ``query``, each as ``{"id": gid, "value": <namespace.key value or None>}``.

        ``query`` is a Shopify product search — typically a filterable-metafield filter
        (``metafields.ns.key:'v'``) — and for each match the ``namespace.key`` metafield
        is read inline. Paginated, or a single Bulk Operation when ``bulk`` (large sets).
        A scalar ``metafield(...)`` stays inline on the product row in bulk JSONL, so no
        alias (bulk forbids them) and no child reassembly.
        """
        fields: FieldsT = [
            Field(name="id"),
            Field(
                name="metafield",
                arguments=[Argument(name="namespace", value=f'"{namespace}"'), Argument(name="key", value=f'"{key}"')],
                fields=[Field(name="value")],
            ),
        ]
        read = self.fetch_bulk if bulk else self.fetch
        rows = await read("products", fields, query=query)
        return [{"id": row.get("id"), "value": (row.get("metafield") or {}).get("value")} for row in rows]

    ################
    # Metaobjects  #
    ################

    async def upsert_metaobject(
        self, metaobject_type: str, fields: list[MetaobjectField], *, existing_gid: str | None = None
    ) -> str:
        """Create a metaobject, or update the one given, and return its GID."""
        if existing_gid:
            root = "metaobjectUpdate"
            response = await self.graphql(
                metaobject_update_mutation(), {"id": existing_gid, "metaobject": {"fields": fields}}
            )
        else:
            root = "metaobjectCreate"
            response = await self.graphql(
                metaobject_create_mutation(), {"metaobject": {"type": metaobject_type, "fields": fields}}
            )
        payload = response["data"][root]
        if payload["userErrors"]:
            raise UserError(payload["userErrors"])
        return str(payload["metaobject"]["id"])

    async def delete_metaobject(self, gid: str) -> None:
        """Delete a metaobject."""
        response = await self.graphql(metaobject_delete_mutation(), {"id": gid})
        user_errors = response["data"]["metaobjectDelete"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

    async def find_metaobject_by_field(
        self, metaobject_type: str, field_key: str, field_value: str
    ) -> MetaobjectResult | None:
        """The first metaobject of a type with this value in a field. Reads every one to find it."""
        nodes = await self.graphql_call_with_pagination(metaobjects_query(), {"type": metaobject_type})
        for node in cast(list[MetaobjectResult], nodes):
            if any(field["key"] == field_key and field["value"] == field_value for field in node["fields"]):
                return node
        return None

    ########
    # Tags #
    ########

    async def tags_add(self, resource_id: str, tags: list[str]) -> dict[str, Any]:
        """Add tags to a single Shopify resource (product, etc.)."""
        query = tags_add_mutation()
        response = await self.graphql(query, variables={"id": resource_id, "tags": tags})
        user_errors = response["data"]["tagsAdd"]["userErrors"]
        if user_errors:
            raise UserError(f"Error adding tags: {user_errors}")
        result: dict[str, Any] = response["data"]["tagsAdd"]
        return result

    async def tags_remove(self, resource_id: str, tags: list[str]) -> dict[str, Any]:
        """Remove tags from a single Shopify resource (product, etc.)."""
        query = tags_remove_mutation()
        response = await self.graphql(query, variables={"id": resource_id, "tags": tags})
        user_errors = response["data"]["tagsRemove"]["userErrors"]
        if user_errors:
            raise UserError(f"Error removing tags: {user_errors}")
        result: dict[str, Any] = response["data"]["tagsRemove"]
        return result

    async def tags_bulk_add(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk add tags via bulkOperationRunMutation.

        Each row: {"id": "gid://shopify/Product/123", "tags": ["tag1", "tag2"]}
        """
        return await self.run_bulk_operation_mutation(tags_add_mutation(), rows, key=None, wait=wait)

    async def tags_bulk_remove(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk remove tags via bulkOperationRunMutation.

        Each row: {"id": "gid://shopify/Product/123", "tags": ["tag1", "tag2"]}
        """
        return await self.run_bulk_operation_mutation(tags_remove_mutation(), rows, key=None, wait=wait)

    async def products_bulk_update(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk update products via ``productUpdate`` + ``bulkOperationRunMutation``.

        Each row is a ``ProductUpdateInput``, such as ``id``, ``status``, ``title``, ``vendor``,
        ``productType``, ``tags`` or ``descriptionHtml``. ``id`` is required, and only the fields
        given are updated.

        For example::

            {"id": "gid://shopify/Product/123", "status": "DRAFT"}

        Rows are wrapped under ``"product"`` to match the mutation's single-variable shape.
        """
        return await self.run_bulk_operation_mutation(product_update_mutation(), rows, key="product", wait=wait)

    async def publishables_bulk_publish(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk publish products to publications via ``publishablePublish``.

        Each row carries an ``id`` (publishable GID, e.g. ``gid://shopify/Product/123``)
        and an ``input`` list of ``PublicationInput`` entries::

            {"id": "gid://shopify/Product/123", "input": [{"publicationId": "gid://shopify/Publication/9"}]}

        Rows are passed unwrapped (``key=None``) because the mutation takes two
        top-level variables (``id`` and ``input``).
        """
        return await self.run_bulk_operation_mutation(publishable_publish_mutation(), rows, key=None, wait=wait)

    async def publishables_bulk_unpublish(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk unpublish products from publications via ``publishableUnpublish``.

        Each row carries an ``id`` (publishable GID, e.g. ``gid://shopify/Product/123``)
        and an ``input`` list of ``PublicationInput`` entries::

            {"id": "gid://shopify/Product/123", "input": [{"publicationId": "gid://shopify/Publication/9"}]}

        Rows are passed unwrapped (``key=None``) because the mutation takes two
        top-level variables (``id`` and ``input``).
        """
        return await self.run_bulk_operation_mutation(publishable_unpublish_mutation(), rows, key=None, wait=wait)

    async def inventory_items_bulk_update(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk update inventory items via ``inventoryItemUpdate`` + ``bulkOperationRunMutation``.

        Each row carries an ``id`` (InventoryItem GID) and an ``input`` payload
        of ``InventoryItemInput`` fields — ``cost``, ``tracked``, ``sku``,
        ``countryCodeOfOrigin``, etc.

        Example — bulk cost update::

            {"id": "gid://shopify/InventoryItem/9", "input": {"cost": "4.50"}}

        InventoryItem is a separate Shopify model from ProductVariant; cost
        edits go through this method, variant-level edits (price, options, …)
        through ``product_variants_bulk_update``.
        """
        return await self.run_bulk_operation_mutation(inventory_item_update_mutation(), rows, key=None, wait=wait)

    async def product_variants_bulk_update(
        self,
        rows: list[dict[str, Any]],
        wait: bool = True,
        allow_partial_updates: bool = False,
    ) -> BulkOperation:
        """Bulk update product variants via ``productVariantsBulkUpdate`` + ``bulkOperationRunMutation``.

        Each row carries a ``productId`` and a list of variants for that product;
        each variant is a ``ProductVariantsBulkInput`` payload — any subset of:
        ``id``, ``price``, ``compareAtPrice``, ``barcodes``, ``taxable``,
        ``inventoryPolicy``, ``optionValues``, etc. ``id`` is required per variant.

        Cost lives on InventoryItem, not Variant — use ``inventory_items_bulk_update``
        for cost updates instead of nesting through ``inventoryItem.cost`` here.

        ``allow_partial_updates`` maps to Shopify's ``allowPartialUpdates``: when true, a
        product's still-valid variants update even if a sibling variant is gone, instead of
        the whole product's mutation rejecting. Defaults false (all-or-nothing per product).

        Example::

            {"productId": "gid://shopify/Product/123",
             "variants": [{"id": "gid://shopify/ProductVariant/9", "price": "9.99",
                           "compareAtPrice": "12.99"}]}

        ``productVariantsBulkUpdate`` is per-product on Shopify's side; here we run
        it once per JSONL row (one row per product) so a variant edit spanning N
        products becomes one bulk operation instead of N synchronous calls.
        """
        rows = [{**row, "allowPartialUpdates": allow_partial_updates} for row in rows]
        return await self.run_bulk_operation_mutation(
            product_variants_bulk_update_mutation(), rows, key=None, wait=wait
        )

    async def metafields_bulk_set(
        self,
        metafield_input: list[MetafieldInput],
        wait: bool = True,
    ) -> BulkOperation:
        """Bulk set metafields via bulkOperationRunMutation.

        Metafields are batched 25 per JSONL row to match Shopify's per-call cap on
        ``metafieldsSet`` — N metafields become ceil(N/25) Shopify-side mutation
        invocations inside one bulk operation.
        """
        rows = [
            {"metafields": [_metafield_input_payload(m) for m in chunk]}
            for chunk in chunker(metafield_input, METAFIELD_SET_MAX_BATCH)
        ]
        return await self.run_bulk_operation_mutation(
            get_metafield_update_mutation("MetafieldsBulkSet"),
            rows,
            key=None,
            wait=wait,
        )

    #########################
    # Billing Subscription  #
    #########################
    async def create_subscription(self, charge_data: ChargeData) -> str:
        """
        create a subscription for the shopify store
        """
        query = create_subscription_query()

        pricing_details: dict[str, Any] = {
            "price": {"amount": charge_data.price, "currencyCode": charge_data.currency},
            "interval": charge_data.charge_type,
        }
        # A discount is an absolute amount off the price for the subscription's
        # lifetime (no durationLimitInIntervals = permanent). Omit the field when
        # there is no discount so existing no-discount charges are unchanged.
        if charge_data.discount is not None:
            pricing_details["discount"] = {"value": {"amount": charge_data.discount}}

        variables: dict[str, Any] = {
            "name": charge_data.plan_name,
            "returnUrl": charge_data.return_url,
            "trialDays": charge_data.trial_days,
            "test": charge_data.test,
            "lineItems": [
                {
                    "plan": {
                        "appRecurringPricingDetails": pricing_details,
                    }
                }
            ],
        }

        response = await self.graphql(query, variables)
        user_errors = response["data"]["appSubscriptionCreate"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

        confirmation_url: str = response["data"]["appSubscriptionCreate"]["confirmationUrl"]
        return confirmation_url

    async def list_active_subscriptions(self) -> list[SubscriptionResult]:
        """
        List all active subscriptions for the shopify store
        """
        query = list_active_subscriptions_query()
        response = await self.graphql(query)
        data = response["data"]["appInstallation"]["activeSubscriptions"]
        subscriptions: list[SubscriptionResult] = []

        for subscription in data:
            line_items = subscription.get("lineItems", [])
            for line_item in line_items:
                plan = line_item.get("plan", {})
                pricing_details = plan.get("pricingDetails", {})
                price = pricing_details.get("price", {})
                interval = pricing_details.get("interval", "")
                result = SubscriptionResult(
                    id=subscription["id"],
                    name=subscription["name"],
                    status=subscription["status"],
                    test=subscription["test"],
                    price=float(price.get("amount", 0)),
                    interval=interval,
                )
                if "amount" in price and "currencyCode" in price:
                    result["recurring_price"] = price
                if "discount" in pricing_details:
                    result["discount"] = pricing_details["discount"]
                subscriptions.append(result)

        return subscriptions

    async def cancel_subscription(self, subscription_id: str) -> bool:
        """
        Cancel a subscription for subscription_id
        """
        query = cancel_subscription_query()
        variables: dict[str, Any] = {"id": subscription_id}
        response = await self.graphql(query, variables)
        user_errors = response["data"]["appSubscriptionCancel"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

        subscription_status = response["data"]["appSubscriptionCancel"]["appSubscription"]["status"]
        return bool(subscription_status and subscription_status == "CANCELLED")

    async def check_subscription(self, id: str) -> bool:
        """
        Check if a subscription is active, by its GID or numeric ID.
        """
        gid = id if id.startswith("gid://") else f"gid://shopify/AppSubscription/{id}"
        response = await self.graphql(get_subscription_query(), {"id": gid})
        node = response["data"]["node"]
        return node is not None and node["status"] == "ACTIVE"

    async def upload_redirect_csv(self, rows: list[RedirectRow]) -> str:
        """Upload redirects as a CSV file and return its URL, to pass to ``create_redirects_import``."""
        file = StringIO()
        writer = csv.writer(file)
        writer.writerow(["Redirect from", "Redirect to"])
        writer.writerows([row["source_url"], row["target_url"]] for row in rows)
        url, path = await self._staged_upload(
            ShopifyResource.URL_REDIRECT_IMPORT, MimeType.TEXT_CSV, f"{uuid.uuid4()}.csv", file.getvalue()
        )
        return url + path

    async def create_redirects_import(self, url: str) -> str:
        """Create an import from an uploaded CSV file and return its ID, to pass to ``submit_redirects_import``."""
        query = get_url_redirect_import_mutation()
        response = await self.graphql(query, variables={"url": url})
        user_errors = response["data"]["urlRedirectImportCreate"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

        import_id: str = response["data"]["urlRedirectImportCreate"]["urlRedirectImport"]["id"]
        return import_id

    async def submit_redirects_import(self, import_id: str) -> JobResult:
        """Start an import. Shopify emails the store owner when it finishes."""
        query = get_url_redirect_import_submit_mutation()
        response = await self.graphql(query, {"id": import_id})
        user_errors = response["data"]["urlRedirectImportSubmit"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

        job: JobResult = response["data"]["urlRedirectImportSubmit"]["job"]
        return job

    #########################
    # Collections           #
    #########################
    async def create_manual_collection(self, input: CollectionInput) -> dict[str, Any]:
        """Create a collection whose membership is managed by manual selection.

        Args:
            input: CollectionInput dict with at minimum ``title``. May include
                   ``handle``, ``descriptionHtml``, ``image``, ``templateSuffix``,
                   ``sortOrder``, ``seo``, etc.

        Returns:
            The created collection dict with ``id``, ``title``, ``handle``.
        """
        query = create_manual_collection_mutation()
        response = await self.graphql(query, variables={"collection": input})
        user_errors = response["data"]["collectionCreate"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)
        result: dict[str, Any] = response["data"]["collectionCreate"]["collection"]
        return result

    async def update_collection(self, input: CollectionInput) -> dict[str, Any]:
        """Update a collection.

        Args:
            input: CollectionInput dict with ``id`` of the collection to update
                   and any fields to change (``title``, ``descriptionHtml``,
                   ``sortOrder``, ``seo``, ``image``, etc.).

        Returns:
            The updated collection dict with ``id``, ``title``, ``handle``.
        """
        query = update_collection_mutation()
        response = await self.graphql(query, variables={"collection": input})
        user_errors = response["data"]["collectionUpdate"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)
        result: dict[str, Any] = response["data"]["collectionUpdate"]["collection"]
        return result

    async def duplicate_collection(
        self, collection_id: str, new_title: str, *, copy_publications: bool = False
    ) -> dict[str, Any]:
        """Duplicate a collection, letting Shopify copy whatever defines its membership.

        Args:
            collection_id: Collection GID (e.g. ``gid://shopify/Collection/123``).
            new_title: Title for the duplicate.
            copy_publications: Whether the duplicate inherits the original's sales
                channels. Defaults to False so a duplicate is never visible to
                shoppers before someone has reviewed it.

        Returns:
            The duplicate's dict with ``id`` and ``title``, plus ``job`` when Shopify
            copies products in the background. The job is not awaited: membership is
            Shopify's to settle.
        """
        query = duplicate_collection_mutation()
        variables = {
            "input": {
                "collectionId": collection_id,
                "newTitle": new_title,
                "copyPublications": copy_publications,
            }
        }
        response = await self.graphql(query, variables=variables)
        payload = response["data"]["collectionDuplicate"]
        user_errors = payload["userErrors"]
        if user_errors:
            raise UserError(user_errors)
        result: dict[str, Any] = payload["collection"]
        if payload.get("job"):
            result = {**result, "job": payload["job"]}
        return result

    async def add_products_to_collection(self, collection_id: str, product_ids: list[str]) -> list[JobResult]:
        """Add products to a collection by hand.

        A collection holds the products of all its sources. These go into its own source of
        hand-picked products, which is created if it doesn't have one. Sources with conditions, and
        those shared between collections, are left alone.

        Args:
            collection_id: Collection GID (e.g. ``gid://shopify/Collection/123``).
            product_ids: List of Product GIDs to add.

        Returns:
            The jobs Shopify started, which may still be running.
        """
        sources = await self._own_collection_sources(collection_id)
        source_id = _hand_picked_source_id(sources)
        jobs: list[JobResult] = []
        for batch in chunker(product_ids, COLLECTION_SELECTIONS_MAX_BATCH):
            selections = [{"productId": product_id} for product_id in batch]
            if source_id:
                change = _selection_change(source_id, "selectionsToAdd", selections)
            else:
                # Shopify refuses an empty source, so it's created with the first products.
                source = {
                    "title": "Selected products",
                    "targetType": "PRODUCTS",
                    "inclusion": {"selections": selections},
                }
                change = {"sourcesToCreate": [{"source": source}]}
            payload = await self._update_collection_sources(collection_id, change)
            source_id = source_id or _hand_picked_source_id(_own_sources(payload["collection"]))
            if payload["job"]:
                jobs.append(payload["job"])
        return jobs

    async def remove_products_from_collection(self, collection_id: str, product_ids: list[str]) -> list[JobResult]:
        """Remove products that were added to a collection by hand.

        A product stays if a condition, or a source shared between collections, also includes it.
        A source left with nothing in it is deleted.

        Args:
            collection_id: Collection GID (e.g. ``gid://shopify/Collection/123``).
            product_ids: List of Product GIDs to remove.

        Returns:
            The jobs Shopify started, which may still be running.
        """
        jobs: list[JobResult] = []
        for source in await self._own_collection_sources(collection_id):
            for batch in chunker(product_ids, COLLECTION_SELECTIONS_MAX_BATCH):
                selections = [{"productId": product_id} for product_id in batch]
                change = _selection_change(source["id"], "selectionsToRemove", selections)
                try:
                    payload = await self._update_collection_sources(collection_id, change)
                except UserError:
                    # Shopify refuses to empty a source, with no error code to tell that from other refusals.
                    if source["inclusion"]["conditions"] or not await self._picks_only(source["id"], batch):
                        raise
                    change = {"sourcesToDelete": [source["id"]]}
                    payload = await self._update_collection_sources(collection_id, change)
                if payload["job"]:
                    jobs.append(payload["job"])
                if "sourcesToDelete" in change:
                    break
        return jobs

    async def _picks_only(self, source_id: str, product_ids: list[str]) -> bool:
        """Whether every product picked by hand in a source is in this batch."""
        response = await self.graphql(collection_source_selections_query(), {"id": source_id})
        selections = response["data"]["node"]["inclusion"]["selections"]
        # A batch is no bigger than a page, so a second page always holds something else.
        if selections["pageInfo"]["hasNextPage"]:
            return False
        return {node["product"]["id"] for node in selections["nodes"]} <= set(product_ids)

    async def _own_collection_sources(self, collection_id: str) -> list[dict[str, Any]]:
        response = await self.graphql(collection_sources_query(), {"id": collection_id})
        collection = response["data"]["collection"]
        if collection is None:
            raise UserError(f"There is no collection {collection_id}")
        return _own_sources(collection)

    async def _update_collection_sources(self, collection_id: str, change: dict[str, Any]) -> dict[str, Any]:
        variables = {"collection": {"id": collection_id, **change}}
        response = await self.graphql(collection_update_sources_mutation(), variables)
        payload: dict[str, Any] = response["data"]["collectionUpdate"]
        if payload["userErrors"]:
            raise UserError(payload["userErrors"])
        return payload

    async def delete_collection(self, collection_id: str) -> str:
        query = delete_collection_query()
        variables = {"input": {"id": collection_id}}
        response = await self.graphql(query, variables)
        user_errors = response["data"]["collectionDelete"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

        collection_id = response["data"]["collectionDelete"]["deletedCollectionId"]
        return str(collection_id)

    async def reorder_products_in_collection(self, collection_id: str, moves: list[MoveInput]) -> JobResult:
        """
        Reorder products in a manual collection.

        The mutation requests ``userErrors`` including ``code`` (see
        ``CollectionReorderProductsUserError``). Use Admin API **2025-10** or later
        (or ``unstable``); older versions may not expose ``code`` on this field.
        """
        query = collection_reorder_products_mutation()
        variables = {"id": collection_id, "moves": moves}
        response = await self._submit_mutation(query, variables, ReorderOutcomeUnknownError)
        user_errors = response["data"]["collectionReorderProducts"]["userErrors"]
        if user_errors:
            error = user_errors[0] if isinstance(user_errors, list) and user_errors else {}
            error_code = error.get("code") if isinstance(error, dict) else None
            raise CollectionReorderUserError(error_code, user_errors)

        job: JobResult = response["data"]["collectionReorderProducts"]["job"]
        return job

    async def reorder_product_variants(self, product_id: str, positions: list[VariantPositionInput]) -> None:
        """Reorder a product's variants natively via ``productVariantsBulkReorder``.

        ``positions`` lists every variant in its final order, each as
        ``{"id": "gid://shopify/ProductVariant/…", "position": <1-based index>}``. A partial list moves a
        variant one position short of a later target, so send the whole order.
        """
        query = product_variants_bulk_reorder_mutation()
        variables = {"productId": product_id, "positions": positions}
        response = await self.graphql(query, variables)
        user_errors = response["data"]["productVariantsBulkReorder"]["userErrors"]
        if user_errors:
            raise UserError(user_errors)

    @retry(
        wait=wait_exponential(multiplier=2, min=4, max=60),
        retry=retry_if_exception_type(
            (ThrottledException, httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout)
        ),
        stop=stop_after_attempt(7),
        reraise=True,
    )
    async def _submit_mutation(
        self, query: Operation, variables: dict[str, Any], outcome_error: type[ShopifyClientError]
    ) -> dict[str, Any]:
        """Retries only failures that prove Shopify never ran the mutation."""
        try:
            return await self._graphql_once(query, variables)
        except (ThrottledException, httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout):
            raise
        except (RetriableException, httpx.TransportError) as exc:
            raise outcome_error(f"{query.name} outcome unknown: {exc!r}") from exc

    # ── Variant price updates ──────────────────────────────────────────

    async def update_variant_prices(
        self,
        product_gid: str,
        variants: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Update prices for a batch of variants belonging to a single product.

        Args:
            product_gid: Shopify product GID (e.g. "gid://shopify/Product/123")
            variants: List of dicts with keys ``id`` (variant GID), ``price``, and
                optionally ``compareAtPrice``.

        Returns:
            List of updated variant dicts from the mutation response.

        Raises:
            QueryError: If the mutation returns userErrors.
        """
        mutation = product_variants_bulk_update_mutation()
        variables: dict[str, Any] = {
            "productId": product_gid,
            "variants": variants,
        }
        data = await self.graphql(mutation, variables)
        result = data.get("data", {}).get("productVariantsBulkUpdate", {})
        user_errors = result.get("userErrors", [])
        if user_errors:
            raise UserError(user_errors)
        updated: list[dict[str, Any]] = result.get("productVariants", [])
        return updated

import asyncio
import csv
import json
import logging
import math
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import suppress
from io import StringIO
from types import TracebackType
from typing import Any, Literal, Self, cast

import httpx
from graphql_query import Operation

from . import queries
from ._utils import (
    MAX_WAIT,
    batches,
    find_connection,
    normalize_shop_domain,
    retry_after,
    retry_wait,
    retrying,
    user_errors,
)
from .building import FieldsT, with_fields
from .bulk import BulkMutationResult, BulkOperation, BulkType, nest_rows, parse_bulk_mutation_results
from .exceptions import (
    AccessDeniedError,
    BulkLimitError,
    BulkOperationError,
    ForbiddenError,
    OutcomeUnknownError,
    QueryError,
    ResponseError,
    RetryableError,
    ServerError,
    ShopUnavailableError,
    ThrottledError,
    TokenExpiredError,
    UserError,
)
from .types import (
    CollectionCreateInput,
    CollectionUpdateInput,
    CompareAndSetResult,
    DeletedMetafield,
    InventoryItemRow,
    JobResult,
    MetafieldDefinitionInput,
    MetafieldDefinitionResult,
    MetafieldIdentifierInput,
    MetafieldOwnerType,
    MetafieldResult,
    MetafieldsSetInput,
    MetaobjectFieldInput,
    MetaobjectResult,
    MoveInput,
    ProductUpdateInput,
    ProductVariantPositionInput,
    ProductVariantsBulkInput,
    ProductVariantsRow,
    PublishableRow,
    RedirectRow,
    ShopifyEntityCounts,
    ShopifyqlResult,
    ShopifyWebhookTopic,
    StagedUpload,
    SubscriptionCreated,
    TagsRow,
    UploadResource,
    WebhookSubscriptionInput,
    WebhookSubscriptionResult,
)

logger = logging.getLogger(__name__)

SHOPIFY_ADMIN_API_VERSION = "2026-10"

# Given the token Shopify rejected, returns one to use instead.
TokenRefreshCallback = Callable[[str], Awaitable[str]]

# These happen before a request is sent, so even a mutation can safely be sent again.
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)

# Also how many metafields each row of metafields_bulk_set holds, for matching results to what was sent.
METAFIELDS_SET_LIMIT = 25
INPUT_LIMIT = 250


class ShopifyClient:
    """A client for one shop. Use it in ``async with``, or call ``aclose`` when you're done with it.

    Share one between as many tasks as you like, but not between event loops.
    """

    def __init__(
        self,
        shop: str,
        access_token: str,
        *,
        version: str = SHOPIFY_ADMIN_API_VERSION,
        timeout: float = 60.0,
        max_retries: int = 6,
        token_refresh_callback: TokenRefreshCallback | None = None,
        proxy: str | None = None,
    ) -> None:
        """
        Args:
            shop: "my-shop" or "my-shop.myshopify.com".
            access_token: An Admin API access token.
            version: The Admin API version to call.
            timeout: Seconds to wait on each request. To limit a whole call, retries included, use
                ``asyncio.timeout``.
            max_retries: How many times to retry something temporary.
            token_refresh_callback: Called when Shopify answers 401, with the token it rejected. Returns the
                token to use instead, and the request is sent again.
            proxy: A proxy for requests to the shop. Files in Shopify's storage are fetched without it.
        """
        self.shop_domain = normalize_shop_domain(shop)
        self.version = version
        self.url = f"https://{self.shop_domain}/admin/api/{version}/graphql.json"
        self._access_token = access_token
        self._max_retries = max_retries
        self._token_refresh_callback = token_refresh_callback
        self._refresh_lock = asyncio.Lock()
        self._refresh_failure: Exception | None = None
        self._session = httpx.AsyncClient(proxy=proxy, timeout=timeout, headers={"Accept": "application/json"})
        # Shopify's file storage mustn't be sent the access token.
        self._storage = httpx.AsyncClient(timeout=timeout)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_value: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the client's connections."""
        await self._session.aclose()
        await self._storage.aclose()

    ###########
    # GraphQL #
    ###########
    async def graphql(
        self,
        operation: Operation | str,
        variables: dict[str, Any] | None = None,
        *,
        idempotent: bool = False,
    ) -> dict[str, Any]:
        """Send a query or mutation, and return Shopify's whole answer: ``data`` and ``extensions``.

        Throttling, server errors and dropped connections are retried. A mutation is only sent again when
        Shopify can't have run it, and otherwise raises ``OutcomeUnknownError``.

        This doesn't look at a mutation's ``userErrors``. ``mutate`` does.

        Args:
            operation: An ``Operation``, or GraphQL in a string.
            variables: The operation's variables.
            idempotent: Set this for a mutation that does no harm if it runs twice, to retry it like a query.
        """
        text = operation if isinstance(operation, str) else operation.render()
        # A query that merely mentions the word is retried less, which is the safe way to be wrong.
        repeatable = idempotent or not re.search(r"\bmutation\b", text)
        attempt = 0
        while True:
            error: Exception
            try:
                return await self._send(text, variables or {})
            except (ThrottledError, *NOT_SENT) as caught:
                error = caught
            except (RetryableError, httpx.TransportError) as caught:
                if not repeatable:
                    raise OutcomeUnknownError(f"Shopify may have run this mutation: {caught!r}") from caught
                error = caught
            if attempt >= self._max_retries or (getattr(error, "retry_after", None) or 0) > MAX_WAIT:
                raise error
            wait = retry_wait(attempt, error)
            logger.debug("Retrying %s in %.1fs: %r", self.shop_domain, wait, error)
            await asyncio.sleep(wait)
            attempt += 1

    async def mutate(
        self,
        mutation: Operation | str,
        variables: dict[str, Any] | None = None,
        *,
        idempotent: bool = False,
    ) -> dict[str, Any]:
        """Run a mutation and return its payload, or raise ``UserError`` if it returned any ``userErrors``.

        The mutation has to read ``userErrors``. Send one mutation at a time: use ``graphql`` for several
        together. See ``graphql`` for what is retried, and for ``idempotent``.
        """
        response = await self.graphql(mutation, variables, idempotent=idempotent)
        name, payload = next(iter(response["data"].items()))
        if payload is None:
            raise QueryError(f"{name} returned nothing", errors=[], data=response["data"])
        if errors := user_errors(payload):
            raise UserError(f"{name} was refused: {'; '.join(_describe(e) for e in errors)}", user_errors=errors)
        return cast(dict[str, Any], payload)

    async def _send(self, text: str, variables: dict[str, Any]) -> dict[str, Any]:
        token = self._access_token
        response = await self._post(text, variables, token)
        if response.status_code == 401 and self._token_refresh_callback:
            token = await self._refresh(self._token_refresh_callback, rejected=token)
            response = await self._post(text, variables, token)
        self._check_status(response)
        try:
            body = response.json()
        except ValueError:
            raise ServerError(f"{self.shop_domain} didn't answer in JSON: {response.text[:200]}") from None
        self._log_cost(body)
        self._check_errors(body)
        return cast(dict[str, Any], body)

    async def _post(self, text: str, variables: dict[str, Any], token: str) -> httpx.Response:
        body = {"query": text, "variables": variables}
        return await self._session.post(self.url, json=body, headers={"X-Shopify-Access-Token": token})

    async def _refresh(self, callback: TokenRefreshCallback, *, rejected: str) -> str:
        """Replace a rejected token, once however many requests it was rejected for."""
        earlier_failure = self._refresh_failure
        async with self._refresh_lock:
            if self._access_token != rejected:
                return self._access_token
            if self._refresh_failure and self._refresh_failure is not earlier_failure:
                raise self._refresh_failure  # it failed while this request was waiting for it
            try:
                self._access_token = await callback(rejected)
            except (RetryableError, httpx.TransportError) as error:
                # Not for graphql to retry: the request itself was answered, with a refusal.
                self._refresh_failure = TokenExpiredError(f"Couldn't refresh the token for {self.shop_domain}")
                raise self._refresh_failure from error
            except Exception as error:
                self._refresh_failure = error
                raise
            return self._access_token

    def _check_status(self, response: httpx.Response) -> None:
        status, text = response.status_code, response.text
        if status < 300:
            return
        message = f"{self.shop_domain} answered with HTTP {status}"
        if status == 429:
            raise ThrottledError(message, retry_after=retry_after(response))
        if status >= 500:
            raise ServerError(message)
        # Shopify has started to refuse tokens that don't expire, which needs a new token and not more access.
        if status == 401 or (status == 403 and "Non-expiring access tokens are no longer accepted" in text):
            raise TokenExpiredError(f"{self.shop_domain} no longer accepts the access token")
        kinds = {402: ShopUnavailableError, 404: ShopUnavailableError, 423: ShopUnavailableError, 403: ForbiddenError}
        raise kinds.get(status, ResponseError)(f"{message}: {text[:200]}", status_code=status, body=text)

    def _check_errors(self, body: dict[str, Any]) -> None:
        errors, data = body.get("errors"), body.get("data")
        if not errors:
            if data is None:
                raise ServerError(f"{self.shop_domain} answered without data or errors")
            return
        # Shopify sometimes sends just a message.
        errors = errors if isinstance(errors, list) else [errors]
        errors = [error if isinstance(error, dict) else {"message": str(error)} for error in errors]
        message = "; ".join(_describe(error) for error in errors)
        error = QueryError(message, errors=errors, data=data)
        if "THROTTLED" in error.codes:
            raise ThrottledError(message, retry_after=_time_to_afford(body))
        if error.codes & {"INTERNAL_SERVER_ERROR", "TIMEOUT"}:
            raise ServerError(message)
        if "ACCESS_DENIED" in error.codes:
            raise AccessDeniedError(message, errors=errors, data=data)
        raise error

    def _log_cost(self, body: dict[str, Any]) -> None:
        cost = (body.get("extensions") or {}).get("cost")
        if cost:
            logger.debug(
                "Query cost for %s: requested %s, actual %s, %s left",
                self.shop_domain,
                cost.get("requestedQueryCost"),
                cost.get("actualQueryCost"),
                (cost.get("throttleStatus") or {}).get("currentlyAvailable"),
            )

    ###########
    # Reading #
    ###########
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
        nodes = self.iterate(entity, fields, query=query, sort_key=sort_key, page_size=page_size, limit=limit)
        return [node async for node in nodes]

    def iterate(
        self,
        entity: str,
        fields: FieldsT,
        *,
        query: str = "",
        sort_key: str | None = None,
        page_size: int = 250,
        limit: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """``fetch`` for ``async for``. It reads each page only when you get to it."""
        if limit:
            page_size = min(page_size, limit)
        operation = queries.page(entity, fields, search=bool(query), sort_key=sort_key, page_size=page_size)
        return self.paginate(operation, {"query": query} if query else {}, limit=limit)

    async def paginate(
        self, operation: Operation | str, variables: dict[str, Any] | None = None, *, limit: int | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Run a query for every page of its connection, and go through all the nodes.

        The query must pass a ``$cursor`` variable as the connection's ``after``, and read ``pageInfo`` with
        ``hasNextPage`` and ``endCursor``. The connection can be nested in single objects, as in
        ``product { variants }``. Connections inside its nodes aren't paged: they stop at their ``first``.
        """
        cursor: str | None = None
        found = 0
        while limit is None or found < limit:
            response = await self.graphql(operation, {**(variables or {}), **({"cursor": cursor} if cursor else {})})
            connection = find_connection(response["data"])
            if connection is None:
                return
            nodes = connection["nodes"] if "nodes" in connection else [edge["node"] for edge in connection["edges"]]
            for node in nodes:
                if node is not None:
                    yield node
                    found += 1
                    if found == limit:
                        return
            page = connection.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                return
            if not page.get("endCursor") or page["endCursor"] == cursor:
                raise ValueError("Pagination didn't advance: pass $cursor as `after`, and read pageInfo.endCursor")
            cursor = page["endCursor"]

    async def get_entity_count(self, entity: ShopifyEntityCounts, *, query: str = "") -> int:
        """Count an entity, or just those matching a search. Not every count takes a search."""
        operation = queries.count(entity, search=bool(query))
        response = await self.graphql(operation, {"query": query} if query else {})
        return int(response["data"][entity]["count"])

    async def get_shop(self, fields: FieldsT = ()) -> dict[str, Any]:
        """The shop's name, email, domain, currency, time zone, owner and plan, with any other ``fields``."""
        response = await self.graphql(with_fields(queries.shop(), "shop", fields))
        return cast(dict[str, Any], response["data"]["shop"])

    async def list_access_scopes(self) -> list[str]:
        """The scopes the store has granted. See ``auth.missing_scopes`` for comparing them."""
        response = await self.graphql(queries.access_scopes())
        return [scope["handle"] for scope in response["data"]["appInstallation"]["accessScopes"]]

    async def run_shopifyql(self, query: str) -> ShopifyqlResult:
        """Run a ShopifyQL query, which reads the totals behind Shopify's own reports.

        It needs the ``read_reports`` scope and approval for protected customer data, and raises
        ``AccessDeniedError`` without either.
        """
        response = await self.graphql(queries.shopifyql(), {"query": query})
        payload = response["data"]["shopifyqlQuery"] or {}
        if errors := payload.get("parseErrors"):
            raise QueryError(f"Invalid ShopifyQL: {errors}", errors=[{"message": str(error)} for error in errors])
        table = payload.get("tableData") or {}
        return {"columns": table.get("columns") or [], "rows": table.get("rows") or []}

    ###################
    # Bulk operations #
    ###################
    async def fetch_bulk(
        self,
        entity: str,
        fields: FieldsT,
        *,
        query: str = "",
        children: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        """``fetch`` through a bulk operation, which suits large reads.

        Read nested connections with ``edges``. Shopify returns their nodes as rows of their own, with the
        parent's ID in ``__parentId``. Pass ``children`` to have them put back under their parents, as
        ``nest_rows`` explains::

            await client.fetch_bulk(
                "products", ["id", edges("variants", ["id", "sku"])], children={"ProductVariant": "variants"}
            )
        """
        operation = await self.run_bulk_operation_query(queries.bulk(entity, fields, query=query), timeout=timeout)
        rows = [row async for row in self.bulk_results(operation)]
        return rows if children is None else nest_rows(rows, children)

    async def run_bulk_operation_query(
        self,
        query: Operation | str,
        *,
        wait: bool = True,
        timeout: float | None = None,
        group_objects: bool = False,
    ) -> BulkOperation:
        """Run a query as a bulk operation. Read its results with ``bulk_results``.

        If the wait is cut short, the operation is canceled, so that it doesn't go on using one of the app's
        slots.

        Args:
            query: The query, with no ``first`` on its connections, and their nodes read through ``edges``.
            wait: Whether to wait for it to finish. If not, use ``wait_for_bulk_operation`` later, or subscribe
                to ``BULK_OPERATIONS_FINISH``.
            timeout: How many seconds to wait before giving up.
            group_objects: Write children straight after their parent, for ``iterate_nested``. This is slower.
        """
        text = query if isinstance(query, str) else query.render()
        operation = await self._submit_bulk(
            queries.bulk_operation_run_query(), {"query": text, "groupObjects": group_objects}
        )
        if not wait:
            return operation
        try:
            return await self.wait_for_bulk_operation(operation.id, timeout=timeout)
        except BaseException as error:
            ended = isinstance(error, BulkOperationError) and error.operation and error.operation.finished
            if not ended:
                with suppress(Exception):
                    async with asyncio.timeout(10):
                        await self.cancel_bulk_operation(operation.id)
            raise

    async def run_bulk_operation_mutation(
        self,
        mutation: Operation | str,
        rows: Iterable[Mapping[str, Any]],
        *,
        key: str | None = None,
        wait: bool = True,
        timeout: float | None = None,
    ) -> BulkOperation:
        """Run a mutation once for each row, which holds the mutation's variables.

        The operation can complete although some rows were refused, so check its results::

            operation = await client.run_bulk_operation_mutation(mutation, rows)
            results = await client.bulk_mutation_results(operation)

        If the wait is cut short the operation carries on, as canceling it would leave the work half done.

        Args:
            mutation: A mutation. Bulk operations allow one field in it, without an alias.
            rows: The variables for each run.
            key: Set this when the mutation takes a single variable, to pass rows without its name.
            wait: Whether to wait for it to finish.
            timeout: How many seconds to wait before giving up.
        """
        content = "".join(json.dumps({key: row} if key else row) + "\n" for row in rows)
        if not content:
            raise ValueError("There are no rows to send")
        text = mutation if isinstance(mutation, str) else mutation.render()
        upload = await self.staged_upload("BULK_MUTATION_VARIABLES", "variables.jsonl", content, "text/jsonl")
        operation = await self._submit_bulk(
            queries.bulk_operation_run_mutation(), {"mutation": text, "stagedUploadPath": upload.path}
        )
        return await self.wait_for_bulk_operation(operation.id, timeout=timeout) if wait else operation

    async def _submit_bulk(self, mutation: Operation, variables: dict[str, Any]) -> BulkOperation:
        try:
            payload = await self.mutate(mutation, variables)
        except UserError as error:
            if error.codes & {"OPERATION_IN_PROGRESS", "LIMIT_REACHED"}:
                raise BulkLimitError(str(error)) from error
            raise
        return BulkOperation.from_node(payload["bulkOperation"])

    async def get_bulk_operation(self, operation_id: str) -> BulkOperation | None:
        """The state of a bulk operation, or None if Shopify doesn't know it.

        Use this when a ``BULK_OPERATIONS_FINISH`` webhook arrives, with its ``admin_graphql_api_id``. The
        webhook doesn't say where the results are.
        """
        response = await self.graphql(queries.bulk_operation(), {"id": operation_id})
        node = response["data"]["node"]
        return BulkOperation.from_node(node) if node else None

    async def wait_for_bulk_operation(self, operation_id: str, *, timeout: float | None = None) -> BulkOperation:
        """Wait for a bulk operation to complete.

        Raises ``BulkOperationError`` if it fails or is canceled, or if ``timeout`` seconds go by.
        """
        clock = asyncio.get_running_loop().time
        deadline = clock() + (math.inf if timeout is None else timeout)
        pause = 1.0
        while True:
            operation = await self.get_bulk_operation(operation_id)
            if operation is None:
                raise BulkOperationError(f"There is no bulk operation {operation_id}")
            if operation.status == "COMPLETED":
                return operation
            if operation.finished:
                reason = f": {operation.error_code}" if operation.error_code else ""
                raise BulkOperationError(f"Bulk operation {operation.status}{reason}", operation=operation)
            if (remaining := deadline - clock()) <= 0:
                raise BulkOperationError(f"Bulk operation not finished after {timeout}s", operation=operation)
            await asyncio.sleep(min(pause, remaining))
            pause = min(pause * 1.5, 30.0)

    async def running_bulk_operations(self, type: BulkType) -> list[BulkOperation]:
        """The app's bulk operations of one type that haven't finished. Shopify runs five of each at once."""
        search = f"operation_type:{type.lower()} (status:created OR status:running OR status:canceling)"
        response = await self.graphql(queries.bulk_operations(), {"query": search})
        operations = [BulkOperation.from_node(node) for node in response["data"]["bulkOperations"]["nodes"]]
        # The search index runs behind.
        return [operation for operation in operations if not operation.finished]

    async def cancel_bulk_operation(self, operation_id: str) -> BulkOperation:
        """Ask for a bulk operation to be canceled, which takes a few seconds.

        A mutation may have changed things by then, with nothing in the results to say so.
        """
        payload = await self.mutate(queries.bulk_operation_cancel(), {"id": operation_id}, idempotent=True)
        return BulkOperation.from_node(payload["bulkOperation"])

    async def bulk_results(self, operation: BulkOperation) -> AsyncIterator[dict[str, Any]]:
        """Go through an operation's results a row at a time, without holding them all in memory.

        There are none if nothing matched. For an operation that didn't complete, these are whatever results
        Shopify kept. A dropped download carries on from where it stopped.
        """
        url = operation.url or operation.partial_data_url
        if not url:
            return
        position, failures, unfinished = 0, 0, b""
        while True:
            try:
                headers = {"Accept-Encoding": "identity", **({"Range": f"bytes={position}-"} if position else {})}
                async with self._storage.stream("GET", url, headers=headers) as response:
                    if response.status_code == 416:  # it had dropped after the last byte
                        break
                    await _check_storage(response)
                    # A server that ignores the range starts again from the beginning.
                    skip = 0 if response.status_code == 206 else position
                    async for chunk in response.aiter_bytes():
                        fresh = chunk[skip:]
                        skip = max(0, skip - len(chunk))
                        position += len(fresh)
                        *lines, unfinished = (unfinished + fresh).split(b"\n")
                        for line in filter(bytes.strip, lines):
                            failures = 0
                            yield _read_row(line, operation)
                break
            except (ServerError, httpx.TransportError) as error:
                if failures >= self._max_retries:
                    raise
                await asyncio.sleep(retry_wait(failures, error))
                failures += 1
        if unfinished.strip():
            yield _read_row(unfinished, operation)

    async def bulk_mutation_results(self, operation: BulkOperation) -> list[BulkMutationResult]:
        """What happened to each row of a bulk mutation. See ``BulkMutationResult``."""
        return parse_bulk_mutation_results([row async for row in self.bulk_results(operation)])

    #########
    # Files #
    #########
    async def staged_upload(
        self, resource: UploadResource, filename: str, content: bytes | str, mime_type: str
    ) -> StagedUpload:
        """Upload a file for Shopify to read, to pass to a mutation such as ``fileCreate``.

        Args:
            resource: What the file is for, e.g. "IMAGE", "VIDEO" or "FILE".
            filename: The file's name, with its extension.
            content: The file itself.
            mime_type: The file's type, e.g. "image/png".
        """
        data = content.encode() if isinstance(content, str) else content
        upload = {
            "resource": resource,
            "filename": filename,
            "mimeType": mime_type,
            "httpMethod": "POST",
            "fileSize": str(len(data)),
        }
        payload = await self.mutate(queries.staged_uploads_create(), {"input": [upload]}, idempotent=True)
        target = payload["stagedTargets"][0]
        form = {parameter["name"]: parameter["value"] for parameter in target["parameters"]}

        async def send() -> None:
            files = {"file": (filename, data, mime_type)}
            await _check_storage(await self._storage.post(target["url"], data=form, files=files))

        await retrying(send, self._max_retries)
        path = form.get("key", "")
        # For some resources this is only the address of the storage.
        resource_url = target["resourceUrl"]
        return StagedUpload(target["url"] + path if resource_url in (None, target["url"]) else resource_url, path)

    ############
    # Webhooks #
    ############
    async def get_webhook_subscriptions(self) -> list[WebhookSubscriptionResult]:
        """The app's webhook subscriptions on this shop, without those in its TOML file."""
        return cast(list[WebhookSubscriptionResult], await self.fetch("webhookSubscriptions", ["id", "topic", "uri"]))

    async def subscribe_to_topic(
        self, topic: ShopifyWebhookTopic, subscription: WebhookSubscriptionInput
    ) -> WebhookSubscriptionResult:
        """Subscribe to a webhook topic, over HTTPS, EventBridge or Pub/Sub. It needs the topic's read scope."""
        variables = {"topic": topic, "webhookSubscription": subscription}
        payload = await self.mutate(queries.webhook_subscription_create(), variables)
        return cast(WebhookSubscriptionResult, payload["webhookSubscription"])

    async def delete_webhook_subscription(self, subscription_id: str) -> None:
        """Delete a webhook subscription by its GID."""
        await self.mutate(queries.webhook_subscription_delete(), {"id": subscription_id})

    ##############
    # Metafields #
    ##############
    async def get_metafield_definitions(
        self, owner_type: MetafieldOwnerType, *, namespace: str | None = None, key: str | None = None
    ) -> list[MetafieldDefinitionResult]:
        """The metafield definitions for a type of resource, such as "PRODUCT"."""
        variables: dict[str, str] = {"ownerType": owner_type}
        variables |= {"namespace": namespace} if namespace else {}
        variables |= {"key": key} if key else {}
        operation = queries.metafield_definitions(namespace=bool(namespace), key=bool(key))
        return cast(list[MetafieldDefinitionResult], [node async for node in self.paginate(operation, variables)])

    async def create_metafield_definition(self, definition: MetafieldDefinitionInput) -> MetafieldDefinitionResult:
        """Create a metafield definition from a ``MetafieldDefinitionInput``."""
        payload = await self.mutate(queries.metafield_definition_create(), {"definition": definition})
        return cast(MetafieldDefinitionResult, payload["createdDefinition"])

    async def delete_metafield_definition(
        self, definition_id: str, *, delete_associated_metafields: bool = False
    ) -> None:
        """Delete a metafield definition, and on request every metafield that uses it."""
        variables = {"id": definition_id, "deleteAllAssociatedMetafields": delete_associated_metafields}
        await self.mutate(queries.metafield_definition_delete(), variables)

    async def set_metafields(self, metafields: list[MetafieldsSetInput]) -> list[MetafieldResult]:
        """Write metafields, 25 to a call. A refused call raises, and leaves the calls before it written."""
        # Once written, the digest no longer matches, so a repeat would be refused.
        repeatable = not any("compareDigest" in metafield for metafield in metafields)
        written: list[MetafieldResult] = []
        for batch in batches(metafields, METAFIELDS_SET_LIMIT):
            payload = await self.mutate(queries.metafields_set(), {"metafields": batch}, idempotent=repeatable)
            written.extend(payload["metafields"])
        return written

    async def compare_and_set_metafields(self, metafields: list[MetafieldsSetInput]) -> CompareAndSetResult:
        """Write up to 25 metafields if their ``compareDigest`` still matches.

        If one has changed none are written, and the ``userErrors`` returned have the code ``STALE_OBJECT``.
        That's an answer rather than a failure, so it isn't raised.
        """
        response = await self.graphql(queries.metafields_set(), {"metafields": metafields})
        return cast(CompareAndSetResult, response["data"]["metafieldsSet"])

    async def delete_metafields(self, metafields: list[MetafieldIdentifierInput]) -> list[DeletedMetafield]:
        """Delete metafields, and return those that were there to delete."""
        deleted: list[DeletedMetafield] = []
        for batch in batches(metafields, INPUT_LIMIT):
            payload = await self.mutate(queries.metafields_delete(), {"metafields": batch}, idempotent=True)
            deleted.extend(metafield for metafield in payload["deletedMetafields"] if metafield is not None)
        return deleted

    async def metafields_bulk_set(self, metafields: list[MetafieldsSetInput], *, wait: bool = True) -> BulkOperation:
        """Write metafields in a bulk operation, 25 to a row."""
        rows = [{"metafields": batch} for batch in batches(metafields, METAFIELDS_SET_LIMIT)]
        return await self.run_bulk_operation_mutation(queries.metafields_set(), rows, wait=wait)

    ###############
    # Metaobjects #
    ###############
    async def upsert_metaobject(
        self, metaobject_type: str, fields: list[MetaobjectFieldInput], *, existing_gid: str | None = None
    ) -> str:
        """Create a metaobject, or update the one given, and return its GID."""
        if existing_gid:
            variables = {"id": existing_gid, "metaobject": {"fields": fields}}
            payload = await self.mutate(queries.metaobject_update(), variables, idempotent=True)
        else:
            variables = {"metaobject": {"type": metaobject_type, "fields": fields}}
            payload = await self.mutate(queries.metaobject_create(), variables)
        return str(payload["metaobject"]["id"])

    async def delete_metaobject(self, gid: str) -> None:
        """Delete a metaobject."""
        await self.mutate(queries.metaobject_delete(), {"id": gid})

    async def find_metaobject_by_field(
        self, metaobject_type: str, field_key: str, field_value: str
    ) -> MetaobjectResult | None:
        """The first metaobject of a type with this value in a field. Reads them one page at a time to find it."""
        async for node in self.paginate(queries.metaobjects(), {"type": metaobject_type}):
            if any(field["key"] == field_key and field["value"] == field_value for field in node["fields"]):
                return cast(MetaobjectResult, node)
        return None

    ###################################
    # Products, inventory, publishing #
    ###################################
    async def tags_add(self, resource_id: str, tags: list[str]) -> None:
        """Add tags to a product, order, customer, draft order or article."""
        await self.mutate(queries.tags_add(), {"id": resource_id, "tags": tags}, idempotent=True)

    async def tags_remove(self, resource_id: str, tags: list[str]) -> None:
        """Remove tags from a product, order, customer, draft order or article."""
        await self.mutate(queries.tags_remove(), {"id": resource_id, "tags": tags}, idempotent=True)

    async def tags_bulk_add(self, rows: list[TagsRow], *, wait: bool = True) -> BulkOperation:
        """Add tags in a bulk operation. Each row is ``{"id": "gid://shopify/Product/1", "tags": ["sale"]}``."""
        return await self.run_bulk_operation_mutation(queries.tags_add(), rows, wait=wait)

    async def tags_bulk_remove(self, rows: list[TagsRow], *, wait: bool = True) -> BulkOperation:
        """Remove tags in a bulk operation. Each row is ``{"id": "gid://shopify/Product/1", "tags": ["sale"]}``."""
        return await self.run_bulk_operation_mutation(queries.tags_remove(), rows, wait=wait)

    async def products_bulk_update(self, rows: list[ProductUpdateInput], *, wait: bool = True) -> BulkOperation:
        """Update products in a bulk operation. Each row is a ``ProductUpdateInput``, with an ``id``."""
        return await self.run_bulk_operation_mutation(queries.product_update(), rows, key="product", wait=wait)

    async def update_variant_prices(
        self, product_id: str, variants: list[ProductVariantsBulkInput]
    ) -> list[dict[str, Any]]:
        """Update variants of one product. Each has an ``id``, with a ``price`` or ``compareAtPrice``."""
        variables = {"productId": product_id, "variants": variants}
        payload = await self.mutate(queries.product_variants_bulk_update(), variables, idempotent=True)
        return cast(list[dict[str, Any]], payload["productVariants"])

    async def product_variants_bulk_update(
        self, rows: list[ProductVariantsRow], *, wait: bool = True, allow_partial_updates: bool = False
    ) -> BulkOperation:
        """Update the variants of many products in a bulk operation. Each row is one product::

            {"productId": "gid://shopify/Product/1", "variants": [{"id": ..., "price": "9.99"}]}

        With ``allow_partial_updates``, a variant that can't be updated doesn't stop the rest of its product.
        Costs belong to the inventory item: see ``inventory_items_bulk_update``.
        """
        variables = [{**row, "allowPartialUpdates": allow_partial_updates} for row in rows]
        return await self.run_bulk_operation_mutation(queries.product_variants_bulk_update(), variables, wait=wait)

    async def reorder_product_variants(self, product_id: str, positions: list[ProductVariantPositionInput]) -> None:
        """Reorder a product's variants. Positions start at 1.

        Send every variant: a partial list can leave one a position short of where you put it.
        """
        variables = {"productId": product_id, "positions": positions}
        await self.mutate(queries.product_variants_bulk_reorder(), variables)

    async def inventory_items_bulk_update(self, rows: list[InventoryItemRow], *, wait: bool = True) -> BulkOperation:
        """Update inventory items in a bulk operation.

        Each row is ``{"id": "gid://shopify/InventoryItem/1", "input": {"cost": "4.50"}}``.
        """
        return await self.run_bulk_operation_mutation(queries.inventory_item_update(), rows, wait=wait)

    async def publishables_bulk_publish(self, rows: list[PublishableRow], *, wait: bool = True) -> BulkOperation:
        """Publish products or collections in a bulk operation. Each row is one of them::

        {"id": "gid://shopify/Product/1", "input": [{"publicationId": "gid://shopify/Publication/1"}]}
        """
        return await self.run_bulk_operation_mutation(queries.publishable_publish(), rows, wait=wait)

    async def publishables_bulk_unpublish(self, rows: list[PublishableRow], *, wait: bool = True) -> BulkOperation:
        """Unpublish products or collections in a bulk operation, with rows as for publishing."""
        return await self.run_bulk_operation_mutation(queries.publishable_unpublish(), rows, wait=wait)

    ###########
    # Billing #
    ###########
    async def create_subscription(
        self,
        name: str,
        price: str | float,
        return_url: str,
        *,
        currency: str = "USD",
        interval: Literal["EVERY_30_DAYS", "ANNUAL"] = "EVERY_30_DAYS",
        trial_days: int = 0,
        discount: str | float | None = None,
        test: bool = False,
    ) -> SubscriptionCreated:
        """Offer the merchant a recurring subscription to the app.

        Args:
            name: The plan's name, which the merchant sees.
            price: The price for each interval.
            return_url: Where Shopify sends the merchant afterwards.
            currency: The price's currency code.
            interval: How often they pay.
            trial_days: Free days before the first charge.
            discount: An amount to take off the price, for as long as the subscription lasts.
            test: Create a charge that's never billed.
        """
        pricing: dict[str, Any] = {"price": {"amount": price, "currencyCode": currency}, "interval": interval}
        if discount is not None:
            pricing["discount"] = {"value": {"amount": discount}}
        variables = {
            "name": name,
            "returnUrl": return_url,
            "trialDays": trial_days,
            "test": test,
            "lineItems": [{"plan": {"appRecurringPricingDetails": pricing}}],
        }
        payload = await self.mutate(queries.app_subscription_create(), variables)
        return {"id": payload["appSubscription"]["id"], "confirmationUrl": payload["confirmationUrl"]}

    async def list_active_subscriptions(self) -> list[dict[str, Any]]:
        """The app's active subscriptions on this shop, with the price and discount of each recurring line."""
        response = await self.graphql(queries.active_subscriptions())
        return cast(list[dict[str, Any]], response["data"]["appInstallation"]["activeSubscriptions"])

    async def check_subscription(self, subscription_id: str) -> bool:
        """Whether a subscription is active."""
        response = await self.graphql(queries.app_subscription(), {"id": subscription_id})
        return (response["data"]["node"] or {}).get("status") == "ACTIVE"

    async def cancel_subscription(self, subscription_id: str) -> None:
        """Cancel a subscription."""
        await self.mutate(queries.app_subscription_cancel(), {"id": subscription_id})

    #################
    # URL redirects #
    #################
    async def upload_redirect_csv(self, rows: list[RedirectRow]) -> str:
        """Upload redirects as a CSV file and return its URL, to pass to ``create_redirects_import``."""
        file = StringIO()
        writer = csv.writer(file)
        writer.writerow(["Redirect from", "Redirect to"])
        writer.writerows([row["source_url"], row["target_url"]] for row in rows)
        name = f"{uuid.uuid4()}.csv"
        return (await self.staged_upload("URL_REDIRECT_IMPORT", name, file.getvalue(), "text/csv")).resource_url

    async def create_redirects_import(self, url: str) -> str:
        """Create an import from an uploaded CSV file and return its ID, to pass to ``submit_redirects_import``."""
        payload = await self.mutate(queries.url_redirect_import_create(), {"url": url})
        return str(payload["urlRedirectImport"]["id"])

    async def submit_redirects_import(self, import_id: str) -> JobResult:
        """Start an import. Shopify emails the store owner when it finishes."""
        payload = await self.mutate(queries.url_redirect_import_submit(), {"id": import_id})
        return cast(JobResult, payload["job"])

    ###############
    # Collections #
    ###############
    async def create_manual_collection(self, collection: CollectionCreateInput) -> dict[str, Any]:
        """Create a collection with no products in it. ``title`` is required."""
        payload = await self.mutate(queries.collection_create(), {"collection": collection})
        return cast(dict[str, Any], payload["collection"])

    async def update_collection(self, collection: CollectionUpdateInput) -> dict[str, Any]:
        """Change the fields given of the collection with this ``id``."""
        payload = await self.mutate(queries.collection_update(), {"collection": collection}, idempotent=True)
        return cast(dict[str, Any], payload["collection"])

    async def duplicate_collection(
        self, collection_id: str, new_title: str, *, copy_publications: bool = False
    ) -> dict[str, Any]:
        """Duplicate a collection, with everything that decides what is in it.

        Unless you set ``copy_publications``, shoppers can't see the duplicate until it's published. When
        Shopify copies the products in the background, the result has the ``job``.
        """
        duplicate = {"collectionId": collection_id, "newTitle": new_title, "copyPublications": copy_publications}
        payload = await self.mutate(queries.collection_duplicate(), {"input": duplicate})
        job = {"job": payload["job"]} if payload["job"] else {}
        return {**payload["collection"], **job}

    async def delete_collection(self, collection_id: str) -> None:
        """Delete a collection. Its products aren't deleted."""
        await self.mutate(queries.collection_delete(), {"input": {"id": collection_id}})

    async def reorder_products_in_collection(self, collection_id: str, moves: list[MoveInput]) -> JobResult:
        """Move products within a collection that is sorted by hand.

        Each move depends on those before it, so after an ``OutcomeUnknownError`` read the order again first.
        """
        payload = await self.mutate(queries.collection_reorder_products(), {"id": collection_id, "moves": moves})
        return cast(JobResult, payload["job"])

    async def add_products_to_collection(self, collection_id: str, product_ids: list[str]) -> list[JobResult]:
        """Add products to a collection by hand.

        A collection holds the products of all its sources. These go into its own source of
        hand-picked products, which is created if it doesn't have one. Sources with conditions, and
        those shared between collections, are left alone.

        Returns the jobs Shopify started, which may still be running.
        """
        source_id = _hand_picked_source_id(await self._own_collection_sources(collection_id))
        jobs: list[JobResult] = []
        for batch in batches(product_ids, INPUT_LIMIT):
            if source_id:
                change = _selection_change(source_id, "selectionsToAdd", batch)
            else:
                # Shopify refuses an empty source, so it's created with the first products.
                source = {
                    "title": "Selected products",
                    "targetType": "PRODUCTS",
                    "inclusion": {"selections": _selections(batch)},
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

        Returns the jobs Shopify started, which may still be running.
        """
        jobs: list[JobResult] = []
        for source in await self._own_collection_sources(collection_id):
            for batch in batches(product_ids, INPUT_LIMIT):
                change = _selection_change(source["id"], "selectionsToRemove", batch)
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
        response = await self.graphql(queries.collection_source_selections(), {"id": source_id})
        selections = response["data"]["node"]["inclusion"]["selections"]
        # A batch is no bigger than a page, so a second page always holds something else.
        if selections["pageInfo"]["hasNextPage"]:
            return False
        return {node["product"]["id"] for node in selections["nodes"]} <= set(product_ids)

    async def _own_collection_sources(self, collection_id: str) -> list[dict[str, Any]]:
        response = await self.graphql(queries.collection_sources(), {"id": collection_id})
        collection = response["data"]["collection"]
        if collection is None:
            raise ValueError(f"There is no collection {collection_id}")
        return _own_sources(collection)

    async def _update_collection_sources(self, collection_id: str, change: dict[str, Any]) -> dict[str, Any]:
        # Selecting a product twice changes nothing, but a source would be created twice.
        repeatable = "sourcesToUpdate" in change
        variables = {"collection": {"id": collection_id, **change}}
        return await self.mutate(queries.collection_update_sources(), variables, idempotent=repeatable)


def _describe(error: dict[str, Any]) -> str:
    """One of Shopify's errors in a few words."""
    where = ".".join(str(part) for part in error.get("field") or [])
    return f"{where}: {error.get('message')}" if where else str(error.get("message"))


def _time_to_afford(body: dict[str, Any]) -> float | None:
    """Seconds until the shop's rate limit has room for the query it just refused."""
    cost = (body.get("extensions") or {}).get("cost") or {}
    limit = cost.get("throttleStatus") or {}
    try:
        return float(max(0, cost["requestedQueryCost"] - limit["currentlyAvailable"]) / limit["restoreRate"])
    except (KeyError, TypeError, ZeroDivisionError):
        return None


async def _check_storage(response: httpx.Response) -> None:
    if response.status_code < 300:
        return
    await response.aread()
    message = f"Shopify's file storage answered with HTTP {response.status_code}"
    if response.status_code >= 500:
        raise ServerError(message)
    raise ResponseError(message, status_code=response.status_code, body=response.text)


def _read_row(line: bytes, operation: BulkOperation) -> dict[str, Any]:
    try:
        row = json.loads(line)
    except ValueError:
        row = None
    if not isinstance(row, dict):
        raise BulkOperationError(f"The results aren't JSONL: {line[:200]!r}", operation=operation)
    return row


def _own_sources(collection: dict[str, Any]) -> list[dict[str, Any]]:
    """The sources that pick products for this collection alone. Other kinds have no ``shareable``."""
    return [s for s in collection["sources"] if s.get("shareable") is False and s["targetType"] == "PRODUCTS"]


def _hand_picked_source_id(sources: list[dict[str, Any]]) -> str | None:
    return next((source["id"] for source in sources if not source["inclusion"]["conditions"]), None)


def _selections(product_ids: list[str]) -> list[dict[str, str]]:
    return [{"productId": product_id} for product_id in product_ids]


def _selection_change(source_id: str, change: str, product_ids: list[str]) -> dict[str, Any]:
    return {"sourcesToUpdate": [{"condition": {"id": source_id, "inclusion": {change: _selections(product_ids)}}}]}

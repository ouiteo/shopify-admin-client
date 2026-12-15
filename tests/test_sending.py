"""Retries, rate limits, errors and tokens."""

import asyncio
import logging
from typing import Any

import httpx
import pytest

from shopify_admin_client import (
    AccessDeniedError,
    Field,
    ForbiddenError,
    Operation,
    OutcomeUnknownError,
    Query,
    QueryError,
    ResponseError,
    ServerError,
    ShopifyClient,
    ShopifyClientError,
    ShopUnavailableError,
    ThrottledError,
    TokenExpiredError,
    UserError,
)

from .conftest import URL, FakeShopify

SHOP = Operation(type="query", name="shop", queries=[Query(name="shop", fields=["id"])])
DELETE = "mutation remove { productDelete { deletedProductId userErrors { message } } }"


async def test_a_query_can_be_an_operation_or_a_string(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(shop={"id": 1})
    shopify.data(shop={"id": 1})
    assert await client.graphql(SHOP) == {"data": {"shop": {"id": 1}}}
    assert await client.graphql("query mine { shop { id } }", {"a": 1}) == {"data": {"shop": {"id": 1}}}
    assert shopify.sent == [("shop", {}), ("mine", {"a": 1})]
    request = shopify.http.get_requests()[0]
    assert request.headers["X-Shopify-Access-Token"] == "token"


@pytest.mark.parametrize("status", [500, 502, 503, 504, 520, 524])
async def test_queries_survive_server_errors(shopify: FakeShopify, client: ShopifyClient, status: int) -> None:
    shopify.status(status)
    shopify.data(shop={"id": 1})
    assert await client.graphql(SHOP)


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError, httpx.ConnectError])
async def test_queries_survive_a_dropped_connection(
    shopify: FakeShopify, client: ShopifyClient, error: type[httpx.TransportError]
) -> None:
    shopify.fails(error)
    shopify.data(shop={"id": 1})
    assert await client.graphql(SHOP)


@pytest.mark.parametrize("code", ["INTERNAL_SERVER_ERROR", "TIMEOUT", "THROTTLED"])
async def test_queries_survive_temporary_graphql_errors(shopify: FakeShopify, client: ShopifyClient, code: str) -> None:
    shopify.errors(code)
    shopify.data(shop={"id": 1})
    assert await client.graphql(SHOP)


async def test_an_answer_that_is_not_json_or_is_empty_is_retried(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.status(200, "<html>")
    shopify.http.add_response(url=URL, json={"data": None})
    shopify.data(shop={"id": 1})
    assert await client.graphql(SHOP)


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout])
async def test_a_mutation_that_was_never_sent_is_retried(
    shopify: FakeShopify, client: ShopifyClient, error: type[httpx.TransportError]
) -> None:
    shopify.fails(error)
    shopify.status(429)
    shopify.errors("THROTTLED")
    shopify.mutation("productDelete", deletedProductId="1")
    assert (await client.mutate(DELETE))["deletedProductId"] == "1"


@pytest.mark.parametrize("failure", [httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError, 503, "TIMEOUT"])
async def test_a_mutation_that_may_have_run_is_not_sent_again(
    shopify: FakeShopify, client: ShopifyClient, failure: type[httpx.TransportError] | int | str
) -> None:
    if isinstance(failure, int):
        shopify.status(failure)
    elif isinstance(failure, str):
        shopify.errors(failure)
    else:
        shopify.fails(failure)
    with pytest.raises(OutcomeUnknownError):
        await client.mutate(DELETE)
    assert len(shopify.sent) == 1


async def test_a_mutation_that_can_run_twice_is_retried_like_a_query(
    shopify: FakeShopify, client: ShopifyClient
) -> None:
    shopify.fails(httpx.ReadTimeout)
    shopify.mutation("productDelete", deletedProductId="1")
    assert await client.mutate(DELETE, idempotent=True)


@pytest.mark.parametrize("failure", [httpx.ConnectTimeout, 503])
async def test_retries_run_out(
    shopify: FakeShopify, waits: list[float], failure: type[httpx.TransportError] | int
) -> None:
    for _ in range(3):
        shopify.status(failure) if isinstance(failure, int) else shopify.fails(failure)
    async with ShopifyClient("shop", "token", max_retries=2) as client:
        with pytest.raises((httpx.ConnectTimeout, ServerError)):
            await client.graphql(SHOP)
    assert 0.5 <= waits[0] <= 1 <= waits[1] <= 2


async def test_waits_as_long_as_shopify_asks(shopify: FakeShopify, client: ShopifyClient, waits: list[float]) -> None:
    shopify.status(429, **{"Retry-After": "7.5"})
    shopify.data(shop={"id": 1})
    await client.graphql(SHOP)
    assert 7.5 <= waits[0] <= 8.5


async def test_waits_until_the_query_can_be_afforded(
    shopify: FakeShopify, client: ShopifyClient, waits: list[float]
) -> None:
    shopify.errors(
        "THROTTLED",
        cost={
            "requestedQueryCost": 900,
            "actualQueryCost": None,
            "throttleStatus": {"maximumAvailable": 2000, "currentlyAvailable": 100, "restoreRate": 100},
        },
    )
    shopify.data(shop={"id": 1})
    await client.graphql(SHOP)
    assert 8 <= waits[0] <= 9


async def test_a_very_long_wait_is_left_to_the_caller(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.status(429, **{"Retry-After": "3600"})
    with pytest.raises(ThrottledError) as caught:
        await client.graphql(SHOP)
    assert caught.value.retry_after == 3600


async def test_a_retry_after_date_is_ignored(shopify: FakeShopify, client: ShopifyClient, waits: list[float]) -> None:
    shopify.status(429, **{"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    shopify.data(shop={"id": 1})
    await client.graphql(SHOP)
    assert waits[0] <= 1


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, ResponseError),
        (402, ShopUnavailableError),
        (404, ShopUnavailableError),
        (423, ShopUnavailableError),
        (403, ForbiddenError),
    ],
)
async def test_http_errors(shopify: FakeShopify, client: ShopifyClient, status: int, kind: type[ResponseError]) -> None:
    shopify.status(status, "why")
    with pytest.raises(kind) as caught:
        await client.graphql(SHOP)
    assert (caught.value.status_code, caught.value.body) == (status, "why")


async def test_graphql_errors_keep_the_data_that_came_with_them(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.errors("MAX_COST_EXCEEDED", data={"shop": {"id": 1}})
    with pytest.raises(QueryError, match="it was MAX_COST_EXCEEDED") as caught:
        await client.graphql(SHOP)
    assert caught.value.codes == {"MAX_COST_EXCEEDED"}
    assert caught.value.data == {"shop": {"id": 1}}


async def test_an_error_can_be_just_a_message(shopify: FakeShopify, client: ShopifyClient) -> None:
    for errors in ("Not Found", ["Not Found"]):
        shopify.http.add_response(url=URL, json={"errors": errors})
        with pytest.raises(QueryError, match="Not Found") as caught:
            await client.graphql(SHOP)
        assert caught.value.codes == set()


async def test_access_denied_says_what_is_needed(shopify: FakeShopify, client: ShopifyClient) -> None:
    denied = {"code": "ACCESS_DENIED", "requiredAccess": "`read_orders` access scope."}
    shopify.http.add_response(url=URL, json={"errors": [{"message": "Access denied", "extensions": denied}]})
    with pytest.raises(AccessDeniedError) as caught:
        await client.fetch("orders", ["id"])
    assert caught.value.required_access == ["`read_orders` access scope."]


async def test_user_errors_are_raised_with_their_details(shopify: FakeShopify, client: ShopifyClient) -> None:
    errors: list[dict[str, Any]] = [
        {"field": ["input", "id"], "message": "is gone", "code": "NOT_FOUND"},
        {"field": None, "message": "No"},
    ]
    shopify.mutation("productDelete", *errors)
    with pytest.raises(UserError, match=r"productDelete was refused: input\.id: is gone; No") as caught:
        await client.mutate(DELETE)
    assert caught.value.user_errors == errors
    assert caught.value.codes == {"NOT_FOUND"}


async def test_user_errors_of_another_name_are_raised(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(productCreateMedia={"mediaUserErrors": [{"message": "Too big"}]})
    with pytest.raises(UserError, match="Too big"):
        await client.mutate("mutation { productCreateMedia { mediaUserErrors { message } } }")


async def test_a_mutation_without_a_payload_raises(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(productDelete=None)
    with pytest.raises(QueryError, match="productDelete returned nothing"):
        await client.mutate(DELETE)


@pytest.mark.parametrize(("status", "text"), [(401, ""), (403, "Non-expiring access tokens are no longer accepted")])
async def test_a_token_shopify_no_longer_accepts(
    shopify: FakeShopify, client: ShopifyClient, status: int, text: str
) -> None:
    shopify.status(status, text)
    with pytest.raises(TokenExpiredError):
        await client.graphql(SHOP)


async def test_an_expired_token_is_refreshed_once_for_many_requests(shopify: FakeShopify) -> None:
    rejected = []

    async def refresh(token: str) -> str:
        rejected.append(token)
        return "fresh"

    async def answer(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)
        if request.headers["X-Shopify-Access-Token"] == "fresh":
            return httpx.Response(200, json={"data": {"shop": {"id": 1}}})
        return httpx.Response(401)

    shopify.http.add_callback(answer, url=URL, is_reusable=True)
    async with ShopifyClient("shop", "stale", token_refresh_callback=refresh) as client:
        await asyncio.gather(*[client.graphql(SHOP) for _ in range(5)])
    assert rejected == ["stale"]


async def test_a_refreshed_token_that_is_rejected_too_raises(shopify: FakeShopify) -> None:
    async def refresh(token: str) -> str:
        return "also stale"

    shopify.status(401)
    shopify.status(401)
    async with ShopifyClient("shop", "stale", token_refresh_callback=refresh) as client:
        with pytest.raises(TokenExpiredError):
            await client.graphql(SHOP)


async def test_a_refresh_that_fails_is_not_mistaken_for_the_request_failing(shopify: FakeShopify) -> None:
    async def refresh(token: str) -> str:
        raise ServerError("no token today")

    shopify.status(401)
    async with ShopifyClient("shop", "stale", token_refresh_callback=refresh) as client:
        with pytest.raises(TokenExpiredError, match="Couldn't refresh"):
            await client.mutate(DELETE)


@pytest.mark.parametrize(("failure", "raised"), [(LookupError, LookupError), (ServerError, TokenExpiredError)])
async def test_a_failed_refresh_is_shared_by_the_requests_waiting_for_it(
    shopify: FakeShopify, failure: type[Exception], raised: type[Exception]
) -> None:
    calls = []

    async def refresh(token: str) -> str:
        calls.append(token)
        await asyncio.sleep(0)
        raise failure("no token today")

    async def refuse(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)
        return httpx.Response(401)

    shopify.http.add_callback(refuse, url=URL, is_reusable=True)
    async with ShopifyClient("shop", "stale", token_refresh_callback=refresh) as client:
        found = await asyncio.gather(*[client.graphql(SHOP) for _ in range(5)], return_exceptions=True)
        assert [type(error) for error in found] == [raised] * 5
        assert len(calls) == 1
        with pytest.raises(raised):  # a later request tries again
            await client.graphql(SHOP)
    assert len(calls) == 2


async def test_the_shop_can_be_a_name_or_a_domain_but_nothing_else() -> None:
    for name in ("my-shop", " My-Shop.myshopify.com "):
        assert ShopifyClient(name, "token").shop_domain == "my-shop.myshopify.com"
    for name in ("", "evil.com/x", "a.b", "shop.myshopify.com.evil.com", "shop#.myshopify.com"):
        with pytest.raises(ShopifyClientError):
            ShopifyClient(name, "token")


async def test_query_costs_are_logged(
    shopify: FakeShopify, client: ShopifyClient, caplog: pytest.LogCaptureFixture
) -> None:
    cost = {"requestedQueryCost": 12, "actualQueryCost": 3, "throttleStatus": {"currentlyAvailable": 1997}}
    shopify.http.add_response(url=URL, json={"data": {}, "extensions": {"cost": cost}})
    with caplog.at_level(logging.DEBUG, logger="shopify_admin_client"):
        await client.graphql(Query(name="shop", fields=[Field(name="id")]).render())
    assert "requested 12, actual 3, 1997 left" in caplog.text


async def test_only_the_shop_is_reached_through_the_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    proxies: list[object] = []
    real = httpx.AsyncClient.__init__

    def record(self: httpx.AsyncClient, **kwargs: object) -> None:
        proxies.append(kwargs.get("proxy"))
        real(self, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx.AsyncClient, "__init__", record)
    ShopifyClient("shop", "token", proxy="http://127.0.0.1:8080")
    assert proxies == ["http://127.0.0.1:8080", None]

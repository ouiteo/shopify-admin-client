import json
from typing import Any

import pytest
from pytest_httpx import HTTPXMock

from shopify_admin_client import Argument, Field, Operation, Query, ShopifyClient, Variable
from shopify_admin_client.exceptions import InvalidRequest, MetafieldUserError, QueryError, UserError
from shopify_admin_client.types import MetafieldInput


def page(*ids: str, cursor: str | None = None) -> dict[str, Any]:
    info = {"hasNextPage": cursor is not None, "endCursor": cursor}
    return {"data": {"products": {"nodes": [{"id": i} for i in ids], "pageInfo": info}}}


def sent(httpx_mock: HTTPXMock) -> list[dict[str, Any]]:
    return [json.loads(request.content) for request in httpx_mock.get_requests()]


async def test_fetch_reads_every_page(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(json=page("1", "2", cursor="next"))
    httpx_mock.add_response(json=page("3"))
    async with ShopifyClient("shop", "token") as client:
        nodes = await client.fetch("products", ["id"], query="status:active", sort_key="UPDATED_AT")

    assert [node["id"] for node in nodes] == ["1", "2", "3"]
    first, second = sent(httpx_mock)
    assert "sortKey: UPDATED_AT" in first["query"]
    assert first["variables"] == {"query": "status:active"}
    assert second["variables"] == {"query": "status:active", "cursor": "next"}


async def test_fetch_without_a_search_declares_none(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(json=page("1"))
    async with ShopifyClient("shop", "token") as client:
        await client.fetch("products", ["id", Field(name="variants", fields=["id"])])
    assert "$query" not in sent(httpx_mock)[0]["query"]


async def test_fetch_stops_at_the_limit(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(json=page("1", "2", cursor="next"))
    async with ShopifyClient("shop", "token") as client:
        assert len(await client.fetch("products", ["id"], limit=2)) == 2
    assert "first: 2" in sent(httpx_mock)[0]["query"]


async def test_pagination_that_does_not_advance_raises(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(json=page("1", cursor="same"), is_reusable=True)
    async with ShopifyClient("shop", "token") as client:
        with pytest.raises(QueryError, match="did not advance"):
            await client.fetch("products", ["id"])


async def test_pagination_finds_a_connection_beside_other_fields(httpx_mock: HTTPXMock) -> None:
    info = {"hasNextPage": False, "endCursor": None}
    collection = {
        "id": "c",
        "ruleSet": None,
        "count": 3,
        "products": {"edges": [{"node": {"id": "1"}}], "pageInfo": info},
    }
    httpx_mock.add_response(json={"data": {"collection": collection}})
    operation = Operation(
        type="query",
        variables=[Variable(name="cursor", type="String")],
        queries=[Query(name="collection", arguments=[Argument(name="after", value="$cursor")], fields=["id"])],
    )
    async with ShopifyClient("shop", "token") as client:
        assert await client.graphql_call_with_pagination(operation) == [{"id": "1"}]


async def test_fetch_bulk_returns_the_files_rows(httpx_mock: HTTPXMock) -> None:
    operation = {"id": "gid://shopify/BulkOperation/1", "status": "COMPLETED", "objectCount": "2"}
    httpx_mock.add_response(json={"data": {"bulkOperations": {"nodes": []}}})
    httpx_mock.add_response(json={"data": {"bulkOperationRunQuery": {"bulkOperation": operation, "userErrors": []}}})
    httpx_mock.add_response(json={"data": {"node": {**operation, "url": "https://files.example/1.jsonl"}}})
    httpx_mock.add_response(url="https://files.example/1.jsonl", text='{"id": "1"}\n{"id": "2", "__parentId": "1"}\n')
    async with ShopifyClient("shop", "token") as client:
        assert await client.fetch_bulk("products", ["id"]) == [{"id": "1"}, {"id": "2", "__parentId": "1"}]
    assert "X-Shopify-Access-Token" not in httpx_mock.get_requests()[-1].headers


async def test_set_metafields_returns_every_metafield(httpx_mock: HTTPXMock) -> None:
    for size in (25, 5):
        written = [{"key": str(i)} for i in range(size)]
        httpx_mock.add_response(json={"data": {"metafieldsSet": {"metafields": written, "userErrors": []}}})
    inputs = [
        MetafieldInput(ownerId="gid://shopify/Product/1", namespace="a", key=str(i), value="v") for i in range(30)
    ]
    async with ShopifyClient("shop", "token") as client:
        assert len(await client.set_metafields(inputs)) == 30


def test_the_shop_can_be_a_name_or_a_domain_but_nothing_else() -> None:
    urls = {ShopifyClient(shop, "token").base_url for shop in ("my-shop", "my-shop.myshopify.com")}
    assert len(urls) == 1
    with pytest.raises(InvalidRequest):
        ShopifyClient("evil.example/my-shop", "token")


def test_user_errors_share_a_type() -> None:
    assert issubclass(MetafieldUserError, UserError)
    assert issubclass(UserError, QueryError)

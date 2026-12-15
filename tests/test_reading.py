from typing import Any

import pytest

from shopify_admin_client import Field, QueryError, ShopifyClient, ShopifyEntityCounts

from .conftest import FakeShopify


def page(*ids: int | None, after: str | None = None) -> dict[str, Any]:
    nodes = [None if id is None else {"id": id} for id in ids]
    return {"nodes": nodes, "pageInfo": {"hasNextPage": after is not None, "endCursor": after}}


async def test_fetch_reads_every_page(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(products=page(1, 2, after="a"))
    shopify.data(products=page(3))
    found = await client.fetch("products", ["id"], query="status:active", sort_key="UPDATED_AT")
    assert [node["id"] for node in found] == [1, 2, 3]
    search = {"query": "status:active"}
    assert shopify.sent == [("products", search), ("products", {**search, "cursor": "a"})]
    assert "sortKey: UPDATED_AT" in shopify.bodies[0]["query"]


async def test_fetch_without_a_search_declares_none(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(webhookSubscriptions=page())
    assert await client.fetch("webhookSubscriptions", ["id"]) == []
    assert "$query" not in shopify.bodies[0]["query"]


@pytest.mark.parametrize(("limit", "expected"), [(1, [1]), (2, [1, 2]), (3, [1, 2, 3])])
async def test_fetch_stops_at_the_limit(
    shopify: FakeShopify, client: ShopifyClient, limit: int, expected: list[int]
) -> None:
    shopify.data(products=page(1, 2, after="a"))
    if limit > 2:
        shopify.data(products=page(3, 4, after="b"))
    assert [node["id"] for node in await client.fetch("products", ["id"], limit=limit)] == expected
    assert f"first: {limit}" in shopify.bodies[0]["query"]


async def test_a_limit_of_nothing_asks_for_nothing(client: ShopifyClient) -> None:
    assert await client.fetch("products", ["id"], limit=0) == []


async def test_iterate_reads_a_page_only_when_it_is_needed(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(products=page(1, 2, after="a"))
    async for node in client.iterate("products", ["id"]):
        assert node == {"id": 1}
        break
    assert len(shopify.sent) == 1


async def test_deleted_nodes_are_left_out(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(products=page(1, None, 2))
    assert await client.fetch("products", ["id"]) == [{"id": 1}, {"id": 2}]


async def test_a_nested_connection_can_be_paged(shopify: FakeShopify, client: ShopifyClient) -> None:
    variants = [{"edges": [{"node": {"id": 1}}], "pageInfo": {"hasNextPage": True, "endCursor": "a"}}]
    variants.append({"edges": [{"node": {"id": 2}}], "pageInfo": {"hasNextPage": False}})
    for connection in variants:
        shopify.data(shop={"name": "x"}, product={"title": "y", "variants": connection})
    assert [node async for node in client.paginate("query q { x }")] == [{"id": 1}, {"id": 2}]


async def test_paging_something_that_is_not_there_finds_nothing(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(product=None)
    assert [node async for node in client.paginate("query q { x }")] == []


async def test_paging_that_does_not_advance_raises(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(products=page(1, after="a"))
    shopify.data(products=page(1, after="a"))
    with pytest.raises(ValueError, match="didn't advance"):
        await client.fetch("products", ["id"])


async def test_counts(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(productsCount={"count": 12000})
    shopify.data(eventsCount={"count": 3})
    assert await client.get_entity_count(ShopifyEntityCounts.productsCount, query="status:active") == 12000
    assert await client.get_entity_count(ShopifyEntityCounts.eventsCount) == 3
    # Without this Shopify stops at 10,000, but not every count takes it.
    assert "limit: null" in shopify.bodies[0]["query"]
    assert "limit" not in shopify.bodies[1]["query"]


async def test_the_shop_can_be_read_with_extra_fields(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(shop={"name": "Shop", "taxesIncluded": True})
    assert (await client.get_shop([Field(name="taxesIncluded")]))["taxesIncluded"]
    assert "taxesIncluded" in shopify.bodies[0]["query"]


async def test_access_scopes(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(appInstallation={"accessScopes": [{"handle": "read_products"}]})
    assert await client.list_access_scopes() == ["read_products"]


async def test_shopifyql(shopify: FakeShopify, client: ShopifyClient) -> None:
    table = {"columns": [{"name": "sales"}], "rows": [{"sales": "1.00"}]}
    shopify.data(shopifyqlQuery={"tableData": table, "parseErrors": []})
    shopify.data(shopifyqlQuery={"tableData": None, "parseErrors": ["bad word"]})
    shopify.data(shopifyqlQuery=None)
    assert await client.run_shopifyql("FROM sales SHOW total_sales") == table
    with pytest.raises(QueryError, match="bad word"):
        await client.run_shopifyql("FROM")
    assert await client.run_shopifyql("FROM sales") == {"columns": [], "rows": []}

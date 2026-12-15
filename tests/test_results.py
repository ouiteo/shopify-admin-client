"""What each method sends, and how it reads the answer."""

import asyncio
import json
from typing import Any

import httpx
import pytest
from pytest_httpx import HTTPXMock

from shopify_admin_client import Query, ShopifyClient
from shopify_admin_client.exceptions import (
    BulkOperationError,
    QueryError,
    TokenExpiredException,
    UserError,
)
from shopify_admin_client.types import BulkOperation, ShopifyEntityCounts, ShopifyWebhookTopic

REFUSED = {"userErrors": [{"field": ["id"], "message": "Refused"}]}


def answer(httpx_mock: HTTPXMock, *payloads: dict[str, Any]) -> None:
    for payload in payloads:
        httpx_mock.add_response(json={"data": payload})


def variables(httpx_mock: HTTPXMock, index: int = -1) -> dict[str, Any]:
    sent: dict[str, Any] = json.loads(httpx_mock.get_requests()[index].content)["variables"]
    return sent


@pytest.fixture
def client() -> ShopifyClient:
    return ShopifyClient("shop", "token")


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr("asyncio.sleep", sleep)
    return waited


@pytest.mark.parametrize(
    ("method", "args", "root"),
    [
        (
            "subscribe_to_topic",
            (ShopifyWebhookTopic.APP_UNINSTALLED, {"uri": "https://a.example"}),
            "webhookSubscriptionCreate",
        ),
        ("delete_webhook_subscription", ("1",), "webhookSubscriptionDelete"),
        ("create_metafield_definition", ({},), "metafieldDefinitionCreate"),
        ("delete_metafield_definition", ("1",), "metafieldDefinitionDelete"),
        ("upsert_metaobject", ("badge", []), "metaobjectCreate"),
        ("delete_metaobject", ("1",), "metaobjectDelete"),
        ("tags_remove", ("1", ["a"]), "tagsRemove"),
        ("cancel_subscription", ("1",), "appSubscriptionCancel"),
        ("upload_redirect_csv", ([],), "stagedUploadsCreate"),
        ("create_redirects_import", ("https://a.example",), "urlRedirectImportCreate"),
        ("submit_redirects_import", ("1",), "urlRedirectImportSubmit"),
        ("delete_collection", ("1",), "collectionDelete"),
        ("update_variant_prices", ("1", []), "productVariantsBulkUpdate"),
    ],
)
async def test_refused_mutations_raise(
    httpx_mock: HTTPXMock, client: ShopifyClient, method: str, args: tuple[Any, ...], root: str
) -> None:
    answer(httpx_mock, {root: REFUSED})
    with pytest.raises(UserError, match="Refused"):
        await getattr(client, method)(*args)


async def test_refused_subscription_charge_raises(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    from shopify_admin_client.types import ChargeData

    charge = ChargeData(
        plan_name="Pro", price=5, return_url="https://a.example", test=True, trial_days=0, charge_type="EVERY_30_DAYS"
    )
    answer(httpx_mock, {"appSubscriptionCreate": REFUSED})
    with pytest.raises(UserError, match="Refused"):
        await client.create_subscription(charge)


async def test_get_shop_info(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    shop = {
        "id": "gid://shopify/Shop/123",
        "name": "Test Store",
        "email": "owner@example.com",
        "shop_owner": "Test User",
        "currency": "GBP",
        "iana_timezone": "Europe/London",
        "shopAddress": {"phone": None},
        "plan": {"publicDisplayName": "Basic", "partnerDevelopment": False},
    }
    answer(httpx_mock, {"shop": shop})
    info = await client.get_shop_info()
    assert (info["id"], info["plan_name"], info["phone"], info["is_dev_store"]) == (123, "Basic", None, False)


async def test_get_shop_info_does_not_hide_failures(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    httpx_mock.add_response(status_code=418)
    with pytest.raises(httpx.HTTPStatusError):
        await client.get_shop_info()


async def test_get_entity_count(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    answer(httpx_mock, {"productsCount": {"count": 7}}, {"productsCount": {"count": 2}})
    assert await client.get_entity_count(ShopifyEntityCounts.productsCount) == 7
    assert variables(httpx_mock) == {}
    assert await client.get_entity_count(ShopifyEntityCounts.productsCount, "status:draft") == 2
    assert variables(httpx_mock) == {"query": "status:draft"}


async def test_webhook_subscriptions(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    subscription = {"id": "gid://shopify/WebhookSubscription/1", "topic": "APP_UNINSTALLED", "uri": "https://a.example"}
    info = {"hasNextPage": False, "endCursor": None}
    answer(
        httpx_mock,
        {"webhookSubscriptionCreate": {"webhookSubscription": subscription, "userErrors": []}},
        {"webhookSubscriptions": {"nodes": [subscription], "pageInfo": info}},
        {"webhookSubscriptionDelete": {"userErrors": []}},
    )
    created = await client.subscribe_to_topic(ShopifyWebhookTopic.APP_UNINSTALLED, {"uri": "https://a.example"})
    assert variables(httpx_mock) == {"topic": "APP_UNINSTALLED", "webhookSubscription": {"uri": "https://a.example"}}
    assert await client.get_webhook_subscriptions() == [created]
    await client.delete_webhook_subscription(created["id"])


async def test_metafield_definitions(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    definition = {"id": "gid://shopify/MetafieldDefinition/1", "name": "Care", "namespace": "a", "key": "care"}
    info = {"hasNextPage": False, "endCursor": None}
    answer(
        httpx_mock,
        {"metafieldDefinitionCreate": {"createdDefinition": definition, "userErrors": []}},
        {"metafieldDefinitions": {"nodes": [definition], "pageInfo": info}},
        {"metafieldDefinitionDelete": {"deletedDefinitionId": definition["id"], "userErrors": []}},
    )
    created = await client.create_metafield_definition({"name": "Care", "namespace": "a", "key": "care"})
    assert await client.get_metafield_definitions("PRODUCT", namespace="a", key="care") == [created]
    assert variables(httpx_mock) == {"ownerType": "PRODUCT", "namespace": "a", "key": "care"}
    await client.delete_metafield_definition(created["id"])
    assert variables(httpx_mock)["deleteAllAssociatedMetafields"] is False


async def test_metaobjects(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    def page(value: str, cursor: str | None) -> dict[str, Any]:
        node = {"id": value, "handle": value, "fields": [{"key": "name", "value": value}]}
        return {"metaobjects": {"nodes": [node], "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}}}

    saved = {"metaobject": {"id": "1"}, "userErrors": []}
    answer(
        httpx_mock,
        {"metaobjectCreate": saved},
        {"metaobjectUpdate": saved},
        {"metaobjectDelete": {"userErrors": []}},
        *[page("a", "next"), page("b", None)] * 2,
    )
    assert await client.upsert_metaobject("badge", [{"key": "name", "value": "a"}]) == "1"
    assert await client.upsert_metaobject("badge", [{"key": "name", "value": "b"}], existing_gid="1") == "1"
    await client.delete_metaobject("1")
    found = await client.find_metaobject_by_field("badge", "name", "b")
    assert found and found["handle"] == "b"
    assert await client.find_metaobject_by_field("badge", "name", "missing") is None


@pytest.mark.parametrize(
    ("node", "active"), [({"status": "ACTIVE"}, True), ({"status": "CANCELLED"}, False), (None, False)]
)
async def test_check_subscription(
    httpx_mock: HTTPXMock, client: ShopifyClient, node: dict[str, str] | None, active: bool
) -> None:
    answer(httpx_mock, {"node": node}, {"node": node})
    assert await client.check_subscription("1") is active
    assert await client.check_subscription("gid://shopify/AppSubscription/1") is active
    assert variables(httpx_mock, 0) == variables(httpx_mock, 1)


async def test_update_variant_prices(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    variants = [{"id": "1", "price": "9.99"}]
    answer(httpx_mock, {"productVariantsBulkUpdate": {"productVariants": variants, "userErrors": []}})
    assert await client.update_variant_prices("gid://shopify/Product/1", variants) == variants


async def test_reorder_product_variants(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    answer(httpx_mock, {"productVariantsBulkReorder": {"userErrors": []}})
    await client.reorder_product_variants("1", [{"id": "2", "position": 1}])
    assert variables(httpx_mock) == {"productId": "1", "positions": [{"id": "2", "position": 1}]}


async def test_find_products_by_metafield_in_bulk(client: ShopifyClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fetch_bulk(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [{"id": "1", "metafield": {"value": "x"}}, {"id": "2", "metafield": None}]

    monkeypatch.setattr(client, "fetch_bulk", fetch_bulk)
    found = await client.find_products_by_metafield(query="", namespace="a", key="b", bulk=True)
    assert found == [{"id": "1", "value": "x"}, {"id": "2", "value": None}]


async def test_paginating_a_missing_object_returns_nothing(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    from shopify_admin_client import Operation

    answer(httpx_mock, {"collection": None})
    operation = Operation(type="query", queries=[Query(name="collection", fields=["id"])])
    assert await client.graphql_call_with_pagination(operation) == []


async def test_bulk_mutation_uploads_its_rows_and_waits(
    httpx_mock: HTTPXMock, client: ShopifyClient, waits: list[float]
) -> None:
    target = {"url": "https://storage.example/", "parameters": [{"name": "key", "value": "tmp/rows.jsonl"}]}
    job = {"id": "gid://shopify/BulkOperation/1", "objectCount": "1"}
    answer(
        httpx_mock,
        {"bulkOperations": {"nodes": []}},
        {"stagedUploadsCreate": {"userErrors": [], "stagedTargets": [target]}},
    )
    httpx_mock.add_response(url="https://storage.example/", status_code=201)
    answer(
        httpx_mock,
        {"bulkOperationRunMutation": {"bulkOperation": job, "userErrors": []}},
        {"node": {**job, "status": "CREATED"}},
        {"node": {**job, "status": "RUNNING"}},
        {"node": {**job, "status": "COMPLETED", "url": "https://storage.example/results"}},
    )
    operation = await client.products_bulk_update([{"id": "1", "title": "Café"}])

    assert operation == BulkOperation(job["id"], httpx.URL("https://storage.example/results"))
    assert waits == [1.0, 1.5]
    upload = httpx_mock.get_requests(url="https://storage.example/")[0]
    assert json.dumps({"product": {"id": "1", "title": "Café"}}).encode() in upload.content
    assert "X-Shopify-Access-Token" not in upload.headers


async def test_fetch_bulk_with_no_results(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    job = {"id": "1", "status": "COMPLETED", "objectCount": "0", "url": None}
    answer(
        httpx_mock,
        {"bulkOperations": {"nodes": []}},
        {"bulkOperationRunQuery": {"bulkOperation": job, "userErrors": []}},
        {"node": job},
    )
    assert await client.fetch_bulk("products", ["id"]) == []


async def test_bulk_query_can_be_left_running(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    answer(
        httpx_mock,
        {"bulkOperations": {"nodes": []}},
        {"bulkOperationRunQuery": {"bulkOperation": {"id": "1"}, "userErrors": []}},
    )
    operation = await client.run_bulk_operation_query(Query(name="products", fields=["id"]), wait=False)
    assert operation == BulkOperation("1")


async def test_bulk_query_waits_for_a_free_slot(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    from shopify_admin_client.exceptions import BulkQueryInProgress

    answer(httpx_mock, {"bulkOperations": {"nodes": [{"id": str(i), "status": "RUNNING"} for i in range(5)]}})
    with pytest.raises(BulkQueryInProgress):
        await client.run_bulk_operation_query(Query(name="products", fields=["id"]))


@pytest.mark.parametrize("node", [None, {"id": "1", "status": "FAILED", "objectCount": "0"}])
async def test_bulk_operation_that_fails(
    httpx_mock: HTTPXMock, client: ShopifyClient, node: dict[str, str] | None
) -> None:
    answer(httpx_mock, {"node": node})
    with pytest.raises(BulkOperationError):
        await client.poll_until_complete("1", "QUERY")


async def test_bulk_operation_that_never_finishes(
    client: ShopifyClient, waits: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def running(_id: str) -> dict[str, str]:
        return {"status": "RUNNING", "objectCount": "0"}

    monkeypatch.setattr(client, "get_bulk_operation_by_id", running)
    with pytest.raises(BulkOperationError, match="timed out"):
        await client.poll_until_complete("1", "QUERY")
    assert max(waits) == 30


async def test_expired_token_is_refreshed_once_for_many_requests(httpx_mock: HTTPXMock) -> None:
    refreshes = 0

    async def refresh() -> str:
        nonlocal refreshes
        refreshes += 1
        await asyncio.sleep(0)
        return "new"

    def respond(request: httpx.Request) -> httpx.Response:
        if request.headers["X-Shopify-Access-Token"] != "new":
            return httpx.Response(401)
        return httpx.Response(200, json={"data": {"productsCount": {"count": 1}}})

    httpx_mock.add_callback(respond, is_reusable=True)
    async with ShopifyClient("shop", "old", token_refresh_callback=refresh) as client:
        counts = await asyncio.gather(*[client.get_entity_count(ShopifyEntityCounts.productsCount) for _ in range(5)])
    assert counts == [1] * 5
    assert refreshes == 1
    assert client.access_token == "new"


async def test_refreshed_token_that_is_rejected_raises(httpx_mock: HTTPXMock) -> None:
    async def refresh() -> str:
        return "new"

    httpx_mock.add_response(status_code=401, is_reusable=True)
    async with ShopifyClient("shop", "old", token_refresh_callback=refresh) as client:
        with pytest.raises(TokenExpiredException):
            await client.get_shop_info()


async def test_shopifyql_parse_errors_raise(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    answer(httpx_mock, {"shopifyqlQuery": {"parseErrors": ["Unknown column"], "tableData": None}})
    with pytest.raises(QueryError, match="Unknown column"):
        await client.run_shopifyql("FROM sales SHOW nonsense")


async def test_run_shopifyql(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    table = {
        "columns": [{"name": "total_sales", "dataType": "MONEY", "displayName": "Total"}],
        "rows": [{"total_sales": "5"}],
    }
    answer(httpx_mock, {"shopifyqlQuery": {"parseErrors": [], "tableData": table}})
    assert await client.run_shopifyql("FROM sales SHOW total_sales") == table


async def test_bulk_tag_removal_and_blank_result_lines(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    target = {"url": "https://storage.example/", "parameters": [{"name": "key", "value": "rows"}]}
    answer(
        httpx_mock,
        {"bulkOperations": {"nodes": []}},
        {"stagedUploadsCreate": {"userErrors": [], "stagedTargets": [target]}},
    )
    httpx_mock.add_response(url="https://storage.example/")
    answer(httpx_mock, {"bulkOperationRunMutation": {"bulkOperation": {"id": "1"}, "userErrors": []}})
    assert await client.tags_bulk_remove([{"id": "1", "tags": ["a"]}], wait=False) == BulkOperation("1")

    httpx_mock.add_response(url="https://storage.example/results", text='{"id": "1"}\n\n')
    assert await client.download_bulk_jsonl(httpx.URL("https://storage.example/results")) == [{"id": "1"}]


async def test_active_subscription_without_a_currency_or_discount(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    pricing = {"price": {"amount": "10.0"}, "interval": "ANNUAL"}
    subscription = {
        "id": "1",
        "name": "Pro",
        "status": "ACTIVE",
        "test": True,
        "lineItems": [{"plan": {"pricingDetails": pricing}}],
    }
    answer(httpx_mock, {"appInstallation": {"activeSubscriptions": [subscription]}})
    [result] = await client.list_active_subscriptions()
    assert result["price"] == 10.0
    assert "recurring_price" not in result and "discount" not in result

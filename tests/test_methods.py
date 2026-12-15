"""What each of the client's methods sends and returns."""

from typing import Any

import httpx
import pytest

from shopify_admin_client import OutcomeUnknownError, ShopifyClient, ShopifyWebhookTopic
from shopify_admin_client.types import MetafieldsSetInput

from .conftest import FakeShopify

JOB = {"id": "job", "done": False}


@pytest.mark.parametrize(
    ("method", "args", "mutation", "payload", "variables", "expected"),
    [
        ("tags_add", ["1", ["a"]], "tagsAdd", {}, {"id": "1", "tags": ["a"]}, None),
        ("tags_remove", ["1", ["a"]], "tagsRemove", {}, {"id": "1", "tags": ["a"]}, None),
        (
            "update_variant_prices",
            ["1", [{"id": "2"}]],
            "productVariantsBulkUpdate",
            {"productVariants": [{"id": "2"}]},
            {"productId": "1", "variants": [{"id": "2"}]},
            [{"id": "2"}],
        ),
        (
            "reorder_product_variants",
            ["1", [{"id": "2", "position": 1}]],
            "productVariantsBulkReorder",
            {},
            {"productId": "1", "positions": [{"id": "2", "position": 1}]},
            None,
        ),
        (
            "subscribe_to_topic",
            [ShopifyWebhookTopic.PRODUCTS_UPDATE, {"uri": "https://x"}],
            "webhookSubscriptionCreate",
            {"webhookSubscription": {"id": "1"}},
            {"topic": "PRODUCTS_UPDATE", "webhookSubscription": {"uri": "https://x"}},
            {"id": "1"},
        ),
        ("delete_webhook_subscription", ["1"], "webhookSubscriptionDelete", {}, {"id": "1"}, None),
        (
            "create_metafield_definition",
            [{"key": "a"}],
            "metafieldDefinitionCreate",
            {"createdDefinition": {"id": "1"}},
            {"definition": {"key": "a"}},
            {"id": "1"},
        ),
        (
            "delete_metafield_definition",
            ["1"],
            "metafieldDefinitionDelete",
            {},
            {"id": "1", "deleteAllAssociatedMetafields": False},
            None,
        ),
        (
            "delete_metafields",
            [[{"key": "a"}, {"key": "b"}]],
            "metafieldsDelete",
            {"deletedMetafields": [{"key": "a"}, None]},
            {"metafields": [{"key": "a"}, {"key": "b"}]},
            [{"key": "a"}],
        ),
        (
            "upsert_metaobject",
            ["type", []],
            "metaobjectCreate",
            {"metaobject": {"id": "1"}},
            {"metaobject": {"type": "type", "fields": []}},
            "1",
        ),
        ("delete_metaobject", ["1"], "metaobjectDelete", {}, {"id": "1"}, None),
        ("cancel_subscription", ["1"], "appSubscriptionCancel", {}, {"id": "1"}, None),
        (
            "create_redirects_import",
            ["https://x"],
            "urlRedirectImportCreate",
            {"urlRedirectImport": {"id": "1"}},
            {"url": "https://x"},
            "1",
        ),
        ("submit_redirects_import", ["1"], "urlRedirectImportSubmit", {"job": JOB}, {"id": "1"}, JOB),
        (
            "create_manual_collection",
            [{"title": "a"}],
            "collectionCreate",
            {"collection": {"id": "1"}},
            {"collection": {"title": "a"}},
            {"id": "1"},
        ),
        (
            "update_collection",
            [{"id": "1"}],
            "collectionUpdate",
            {"collection": {"id": "1"}},
            {"collection": {"id": "1"}},
            {"id": "1"},
        ),
        ("delete_collection", ["1"], "collectionDelete", {}, {"input": {"id": "1"}}, None),
        (
            "reorder_products_in_collection",
            ["1", [{"id": "2", "newPosition": "0"}]],
            "collectionReorderProducts",
            {"job": JOB},
            {"id": "1", "moves": [{"id": "2", "newPosition": "0"}]},
            JOB,
        ),
    ],
)
async def test_mutations(
    shopify: FakeShopify,
    client: ShopifyClient,
    method: str,
    args: list[Any],
    mutation: str,
    payload: dict[str, Any],
    variables: dict[str, Any],
    expected: Any,
) -> None:
    shopify.mutation(mutation, **payload)
    assert await getattr(client, method)(*args) == expected
    assert shopify.sent == [(mutation, variables)]


async def test_a_metaobject_can_be_updated(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.mutation("metaobjectUpdate", metaobject={"id": "1"})
    assert await client.upsert_metaobject("type", [], existing_gid="1") == "1"


async def test_a_metaobject_can_be_found_by_a_field(shopify: FakeShopify, client: ShopifyClient) -> None:
    nodes = [{"id": number, "fields": [{"key": "name", "value": number}]} for number in ("1", "2")]
    for _ in range(2):
        shopify.data(metaobjects={"nodes": nodes, "pageInfo": {"hasNextPage": False}})
    found = await client.find_metaobject_by_field("type", "name", "2")
    assert found and found["id"] == "2"
    assert await client.find_metaobject_by_field("type", "name", "3") is None


async def test_metafield_definitions(shopify: FakeShopify, client: ShopifyClient) -> None:
    for _ in range(2):
        shopify.data(metafieldDefinitions={"nodes": [{"id": "1"}], "pageInfo": {"hasNextPage": False}})
    assert await client.get_metafield_definitions("PRODUCT", namespace="a", key="b")
    await client.get_metafield_definitions("ORDER")
    assert [variables for _, variables in shopify.sent] == [
        {"ownerType": "PRODUCT", "namespace": "a", "key": "b"},
        {"ownerType": "ORDER"},
    ]


def metafields(count: int) -> list[MetafieldsSetInput]:
    return [MetafieldsSetInput(ownerId="1", namespace="a", key=str(number), value="x") for number in range(count)]


async def test_metafields_are_written_in_batches_and_all_returned(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.mutation("metafieldsSet", metafields=[{"key": "first"}])
    shopify.mutation("metafieldsSet", metafields=[{"key": "second"}])
    assert await client.set_metafields(metafields(26)) == [{"key": "first"}, {"key": "second"}]
    assert [len(variables["metafields"]) for _, variables in shopify.sent] == [25, 1]


async def test_metafields_are_only_written_again_when_that_is_safe(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.fails(httpx.ReadTimeout)
    shopify.mutation("metafieldsSet", metafields=[])
    await client.set_metafields(metafields(1))
    shopify.fails(httpx.ReadTimeout)
    with pytest.raises(OutcomeUnknownError):
        await client.set_metafields([{**metafields(1)[0], "compareDigest": "digest"}])


async def test_a_lost_compare_and_set_is_returned(shopify: FakeShopify, client: ShopifyClient) -> None:
    stale = {"message": "changed", "code": "STALE_OBJECT"}
    shopify.mutation("metafieldsSet", stale, metafields=None)
    claim: MetafieldsSetInput = {**metafields(1)[0], "compareDigest": None}
    assert await client.compare_and_set_metafields([claim]) == {"metafields": None, "userErrors": [stale]}
    # Sending null means "only if there's no value yet", so it must arrive.
    assert shopify.sent[0][1]["metafields"][0]["compareDigest"] is None


async def test_webhook_subscriptions(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(webhookSubscriptions={"nodes": [{"id": "1"}], "pageInfo": {"hasNextPage": False}})
    assert await client.get_webhook_subscriptions() == [{"id": "1"}]


async def test_subscriptions(shopify: FakeShopify, client: ShopifyClient) -> None:
    created = {"appSubscription": {"id": "1"}, "confirmationUrl": "https://x"}
    shopify.mutation("appSubscriptionCreate", **created)
    shopify.mutation("appSubscriptionCreate", **created)
    assert await client.create_subscription("Pro", "9.99", "https://back") == {
        "id": "1",
        "confirmationUrl": "https://x",
    }
    await client.create_subscription("Pro", 99, "https://back", interval="ANNUAL", discount=10, trial_days=7)
    [plain, discounted] = [v["lineItems"][0]["plan"]["appRecurringPricingDetails"] for _, v in shopify.sent]
    assert plain == {"price": {"amount": "9.99", "currencyCode": "USD"}, "interval": "EVERY_30_DAYS"}
    assert discounted["discount"] == {"value": {"amount": 10}}

    shopify.data(appInstallation={"activeSubscriptions": [{"id": "1"}]})
    assert await client.list_active_subscriptions() == [{"id": "1"}]
    for node in ({"status": "ACTIVE"}, {"status": "CANCELLED"}, None):
        shopify.data(node=node)
    assert [await client.check_subscription("1") for _ in range(3)] == [True, False, False]


async def test_redirects_are_uploaded_as_csv(shopify: FakeShopify, client: ShopifyClient) -> None:
    storage = "https://storage.example.com/"
    target = {"url": storage, "resourceUrl": storage, "parameters": [{"name": "key", "value": "a.csv"}]}
    shopify.mutation("stagedUploadsCreate", stagedTargets=[target])
    shopify.http.add_response(url=storage)
    rows = [{"source_url": "/a", "target_url": "/b,c"}]
    assert await client.upload_redirect_csv(rows) == f"{storage}a.csv"  # type: ignore[arg-type]
    assert b'Redirect from,Redirect to\r\n/a,"/b,c"' in shopify.http.get_requests(url=storage)[0].content


@pytest.mark.parametrize("job", [JOB, None])
async def test_duplicating_a_collection(
    shopify: FakeShopify, client: ShopifyClient, job: dict[str, Any] | None
) -> None:
    shopify.mutation("collectionDuplicate", collection={"id": "2"}, job=job)
    assert await client.duplicate_collection("1", "Copy") == {"id": "2", **({"job": job} if job else {})}
    assert shopify.sent[0][1]["input"]["copyPublications"] is False

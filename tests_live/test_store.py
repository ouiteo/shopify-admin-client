"""Runs the client against a real development store. See CONTRIBUTING.md.

Each test makes what it needs, named after this run, and deletes it afterwards.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import pytest

from shopify_admin_client import Argument, Field, Operation, Query, ShopifyClient, Variable, shopifyql
from shopify_admin_client.exceptions import MissingScopeError, QueryError, ShopifyQLUnavailableError
from shopify_admin_client.types import (
    BulkOperation,
    MetafieldIdentifierInput,
    MetafieldInput,
    ShopifyEntityCounts,
    ShopifyWebhookTopic,
)
from shopify_admin_client.utils import parse_bulk_mutation_results, wrap_edges

RUN = f"client-test-{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def client() -> AsyncIterator[ShopifyClient]:
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        # These tests write, so they never run on a store that sells anything.
        if not (await client.get_shop_info())["is_dev_store"]:
            pytest.exit("SHOP isn't a development store", returncode=1)
        yield client


async def mutate(client: ShopifyClient, name: str, argument: str, type_: str, value: Any, fields: list[Any]) -> Any:
    """Run a mutation the client has no method for."""
    operation = Operation(
        type="mutation",
        name=name,
        variables=[Variable(name="value", type=type_)],
        queries=[
            Query(
                name=name,
                arguments=[Argument(name=argument, value="$value")],
                fields=[*fields, Field(name="userErrors", fields=["field", "message"])],
            )
        ],
    )
    payload = (await client.graphql(operation, {"value": value}))["data"][name]
    assert not payload["userErrors"], payload["userErrors"]
    return payload


@pytest.fixture
async def products(client: ShopifyClient) -> AsyncIterator[list[dict[str, Any]]]:
    """Three draft products, the first with two variants."""
    made: list[dict[str, Any]] = []
    nodes = Field(name="nodes", fields=["id", Field(name="inventoryItem", fields=["id"])])
    variants = Field(name="variants", arguments=[Argument(name="first", value=5)], fields=[nodes])
    try:
        for number, sizes in enumerate((["S", "M"], ["S"], ["S"])):
            product = {
                "title": f"{RUN} {number}",
                "status": "DRAFT",
                "productOptions": [{"name": "Size", "values": [{"name": size} for size in sizes]}],
                "variants": [
                    {"optionValues": [{"optionName": "Size", "name": size}], "price": "10.00"} for size in sizes
                ],
            }
            fields = [Field(name="product", fields=["id", variants])]
            made.append((await mutate(client, "productSet", "input", "ProductSetInput!", product, fields))["product"])
        yield made
    finally:
        for product in made:
            value = {"id": product["id"]}
            await mutate(client, "productDelete", "input", "ProductDeleteInput!", value, ["deletedProductId"])


async def read(client: ShopifyClient, id: str, root: str, fields: list[Any]) -> dict[str, Any]:
    operation = Operation(
        type="query",
        name="read",
        variables=[Variable(name="id", type="ID!")],
        queries=[Query(name=root, arguments=[Argument(name="id", value="$id")], fields=fields)],
    )
    node: dict[str, Any] = (await client.graphql(operation, {"id": id}))["data"][root]
    return node


async def members(client: ShopifyClient, collection_id: str) -> list[str]:
    nodes = Field(name="nodes", fields=["id"])
    field = Field(name="products", arguments=[Argument(name="first", value=50)], fields=[nodes])
    return [node["id"] for node in (await read(client, collection_id, "collection", [field]))["products"]["nodes"]]


async def eventually(check: Callable[[], Awaitable[Any]], expected: Any) -> None:
    """Shopify applies many changes in the background."""
    for _ in range(30):
        if await check() == expected:
            return
        await asyncio.sleep(1)
    assert await check() == expected


async def succeeded(client: ShopifyClient, operation: BulkOperation) -> None:
    assert operation.url
    results = parse_bulk_mutation_results(await client.download_bulk_jsonl(operation.url))
    assert results and all(result["success"] for result in results), results


async def test_shop(client: ShopifyClient) -> None:
    assert (await client.get_shop_info())["id"]
    assert await client.list_access_scopes()
    await client.list_active_subscriptions()


@pytest.mark.parametrize("entity", list(ShopifyEntityCounts))
async def test_counts(client: ShopifyClient, entity: ShopifyEntityCounts) -> None:
    try:
        assert await client.get_entity_count(entity) >= 0
    except QueryError as error:
        if "ACCESS_DENIED" not in str(error):
            raise
        pytest.skip(str(error))


async def test_shopifyql(client: ShopifyClient) -> None:
    try:
        result = await client.run_shopifyql(shopifyql.top_products_query(days=30, limit=5))
    except (MissingScopeError, ShopifyQLUnavailableError) as error:
        pytest.skip(str(error))
    assert result["columns"]


async def test_fetch(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    ids = {product["id"] for product in products}

    async def found() -> set[str]:
        return {product["id"] for product in await client.fetch("products", ["id"], query=RUN, page_size=2)}

    await eventually(found, ids)
    rows = await client.fetch_bulk("products", ["id", Field(name="variants", fields=wrap_edges(["id"]))], query=RUN)
    assert {row["id"] for row in rows if "__parentId" not in row} == ids
    assert sum("__parentId" in row for row in rows) == 4


async def test_tags(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    product_id = products[0]["id"]

    async def tags() -> list[str]:
        return sorted((await read(client, product_id, "product", ["tags"]))["tags"])

    await client.tags_add(product_id, ["one", "two"])
    assert await tags() == ["one", "two"]
    await client.tags_remove(product_id, ["one"])
    assert await tags() == ["two"]
    await succeeded(client, await client.tags_bulk_add([{"id": product_id, "tags": ["three"]}]))
    assert await tags() == ["three", "two"]
    await succeeded(client, await client.tags_bulk_remove([{"id": product_id, "tags": ["three"]}]))
    assert await tags() == ["two"]


async def test_products_and_variants(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    product_id = products[0]["id"]
    first, second = products[0]["variants"]["nodes"]

    await succeeded(client, await client.products_bulk_update([{"id": product_id, "vendor": RUN}]))
    assert (await read(client, product_id, "product", ["vendor"]))["vendor"] == RUN

    await client.update_variant_prices(product_id, [{"id": first["id"], "price": "11.00"}])
    rows = [{"productId": product_id, "variants": [{"id": second["id"], "price": "12.00"}]}]
    await succeeded(client, await client.product_variants_bulk_update(rows))
    await client.reorder_product_variants(product_id, [{"id": second["id"], "position": 1}])
    nodes = Field(name="nodes", fields=["price"])
    variants = Field(name="variants", arguments=[Argument(name="first", value=5)], fields=[nodes])
    found = (await read(client, product_id, "product", [variants]))["variants"]["nodes"]
    assert found == [{"price": "12.00"}, {"price": "11.00"}]

    item = first["inventoryItem"]["id"]
    await succeeded(client, await client.inventory_items_bulk_update([{"id": item, "input": {"cost": "4.50"}}]))
    cost = Field(name="unitCost", fields=["amount"])
    assert float((await read(client, item, "inventoryItem", [cost]))["unitCost"]["amount"]) == 4.5


async def test_publishing(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    """The products are drafts, so publishing them doesn't show them to anyone."""
    publications = await client.fetch("publications", ["id"], limit=1)
    if not publications:
        pytest.skip("The store has no publications")
    rows = [{"id": products[0]["id"], "input": [{"publicationId": publications[0]["id"]}]}]
    await succeeded(client, await client.publishables_bulk_publish(rows))
    await succeeded(client, await client.publishables_bulk_unpublish(rows))


async def test_metafields(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    namespace = RUN.replace("-", "_")
    owner = products[0]["id"]
    definition = await client.create_metafield_definition(
        {"name": RUN, "namespace": namespace, "key": "note", "type": "single_line_text_field", "ownerType": "PRODUCT"}
    )
    try:
        assert await client.get_metafield_definitions("PRODUCT", namespace) == [definition]

        note = MetafieldInput(ownerId=owner, namespace=namespace, key="note", value="a")
        [written] = await client.set_metafields([note])
        stale = MetafieldInput(ownerId=owner, namespace=namespace, key="note", value="b", compareDigest="stale")
        assert (await client.compare_and_set_metafields([stale]))["userErrors"]
        fresh = MetafieldInput(
            ownerId=owner, namespace=namespace, key="note", value="b", compareDigest=written["compareDigest"]
        )
        assert not (await client.compare_and_set_metafields([fresh]))["userErrors"]

        many = [
            MetafieldInput(ownerId=product["id"], namespace=namespace, key=f"key_{number}", value=str(number))
            for product in products
            for number in range(10)
        ]
        assert len(await client.set_metafields(many)) == 30
        await succeeded(client, await client.metafields_bulk_set(many))

        async def found() -> bool:
            nodes = await client.find_products_by_metafield(query=RUN, namespace=namespace, key="note")
            return {"id": owner, "value": "b"} in nodes

        await eventually(found, True)
        rows = await client.find_products_by_metafield(query=RUN, namespace=namespace, key="note", bulk=True)
        assert {"id": owner, "value": "b"} in rows

        gone = [MetafieldIdentifierInput(ownerId=owner, namespace=namespace, key=key) for key in ("note", "missing")]
        assert len(await client.delete_metafields(gone)) == 1
    finally:
        await client.delete_metafield_definition(definition["id"], delete_associated_metafields=True)


async def test_metaobjects(client: ShopifyClient) -> None:
    type_ = f"$app:{RUN.replace('-', '_')}"  # an app needs no scopes for its own types
    definition = {"type": type_, "fieldDefinitions": [{"key": "name", "type": "single_line_text_field"}]}
    made = await mutate(
        client,
        "metaobjectDefinitionCreate",
        "definition",
        "MetaobjectDefinitionCreateInput!",
        definition,
        [Field(name="metaobjectDefinition", fields=["id"])],
    )
    try:
        gid = await client.upsert_metaobject(type_, [{"key": "name", "value": "a"}])
        assert await client.upsert_metaobject(type_, [{"key": "name", "value": "b"}], existing_gid=gid) == gid

        async def found() -> str | None:
            node = await client.find_metaobject_by_field(type_, "name", "b")
            return node["id"] if node else None

        await eventually(found, gid)
        await client.delete_metaobject(gid)
    finally:
        # This deletes its metaobjects too.
        definition_id = made["metaobjectDefinition"]["id"]
        await mutate(client, "metaobjectDefinitionDelete", "id", "ID!", definition_id, ["deletedId"])


async def test_webhooks(client: ShopifyClient) -> None:
    made = await client.subscribe_to_topic(
        ShopifyWebhookTopic.PRODUCTS_UPDATE, {"uri": f"https://example.com/{RUN}", "includeFields": ["id"]}
    )
    try:
        assert made in await client.get_webhook_subscriptions()
    finally:
        await client.delete_webhook_subscription(made["id"])


async def test_redirect_import(client: ShopifyClient) -> None:
    """Stops before submitting, which would create the redirect and email the store's owner."""
    url = await client.upload_redirect_csv([{"source_url": f"/{RUN}", "target_url": "/"}])
    assert await client.create_redirects_import(url)


async def test_cancel_bulk_operation(client: ShopifyClient) -> None:
    operation = await client.run_bulk_operation_query(Query(name="products", fields=wrap_edges(["id"])), wait=False)
    await client.cancel_bulk_operation(operation.id)
    node = await client.get_bulk_operation_by_id(operation.id)
    assert node and node["id"] == operation.id


async def test_collections(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    first, second, third = (product["id"] for product in products)
    collection = (await client.create_manual_collection({"title": RUN, "sortOrder": "MANUAL"}))["id"]
    made = [collection]
    try:
        assert (await client.update_collection({"id": collection, "title": f"{RUN} new"}))["title"] == f"{RUN} new"

        await client.add_products_to_collection(collection, [first, second])
        await client.add_products_to_collection(collection, [third])
        await eventually(lambda: members(client, collection), [first, second, third])

        await client.reorder_products_in_collection(collection, [{"id": third, "newPosition": "0"}])
        await eventually(lambda: members(client, collection), [third, first, second])

        # By the second call, the first product is no longer in the collection.
        await client.remove_products_from_collection(collection, [first])
        await client.remove_products_from_collection(collection, [first, second])
        await eventually(lambda: members(client, collection), [third])

        copy = (await client.duplicate_collection(collection, f"{RUN} copy"))["id"]
        made.append(copy)
        await eventually(lambda: members(client, copy), [third])

        await client.remove_products_from_collection(collection, [third])
        await eventually(lambda: members(client, collection), [])
        await client.add_products_to_collection(collection, [second])
        await eventually(lambda: members(client, collection), [second])
    finally:
        for collection_id in made:
            await client.delete_collection(collection_id)


async def test_adding_to_a_collection_with_conditions(client: ShopifyClient, products: list[dict[str, Any]]) -> None:
    first, second, _ = (product["id"] for product in products)
    await client.tags_add(first, [RUN])
    tagged = {"productTag": {"relation": "TAGGED_WITH", "values": [RUN], "matchType": "ANY"}}
    source = {"title": RUN, "inclusion": {"matchType": "ALL", "conditions": [tagged]}}
    value = {"title": f"{RUN} tagged", "sources": [{"source": source}]}
    fields = [Field(name="collection", fields=["id"])]
    made = await mutate(client, "collectionCreate", "collection", "CollectionCreateInput!", value, fields)
    collection = made["collection"]["id"]

    async def found() -> set[str]:
        return set(await members(client, collection))

    try:
        await client.add_products_to_collection(collection, [second])
        await eventually(found, {first, second})
        await client.remove_products_from_collection(collection, [first, second])
        await eventually(found, {first})  # its tag still matches
    finally:
        await client.delete_collection(collection)

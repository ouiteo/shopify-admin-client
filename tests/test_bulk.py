"""Bulk operations from start to finish, and what becomes of their rows."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from shopify_admin_client import (
    BulkLimitError,
    BulkOperation,
    BulkOperationError,
    OutcomeUnknownError,
    ResponseError,
    ServerError,
    ShopifyClient,
    UserError,
    edges,
    iterate_nested,
    nest_rows,
    parse_bulk_mutation_results,
    queries,
)

from .conftest import FakeShopify

RESULTS = "https://storage.example.com/results.jsonl"
UPLOADS = "https://storage.example.com/uploads/"
ID = "gid://shopify/BulkOperation/1"
PRODUCT, VARIANT = "gid://shopify/Product/", "gid://shopify/ProductVariant/"
FILE = b'{"id":"gid://shopify/Product/1"}\n\n{"id":"gid://shopify/ProductVariant/1","__parentId":"gid://shopify/Product/1"}\n'


def done(url: str | None = RESULTS, **state: Any) -> BulkOperation:
    return BulkOperation(ID, "QUERY", "COMPLETED", url=url, **state)


async def rows_of(client: ShopifyClient, operation: BulkOperation) -> list[dict[str, Any]]:
    return [row async for row in client.bulk_results(operation)]


def upload(shopify: FakeShopify, resource_url: str | None = None) -> None:
    parameters = [{"name": "key", "value": "tmp/1.jsonl"}]
    target = {"url": UPLOADS, "resourceUrl": resource_url, "parameters": parameters}
    shopify.mutation("stagedUploadsCreate", stagedTargets=[target])


async def test_fetch_bulk_waits_then_puts_the_rows_together(
    shopify: FakeShopify, client: ShopifyClient, waits: list[float]
) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    shopify.bulk(status="RUNNING")
    shopify.bulk(url=RESULTS)
    shopify.http.add_response(url=RESULTS, content=FILE)
    found = await client.fetch_bulk(
        "products", ["id", edges("variants", ["id"])], query='tag:"new"', children={"ProductVariant": "variants"}
    )
    assert found == [{"id": f"{PRODUCT}1", "variants": [{"id": f"{VARIANT}1"}]}]
    assert waits == [1]
    name, variables = shopify.sent[0]
    assert (name, variables["groupObjects"]) == ("bulkOperationRunQuery", False)
    assert r'query: "tag:\"new\""' in variables["query"]
    assert "X-Shopify-Access-Token" not in shopify.http.get_requests(url=RESULTS)[0].headers


async def test_fetch_bulk_returns_flat_rows_unless_asked(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    shopify.bulk(url=RESULTS)
    shopify.http.add_response(url=RESULTS, content=FILE)
    assert [row.get("__parentId") for row in await client.fetch_bulk("products", ["id"])] == [None, f"{PRODUCT}1"]


async def test_nothing_matched(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    shopify.bulk(url=None)
    assert await client.fetch_bulk("products", ["id"]) == []


async def test_a_query_can_be_left_running_until_its_webhook(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    shopify.bulk(url=RESULTS, objectCount="2")
    shopify.data(node=None)
    operation = await client.run_bulk_operation_query("{ products { edges { node { id } } } }", wait=False)
    assert (operation.id, operation.finished) == (ID, False)
    assert await client.get_bulk_operation(operation.id) == done(object_count=2)
    assert await client.get_bulk_operation("gone") is None


@pytest.mark.parametrize("status", ["FAILED", "CANCELED", "EXPIRED"])
async def test_an_operation_that_fails_keeps_its_partial_results(
    shopify: FakeShopify, client: ShopifyClient, status: str
) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    shopify.bulk(status="CANCELING")
    shopify.bulk(status=status, errorCode="ACCESS_DENIED", partialDataUrl=RESULTS)
    shopify.http.add_response(url=RESULTS, content=FILE)
    with pytest.raises(BulkOperationError, match=f"{status}: ACCESS_DENIED") as caught:
        await client.fetch_bulk("products", ["id"])
    assert caught.value.operation
    assert len(await rows_of(client, caught.value.operation)) == 2


async def test_an_operation_shopify_does_not_know(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.data(node=None)
    with pytest.raises(BulkOperationError, match="There is no bulk operation"):
        await client.wait_for_bulk_operation(ID)


async def test_a_query_that_takes_too_long_is_canceled(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    shopify.bulk(status="RUNNING")
    shopify.bulk("bulkOperationCancel", status="CANCELING")
    with pytest.raises(BulkOperationError, match="not finished after 0s") as caught:
        await client.fetch_bulk("products", ["id"], timeout=0)
    assert caught.value.operation and caught.value.operation.status == "RUNNING"
    assert shopify.sent[-1] == ("bulkOperationCancel", {"id": ID})


async def test_a_query_whose_task_is_canceled_is_canceled_too(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.bulk("bulkOperationRunQuery", status="CREATED")
    polled = asyncio.Event()

    async def hang(request: httpx.Request) -> httpx.Response:
        polled.set()
        await asyncio.Event().wait()
        raise AssertionError

    shopify.http.add_callback(hang)
    shopify.bulk("bulkOperationCancel", status="CANCELING")
    task = asyncio.create_task(client.fetch_bulk("products", ["id"]))
    await polled.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert shopify.sent[-1] == ("bulkOperationCancel", {"id": ID})


@pytest.mark.parametrize("code", ["OPERATION_IN_PROGRESS", "LIMIT_REACHED"])
async def test_no_free_slot(shopify: FakeShopify, client: ShopifyClient, code: str) -> None:
    shopify.mutation("bulkOperationRunQuery", {"message": "wait", "code": code}, bulkOperation=None)
    with pytest.raises(BulkLimitError):
        await client.fetch_bulk("products", ["id"])


async def test_an_invalid_bulk_query(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.mutation("bulkOperationRunQuery", {"message": "no", "code": "INVALID"}, bulkOperation=None)
    with pytest.raises(UserError):
        await client.fetch_bulk("products", ["id"])


async def test_when_an_operation_finished(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.bulk(completedAt="2026-01-01T09:30:00Z")
    operation = await client.get_bulk_operation(ID)
    assert operation and operation.completed_at == datetime(2026, 1, 1, 9, 30, tzinfo=UTC)


async def test_running_operations(shopify: FakeShopify, client: ShopifyClient) -> None:
    base = {"id": ID, "type": "MUTATION", "errorCode": None, "objectCount": "0", "url": None, "partialDataUrl": None}
    finished = {**base, "status": "COMPLETED", "completedAt": "2026-01-01T00:00:00Z"}
    shopify.data(bulkOperations={"nodes": [{**base, "status": "RUNNING", "completedAt": None}, finished]})
    assert [operation.status for operation in await client.running_bulk_operations("MUTATION")] == ["RUNNING"]
    assert shopify.sent[0][1]["query"].startswith("operation_type:mutation")


async def test_a_bulk_mutation_uploads_its_rows(shopify: FakeShopify, client: ShopifyClient) -> None:
    upload(shopify)
    shopify.http.add_response(url=UPLOADS, status_code=201)
    shopify.bulk("bulkOperationRunMutation", type="MUTATION", status="CREATED")
    shopify.bulk(type="MUTATION", url=RESULTS)
    operation = await client.run_bulk_operation_mutation(
        queries.product_update(), ({"id": number} for number in (1, 2)), key="product"
    )
    assert operation.status == "COMPLETED"
    sent = shopify.http.get_requests(url=UPLOADS)[0]
    assert b'{"product": {"id": 1}}\n{"product": {"id": 2}}\n' in sent.content
    assert "X-Shopify-Access-Token" not in sent.headers
    assert shopify.sent[1][1]["stagedUploadPath"] == "tmp/1.jsonl"


async def test_refused_rows_are_found_in_the_results(shopify: FakeShopify, client: ShopifyClient) -> None:
    refused = {"message": "no"}
    row = {"data": {"tagsAdd": {"userErrors": [refused]}}, "__lineNumber": 0}
    shopify.http.add_response(url=RESULTS, json=row)
    [result] = await client.bulk_mutation_results(done())
    assert (result["line_number"], result["success"], result["errors"]) == (0, False, [refused])


async def test_a_bulk_mutation_is_never_started_twice(shopify: FakeShopify, client: ShopifyClient) -> None:
    upload(shopify)
    shopify.http.add_response(url=UPLOADS, status_code=201)
    shopify.fails(httpx.ReadTimeout)
    with pytest.raises(OutcomeUnknownError):
        await client.run_bulk_operation_mutation("mutation m { x }", [{"id": 1}], wait=False)
    assert [name for name, _ in shopify.sent] == ["stagedUploadsCreate", "bulkOperationRunMutation"]


async def test_a_bulk_mutation_needs_rows(client: ShopifyClient) -> None:
    with pytest.raises(ValueError, match="no rows"):
        await client.run_bulk_operation_mutation(queries.tags_add(), [])


@pytest.mark.parametrize(
    ("method", "rows", "line"),
    [
        ("tags_bulk_add", [{"id": "1", "tags": ["a"]}], {"id": "1", "tags": ["a"]}),
        ("tags_bulk_remove", [{"id": "1", "tags": ["a"]}], {"id": "1", "tags": ["a"]}),
        ("products_bulk_update", [{"id": "1"}], {"product": {"id": "1"}}),
        ("inventory_items_bulk_update", [{"id": "1", "input": {}}], {"id": "1", "input": {}}),
        ("publishables_bulk_publish", [{"id": "1", "input": []}], {"id": "1", "input": []}),
        ("publishables_bulk_unpublish", [{"id": "1", "input": []}], {"id": "1", "input": []}),
        (
            "product_variants_bulk_update",
            [{"productId": "1", "variants": []}],
            {"productId": "1", "variants": [], "allowPartialUpdates": False},
        ),
        ("metafields_bulk_set", [{"key": str(n)} for n in range(26)], {"metafields": [{"key": "25"}]}),
    ],
)
async def test_bulk_helpers_send_rows_shaped_for_their_mutation(
    shopify: FakeShopify, client: ShopifyClient, method: str, rows: list[dict[str, Any]], line: dict[str, Any]
) -> None:
    upload(shopify)
    shopify.http.add_response(url=UPLOADS)
    shopify.bulk("bulkOperationRunMutation", type="MUTATION", status="CREATED")
    await getattr(client, method)(rows, wait=False)
    content = shopify.http.get_requests(url=UPLOADS)[0].content
    lines = [json.loads(part) for part in content.splitlines() if part.startswith(b"{")]
    assert lines[-1] == line


async def test_a_staged_upload_survives_a_failure(shopify: FakeShopify, client: ShopifyClient) -> None:
    upload(shopify, resource_url="https://storage.example.com/image")
    shopify.http.add_exception(httpx.WriteError("dropped"), url=UPLOADS)
    shopify.http.add_response(url=UPLOADS, status_code=503)
    shopify.http.add_response(url=UPLOADS, status_code=201)
    staged = await client.staged_upload("IMAGE", "a.png", b"\x89PNG", "image/png")
    assert (staged.resource_url, staged.path) == ("https://storage.example.com/image", "tmp/1.jsonl")
    assert shopify.sent[0][1]["input"][0]["fileSize"] == "4"


@pytest.mark.parametrize(("status", "kind"), [(403, ResponseError), (503, ServerError)])
async def test_a_staged_upload_that_is_refused(shopify: FakeShopify, status: int, kind: type[Exception]) -> None:
    upload(shopify)
    shopify.http.add_response(url=UPLOADS, status_code=status)
    async with ShopifyClient("shop", "token", max_retries=0) as client:
        with pytest.raises(kind):
            await client.staged_upload("FILE", "a.txt", "text", "text/plain")


class Dropped(httpx.AsyncByteStream):
    """A download that stops after its first part."""

    def __init__(self, content: bytes) -> None:
        self.content = content

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.content
        raise httpx.ReadError("dropped")


@pytest.mark.parametrize("resumes", [True, False])
@pytest.mark.parametrize("cut", [5, 33, 40])
async def test_a_dropped_download_carries_on(
    shopify: FakeShopify, client: ShopifyClient, cut: int, resumes: bool
) -> None:
    shopify.http.add_response(url=RESULTS, stream=Dropped(FILE[:cut]))
    if resumes:
        shopify.http.add_response(
            url=RESULTS, content=FILE[cut:], status_code=206, match_headers={"Range": f"bytes={cut}-"}
        )
    else:
        shopify.http.add_response(url=RESULTS, content=FILE)
    assert await rows_of(client, done()) == [json.loads(line) for line in FILE.splitlines() if line]


async def test_a_download_that_drops_after_the_last_byte(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.http.add_response(url=RESULTS, stream=Dropped(b'{"id":1}\n{"id":2}'))
    shopify.http.add_response(url=RESULTS, status_code=416)
    assert await rows_of(client, done()) == [{"id": 1}, {"id": 2}]


async def test_the_last_line_needs_no_line_break(shopify: FakeShopify, client: ShopifyClient) -> None:
    shopify.http.add_response(url=RESULTS, content=b'{"id":1}\n{"id":2}')
    assert await rows_of(client, done()) == [{"id": 1}, {"id": 2}]


@pytest.mark.parametrize("content", [b"<html>", b"[]\n", b"\xff\n"])
async def test_results_that_are_not_jsonl_raise(shopify: FakeShopify, client: ShopifyClient, content: bytes) -> None:
    shopify.http.add_response(url=RESULTS, content=content)
    with pytest.raises(BulkOperationError, match="aren't JSONL"):
        await rows_of(client, done())


async def test_a_download_that_keeps_failing(shopify: FakeShopify) -> None:
    shopify.http.add_response(url=RESULTS, status_code=500)
    shopify.http.add_response(url=RESULTS, status_code=403, text="expired")
    async with ShopifyClient("shop", "token", max_retries=0) as client:
        with pytest.raises(ServerError):
            await rows_of(client, done())
        with pytest.raises(ResponseError) as caught:
            await rows_of(client, done())
    assert caught.value.body == "expired"


##############
# nest_rows  #
##############
def product(number: int, **fields: Any) -> dict[str, Any]:
    return {"id": f"{PRODUCT}{number}", **fields}


def child(kind: str, number: int, parent: str, **fields: Any) -> dict[str, Any]:
    return {"id": f"gid://shopify/{kind}/{number}", "__parentId": parent, **fields}


KEYS = {"ProductVariant": "variants", "Metafield": "metafields", "InventoryLevel": "levels"}


def test_children_come_before_parents_at_any_depth() -> None:
    level = {"__typename": "InventoryLevel", "available": 3, "__parentId": f"{VARIANT}1"}
    rows = [level, child("ProductVariant", 1, f"{PRODUCT}1"), child("Metafield", 9, f"{PRODUCT}1"), product(1)]
    assert nest_rows(rows, KEYS) == [
        product(
            1,
            variants=[{"id": f"{VARIANT}1", "levels": [{"__typename": "InventoryLevel", "available": 3}]}],
            metafields=[{"id": "gid://shopify/Metafield/9"}],
        )
    ]
    assert "__parentId" in level  # the rows given aren't changed


def test_repeated_rows_are_dropped() -> None:
    rows = [product(1), child("ProductVariant", 1, f"{PRODUCT}1")] * 2
    assert nest_rows(rows, KEYS) == [product(1, variants=[{"id": f"{VARIANT}1"}])]


def test_a_child_of_two_parents_goes_under_both() -> None:
    collections = [{"id": f"gid://shopify/Collection/{number}"} for number in (1, 2)]
    shared = [child("Product", 1, collection["id"]) for collection in collections]
    rows = [*collections, *shared, child("ProductVariant", 1, f"{PRODUCT}1")]
    found = nest_rows(rows, {"Product": "products", **KEYS})
    assert [c["products"] for c in found] == [[product(1, variants=[{"id": f"{VARIANT}1"}])]] * 2


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        (child("Image", 1, f"{PRODUCT}1"), "no key for Image"),
        ({"quantity": 1, "__parentId": f"{PRODUCT}1"}, "no id or __typename"),
        (child("ProductVariant", 1, f"{PRODUCT}404"), "isn't among the rows"),
    ],
)
def test_a_row_that_cannot_be_placed_raises(row: dict[str, Any], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        nest_rows([product(1), row], KEYS)


async def test_grouped_rows_can_be_nested_one_parent_at_a_time() -> None:
    async def rows() -> AsyncIterator[dict[str, Any]]:
        for number in (1, 2):
            yield product(number)
            yield child("ProductVariant", number, f"{PRODUCT}{number}")

    found = [parent async for parent in iterate_nested(rows(), KEYS)]
    assert found == [product(number, variants=[{"id": f"{VARIANT}{number}"}]) for number in (1, 2)]


def test_mutation_results_are_matched_to_their_rows() -> None:
    refused, broken = {"message": "no"}, {"message": "syntax"}
    rows: list[dict[str, Any]] = [
        {"data": {"tagsAdd": {"userErrors": [refused]}}, "__lineNumber": 1},
        {"data": {"tagsAdd": {"node": {}, "userErrors": []}}, "__lineNumber": 0},
        {"data": None, "errors": [broken]},
        {"data": {"tagsAdd": None}, "errors": [broken], "__lineNumber": 3},
        {"data": {"productCreateMedia": {"mediaUserErrors": [refused]}}, "__lineNumber": 4},
    ]
    results = parse_bulk_mutation_results(rows)
    assert [(r.get("line_number"), r["success"], r["errors"]) for r in results] == [
        (1, False, [refused]),
        (0, True, []),
        (None, False, [broken]),
        (3, False, [broken]),
        (4, False, [refused]),
    ]

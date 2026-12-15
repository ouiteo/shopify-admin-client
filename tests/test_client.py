import json
import logging
from typing import Any

import httpx
import pytest
from graphql_query import Argument, Field, Operation, Query
from pytest_httpx import HTTPXMock

from shopify_admin_client.client import ShopifyClient
from shopify_admin_client.exceptions import (
    BulkMutationInProgress,
    BulkQueryInProgress,
    CollectionReorderUserError,
    ForbiddenException,
    MetafieldUserError,
    MissingScopeError,
    QueryError,
    ReorderOutcomeUnknownError,
    RetriableException,
    ShopifyQLUnavailableError,
    ShopUnavailableException,
    ThrottledException,
    TokenExpiredException,
    TokenGrantRejected,
)
from shopify_admin_client.types import (
    BulkOperation,
    ChargeData,
    FieldsT,
    MetafieldIdentifierInput,
    MetafieldInput,
    MoveInput,
)
from shopify_admin_client.utils import format_query
from tests.conftest import json_fixture

COLLECTION_FIELDS: FieldsT = [
    Field(
        name="edges",
        fields=[
            Field(name="cursor"),
            Field(
                name="node",
                fields=[
                    Field(name="id"),
                    Field(name="title"),
                    Field(name="handle"),
                    Field(name="image", fields=[Field(name="url")]),
                    Field(name="updatedAt"),
                    Field(name="productsCount", fields=[Field(name="count")]),
                    Field(name="sortOrder"),
                    Field(name="templateSuffix"),
                ],
            ),
        ],
    ),
    Field(name="pageInfo", fields=[Field(name="hasNextPage"), Field(name="endCursor")]),
]

VARIANT_FIELDS: FieldsT = [
    Field(name="id"),
    Field(name="title"),
    Field(name="sku"),
    Field(name="price"),
    Field(name="compareAtPrice"),
    Field(name="barcode"),
    Field(name="updatedAt"),
    Field(name="inventoryQuantity"),
    Field(name="inventoryPolicy"),
    Field(name="product", fields=[Field(name="id")]),
    Field(name="inventoryItem", fields=[Field(name="id")]),
]

PRODUCT_FIELDS: FieldsT = [
    Field(
        name="edges",
        fields=[
            Field(name="cursor"),
            Field(
                name="node",
                fields=[
                    Field(name="id"),
                    Field(name="title"),
                    Field(name="handle"),
                    Field(name="updatedAt"),
                    Field(name="createdAt"),
                    Field(name="publishedAt"),
                    Field(name="status"),
                    Field(name="vendor"),
                    Field(name="productType"),
                    Field(name="tags"),
                    Field(name="featuredImage", fields=[Field(name="url")]),
                    Field(
                        name="variants",
                        arguments=[Argument(name="first", value=250)],
                        fields=[Field(name="nodes", fields=VARIANT_FIELDS)],
                    ),
                ],
            ),
        ],
    ),
    Field(name="pageInfo", fields=[Field(name="hasNextPage"), Field(name="endCursor")]),
]

ORDER_FIELDS: FieldsT = [
    Field(
        name="edges",
        fields=[
            Field(name="cursor"),
            Field(
                name="node",
                fields=[
                    Field(name="id"),
                    Field(name="name"),
                    Field(name="createdAt"),
                    Field(name="updatedAt"),
                    Field(name="customer", fields=[Field(name="id")]),
                    Field(
                        name="lineItems",
                        arguments=[Argument(name="first", value=250)],
                        fields=[
                            Field(
                                name="nodes",
                                fields=[
                                    Field(name="id"),
                                    Field(name="product", fields=[Field(name="id")]),
                                    Field(name="variant", fields=[Field(name="id")]),
                                    Field(name="quantity"),
                                    Field(
                                        name="originalUnitPriceSet",
                                        fields=[Field(name="shopMoney", fields=[Field(name="amount")])],
                                    ),
                                    Field(
                                        name="discountAllocations",
                                        fields=[
                                            Field(
                                                name="allocatedAmountSet",
                                                fields=[Field(name="shopMoney", fields=[Field(name="amount")])],
                                            )
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
        ],
    ),
    Field(name="pageInfo", fields=[Field(name="hasNextPage"), Field(name="endCursor")]),
]


async def test_basic_graphql_call(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["getShopName"] = {"data": {"shop": {"name": "Test Store 1"}}}

    query = Operation(type="query", name="getShopName", queries=[Query(name="shop", fields=["name"])])

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.graphql(query)

    assert response == {"data": {"shop": {"name": "Test Store 1"}}}

    # test client with timeout
    async with ShopifyClient("test-store", "access-token", timeout=60.0) as client:
        response = await client.graphql(query)

    assert response == {"data": {"shop": {"name": "Test Store 1"}}}


async def test_graphql_call_with_pagination(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["GetProducts"] = {
        "data": {
            "products": {
                "edges": [
                    {"node": {"id": "1", "title": "Product 1"}},
                    {"node": {"id": "2", "title": "Product 2"}},
                ],
                "pageInfo": {
                    "hasNextPage": False,
                    "endCursor": None,
                },
            }
        }
    }

    query = Operation(
        type="query",
        name="GetProducts",
        queries=[
            Query(name="products", fields=["id", "title", Field(name="pageInfo", fields=["hasNextPage", "endCursor"])])
        ],
    )

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.graphql_call_with_pagination(query)

    assert response == [
        {"id": "1", "title": "Product 1"},
        {"id": "2", "title": "Product 2"},
    ]


async def test_graphql_paginated_no_pageinfo(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["GetProducts"] = {
        "data": {
            "products": {
                "edges": [{"node": {"id": "1", "title": "Product 1"}}, {"node": {"id": "2", "title": "Product 2"}}]
            }
        }
    }

    query = Operation(
        type="query",
        name="GetProducts",
        queries=[
            Query(name="products", fields=["id", "title", Field(name="pageInfo", fields=["hasNextPage", "endCursor"])])
        ],
    )

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.graphql_call_with_pagination(query)

    assert response == [
        {"id": "1", "title": "Product 1"},
        {"id": "2", "title": "Product 2"},
    ]


async def test_graphql_call_with_unrecoverable_error(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["getShopName"] = {
        "error": {
            "data": None,
            "errors": [{"message": "Invalid query syntax"}],
        }
    }

    query = Operation(type="query", name="getShopName", queries=[Query(name="shop", fields=["name"])])

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError) as exc_info:
            await client.graphql(query)

    assert "Invalid query syntax" in str(exc_info.value)


async def test_graphql_logs_extensions_cost(
    mock_shopify_api: dict[str, dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    mock_shopify_api["getShopName"] = {
        "data": {"shop": {"name": "Test Store 1"}},
        "extensions": {
            "cost": {
                "requestedQueryCost": 5,
                "actualQueryCost": 5,
                "throttleStatus": {"maximumAvailable": 2000.0, "currentlyAvailable": 1995, "restoreRate": 100.0},
            }
        },
    }

    query = Operation(type="query", name="getShopName", queries=[Query(name="shop", fields=["name"])])
    async with ShopifyClient("test-store", "access-token") as client:
        with caplog.at_level(logging.INFO, logger="shopify_admin_client.client"):
            await client.graphql(query)

    record = next(record for record in caplog.records if record.message.startswith("graphql_cost"))
    message = record.getMessage()
    assert "shop=test-store" in message
    assert "operation=getShopName" in message
    assert "requested=5" in message
    assert "actual=5" in message
    assert "available=1995" in message


async def test_graphql_does_not_log_without_extensions_cost(
    mock_shopify_api: dict[str, dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    mock_shopify_api["getShopName"] = {"data": {"shop": {"name": "Test Store 1"}}}

    query = Operation(type="query", name="getShopName", queries=[Query(name="shop", fields=["name"])])
    async with ShopifyClient("test-store", "access-token") as client:
        with caplog.at_level(logging.INFO, logger="shopify_admin_client.client"):
            await client.graphql(query)

    assert not any(record.message.startswith("graphql_cost") for record in caplog.records)


async def test_graphql_logs_cost_for_anonymous_operation(
    httpx_mock: HTTPXMock, caplog: pytest.LogCaptureFixture
) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://test-store.myshopify.com/admin/api/2026-10/graphql.json",
        json={
            "data": {"shop": {"name": "Test Store 1"}},
            "extensions": {
                "cost": {
                    "requestedQueryCost": 1,
                    "actualQueryCost": 1,
                    "throttleStatus": {"currentlyAvailable": 1999},
                }
            },
        },
    )

    query = Operation(type="query", queries=[Query(name="shop", fields=["name"])])
    async with ShopifyClient("test-store", "access-token") as client:
        with caplog.at_level(logging.INFO, logger="shopify_admin_client.client"):
            await client.graphql(query)

    record = next(record for record in caplog.records if record.message.startswith("graphql_cost"))
    assert "operation=anonymous" in record.getMessage()


async def test_graphql_logs_cost_on_graphql_error_response(
    mock_shopify_api: dict[str, dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    mock_shopify_api["getShopName"] = {
        "data": None,
        "errors": [{"message": "Invalid query syntax"}],
        "extensions": {
            "cost": {
                "requestedQueryCost": 3,
                "actualQueryCost": 3,
                "throttleStatus": {"currentlyAvailable": 1997},
            }
        },
    }

    query = Operation(type="query", name="getShopName", queries=[Query(name="shop", fields=["name"])])
    async with ShopifyClient("test-store", "access-token") as client:
        with caplog.at_level(logging.INFO, logger="shopify_admin_client.client"):
            with pytest.raises(QueryError):
                await client.graphql(query)

    assert any(record.message.startswith("graphql_cost") for record in caplog.records)


def _running_bulk_ops(count: int) -> dict[str, Any]:
    """``count`` active ops (one CREATED, the rest RUNNING) plus finished ones that must not count."""
    statuses = ["CREATED", *["RUNNING"] * (count - 1)] if count else []
    statuses += ["COMPLETED", "FAILED", "CANCELED"]
    nodes = [{"id": f"gid://shopify/BulkOperation/{i}", "status": s} for i, s in enumerate(statuses)]
    return {"data": {"bulkOperations": {"nodes": nodes}}}


async def test_run_bulk_operation_query_with_error(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["recentBulkOperations"] = {
        "error": {
            "data": {
                "bulkOperationRunQuery": {
                    "bulkOperation": None,
                    "userErrors": [{"message": "Invalid query syntax"}],
                }
            }
        }
    }

    query = Query(name="bulkOperationRunQuery", fields=["userErrors"])

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError) as exc_info:
            await client.run_bulk_operation_query(query)

    assert "Invalid query syntax" in str(exc_info.value)


async def test_products_bulk_update_submits(httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.products_bulk_update(
            [
                {"id": "gid://shopify/Product/1", "status": "DRAFT"},
                {"id": "gid://shopify/Product/2", "title": "New title"},
                {"id": "gid://shopify/Product/3", "status": "ACTIVE"},
            ],
            wait=False,
        )

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


async def test_publishables_bulk_publish_submits(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.publishables_bulk_publish(
            [
                {"id": "gid://shopify/Product/1", "input": [{"publicationId": "gid://shopify/Publication/9"}]},
                {"id": "gid://shopify/Product/2", "input": [{"publicationId": "gid://shopify/Publication/9"}]},
            ],
            wait=False,
        )

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


async def test_publishables_bulk_unpublish_submits(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.publishables_bulk_unpublish(
            [
                {"id": "gid://shopify/Product/1", "input": [{"publicationId": "gid://shopify/Publication/9"}]},
                {"id": "gid://shopify/Product/2", "input": [{"publicationId": "gid://shopify/Publication/9"}]},
            ],
            wait=False,
        )

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


async def test_metafields_bulk_set_submits(httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    metafields = [
        MetafieldInput(namespace="my_app", ownerId=f"gid://shopify/Product/{i}", key="test_key", value=f"v{i}")
        for i in range(60)
    ]

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.metafields_bulk_set(metafields, wait=False)

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


async def test_inventory_items_bulk_update_submits(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.inventory_items_bulk_update(
            [
                {"id": "gid://shopify/InventoryItem/9", "input": {"cost": "4.50"}},
                {"id": "gid://shopify/InventoryItem/10", "input": {"cost": "7.25", "tracked": True}},
            ],
            wait=False,
        )

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


async def test_product_variants_bulk_update_submits(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.product_variants_bulk_update(
            [
                {
                    "productId": "gid://shopify/Product/1",
                    "variants": [
                        {"id": "gid://shopify/ProductVariant/10", "price": "9.99", "compareAtPrice": "12.99"},
                        {"id": "gid://shopify/ProductVariant/11", "price": "19.99"},
                    ],
                },
                {
                    "productId": "gid://shopify/Product/2",
                    "variants": [{"id": "gid://shopify/ProductVariant/20", "price": "29.99", "barcode": "X1"}],
                },
            ],
            wait=False,
        )

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


def _uploaded_jsonl(httpx_mock: HTTPXMock) -> bytes:
    for request in httpx_mock.get_requests():
        if str(request.url) == "https://upload.com/":
            return bytes(request.content)
    raise AssertionError("no staged-upload POST captured")


async def test_product_variants_bulk_update_defaults_to_no_partial_updates(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        await client.product_variants_bulk_update(
            [{"productId": "gid://shopify/Product/1", "variants": [{"id": "gid://shopify/ProductVariant/10"}]}],
            wait=False,
        )

    assert b'"allowPartialUpdates": false' in _uploaded_jsonl(httpx_mock)


async def test_product_variants_bulk_update_allows_partial_updates_when_requested(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        await client.product_variants_bulk_update(
            [{"productId": "gid://shopify/Product/1", "variants": [{"id": "gid://shopify/ProductVariant/10"}]}],
            wait=False,
            allow_partial_updates=True,
        )

    assert b'"allowPartialUpdates": true' in _uploaded_jsonl(httpx_mock)


async def test_run_bulk_operation_mutation_rejected_at_concurrency_limit(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """The MUTATION precheck mirrors the QUERY one: when the app already has five
    bulk mutations running on this store, surface BulkMutationInProgress so the
    caller can retry-with-backoff instead of staging an upload that will be
    rejected later.
    """
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(5)

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(BulkMutationInProgress):
            await client.products_bulk_update(
                [{"id": "gid://shopify/Product/1", "status": "DRAFT"}],
                wait=False,
            )


async def test_run_bulk_operation_mutation_submits_below_concurrency_limit(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(4)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.products_bulk_update([{"id": "gid://shopify/Product/1", "status": "DRAFT"}], wait=False)

    assert result == BulkOperation("gid://shopify/BulkOperation/1")


async def test_is_bulk_job_running_keeps_any_active_operation_semantics(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(1)

    async with ShopifyClient("test-store", "access-token") as client:
        assert await client.is_bulk_job_running("QUERY") is True
        assert await client.is_bulk_job_capacity_full("QUERY") is False


async def test_bulk_operation_capacity_query_filters_to_active_operations(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(5)

    async with ShopifyClient("test-store", "access-token") as client:
        assert await client.is_bulk_job_capacity_full("MUTATION") is True

    request = next(
        request
        for request in httpx_mock.get_requests()
        if "recentBulkOperations" in json.loads(request.content)["query"]
    )
    payload = json.loads(request.content)
    assert payload["variables"] == {"query": "operation_type:mutation (status:created OR status:running)"}
    assert "first: 5" in payload["query"]


async def test_poll_until_complete_tracks_job_by_id(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    """With concurrent bulk ops the polled job needn't be the shop's newest, so polling must look it up by id."""
    mock_shopify_api["GetBulkOperation"] = {
        "data": {
            "node": {
                "id": "gid://shopify/BulkOperation/1",
                "status": "COMPLETED",
                "objectCount": 3,
                "url": "https://download.com/1.jsonl",
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        url = await client.poll_until_complete("gid://shopify/BulkOperation/1", "QUERY")

    assert str(url) == "https://download.com/1.jsonl"


_OP_IN_PROGRESS = {"field": None, "message": "already in progress", "code": "OPERATION_IN_PROGRESS"}
_INVALID_MUTATION = {"field": ["mutation"], "message": "invalid", "code": "INVALID_MUTATION"}
_INVALID_QUERY = {"field": ["query"], "message": "invalid", "code": "INVALID_QUERY"}


@pytest.mark.parametrize(
    "user_errors, expected",
    [
        ([_OP_IN_PROGRESS], BulkMutationInProgress),
        ([_INVALID_MUTATION, _OP_IN_PROGRESS], BulkMutationInProgress),
        ([_INVALID_MUTATION], ValueError),
    ],
)
async def test_run_bulk_operation_mutation_submit_usererror_classification(
    user_errors: list[dict[str, Any]],
    expected: type[Exception],
    httpx_mock: HTTPXMock,
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """Precheck passes but Shopify rejects at submit (the TOCTOU race loser).
    OPERATION_IN_PROGRESS — alone or mixed with other errors — must surface as the
    retriable BulkMutationInProgress so the caller backs off; any other userError
    must keep raising ValueError so retry isn't widened to genuine failures.
    """
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = {
        "data": {"bulkOperationRunMutation": {"bulkOperation": None, "userErrors": user_errors}}
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(expected):
            await client.products_bulk_update([{"id": "gid://shopify/Product/1", "status": "DRAFT"}], wait=False)


@pytest.mark.parametrize(
    "user_errors, expected",
    [
        ([_OP_IN_PROGRESS], BulkQueryInProgress),
        ([_INVALID_QUERY], QueryError),
    ],
)
async def test_run_bulk_operation_query_submit_usererror_classification(
    user_errors: list[dict[str, Any]],
    expected: type[Exception],
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """Symmetric to the mutation path: a submit-time OPERATION_IN_PROGRESS surfaces
    as the retriable BulkQueryInProgress; other userErrors stay QueryError."""
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["bulkOperationRunQuery"] = {
        "data": {"bulkOperationRunQuery": {"bulkOperation": None, "userErrors": user_errors}}
    }

    query = Query(name="bulkOperationRunQuery", fields=["userErrors"])

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(expected):
            await client.run_bulk_operation_query(query, wait=False)


async def test_get_bulk_operation_by_id_returns_node(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["GetBulkOperation"] = {
        "data": {
            "node": {
                "id": "gid://shopify/BulkOperation/42",
                "status": "COMPLETED",
                "objectCount": "3",
                "url": "https://example.com/result.jsonl",
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        node = await client.get_bulk_operation_by_id("gid://shopify/BulkOperation/42")

    assert node is not None
    assert node["id"] == "gid://shopify/BulkOperation/42"
    assert node["status"] == "COMPLETED"


async def test_get_bulk_operation_by_id_missing_node_returns_none(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    mock_shopify_api["GetBulkOperation"] = {"data": {"node": None}}

    async with ShopifyClient("test-store", "access-token") as client:
        node = await client.get_bulk_operation_by_id("gid://shopify/BulkOperation/missing")

    assert node is None


async def test_generate_redirect_url() -> None:
    url = ShopifyClient.generate_redirect_url(
        client_id="test-client",
        scopes=["read_products", "write_products"],
        store="test-store",
        state="test-state",
        redirect_uri="https://example.com/callback",
    )

    expected = (
        "https://test-store.myshopify.com/admin/oauth/authorize?"
        "client_id=test-client"
        "&scope=read_products%2Cwrite_products"
        "&redirect_uri=https%3A%2F%2Fexample.com%2Fcallback"
        "&state=test-state"
    )
    assert url == expected


async def test_shop_not_available(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["unavailableStore"] = {
        "error": {"data": None, "errors": [{"message": "This is error msg"}], "status": 402}
    }
    query = Operation(type="query", name="unavailableStore", queries=[Query(name="shop", fields=["name"])])
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(ShopUnavailableException):
            await client.graphql(query)


async def test_shop_locked(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["lockedStore"] = {"error": {"data": None, "errors": "This store is unavailable", "status": 423}}
    query = Operation(type="query", name="lockedStore", queries=[Query(name="shop", fields=["name"])])
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(ShopUnavailableException):
            await client.graphql(query)


async def test_get_metafield_definitions(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    mock_shopify_api["metafieldDefinitions"] = json_fixture("metafield/list.json")

    async with ShopifyClient("test-store", "access-token") as client:
        definitions = await client.get_metafield_definitions()

    assert len(definitions) == 1
    assert definitions[0]["namespace"] == "test_namespace"
    assert definitions[0]["capabilities"]["adminFilterable"] == {"enabled": True, "eligible": True}


async def test_set_metafields(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["SetMetafields"] = json_fixture("metafield/update.json")

    async with ShopifyClient("test-store", "access-token") as client:
        metafeld_input = MetafieldInput(
            namespace="my_app",
            ownerId="gid://shopify/Product/1",
            key="test_key",
            value="test_value",
        )
        response = await client.set_metafields([metafeld_input])

    assert response == json_fixture("metafield/update.json")["data"]["metafieldsSet"]["metafields"]


async def test_set_metafields_user_error(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["SetMetafields"] = {
        "data": {"metafieldsSet": {"metafields": [], "userErrors": [{"field": ["value"], "message": "bad value"}]}}
    }

    async with ShopifyClient("test-store", "access-token") as client:
        metafeld_input = MetafieldInput(namespace="my_app", ownerId="gid://shopify/Product/1", key="k", value="v")
        with pytest.raises(MetafieldUserError, match="Error setting metafields"):
            await client.set_metafields([metafeld_input])
        # Callers catching ValueError must still handle it.
        assert issubclass(MetafieldUserError, ValueError)


async def test_reorder_product_variants_raises_user_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["productVariantsBulkReorder"] = {
        "data": {
            "productVariantsBulkReorder": {
                "product": None,
                "userErrors": [{"code": "INVALID_POSITION", "field": ["positions"], "message": "bad position"}],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.reorder_product_variants(
                "gid://shopify/Product/1", [{"id": "gid://shopify/ProductVariant/2", "position": 0}]
            )


async def test_tags_add(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["tagsAdd"] = json_fixture("tags/add.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.tags_add("gid://shopify/Product/123", ["sale", "clearance"])

    assert result["node"]["id"] == "gid://shopify/Product/123"


async def test_tags_remove(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["tagsRemove"] = json_fixture("tags/remove.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.tags_remove("gid://shopify/Product/123", ["sale"])

    assert result["node"]["id"] == "gid://shopify/Product/123"


async def test_tags_add_with_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["tagsAdd"] = json_fixture("tags/add_error.json")

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(ValueError, match="Error adding tags"):
            await client.tags_add("gid://shopify/Product/999", ["sale"])


async def test_list_access_scopes(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    fixture_data = json_fixture("access_scopes.json")
    mock_shopify_api["accessScopes"] = fixture_data
    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.list_access_scopes()

    assert response == ["read_products", "write_products"]


async def test_create_subscription(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["appSubscriptionCreate"] = json_fixture("subscription/create.json")

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.create_subscription(
            ChargeData(
                plan_name="SILVER",
                price=100.00,
                return_url="https://example.com/return",
                test=False,
                trial_days=0,
                charge_type="EVERY_30_DAYS",
            )
        )

    assert response == "https://fake-store.myshopify.com/return"


async def test_create_subscription_with_discount(
    mock_shopify_api: dict[str, dict[str, Any]],
    httpx_mock: HTTPXMock,
) -> None:
    mock_shopify_api["appSubscriptionCreate"] = json_fixture("subscription/create.json")

    async with ShopifyClient("test-store", "access-token") as client:
        await client.create_subscription(
            ChargeData(
                plan_name="SILVER",
                price=100.00,
                return_url="https://example.com/return",
                test=False,
                trial_days=0,
                charge_type="EVERY_30_DAYS",
                discount=30.00,
            )
        )

    request = httpx_mock.get_requests()[-1]
    body = json.loads(request.content)
    details = body["variables"]["lineItems"][0]["plan"]["appRecurringPricingDetails"]
    assert details["discount"] == {"value": {"amount": 30.00}}


async def test_create_subscription_without_discount_omits_field(
    mock_shopify_api: dict[str, dict[str, Any]],
    httpx_mock: HTTPXMock,
) -> None:
    mock_shopify_api["appSubscriptionCreate"] = json_fixture("subscription/create.json")

    async with ShopifyClient("test-store", "access-token") as client:
        await client.create_subscription(
            ChargeData(
                plan_name="SILVER",
                price=100.00,
                return_url="https://example.com/return",
                test=False,
                trial_days=0,
                charge_type="EVERY_30_DAYS",
            )
        )

    request = httpx_mock.get_requests()[-1]
    body = json.loads(request.content)
    details = body["variables"]["lineItems"][0]["plan"]["appRecurringPricingDetails"]
    assert "discount" not in details


@pytest.mark.parametrize(
    ("remaining_intervals", "discounted_amount", "currency"),
    [(None, None, "USD"), (None, "0.00", "USD"), (2, "70.50", "CAD")],
    ids=["full-price", "permanent-full-discount", "limited-discount"],
)
async def test_list_active_subscriptions(
    mock_shopify_api: dict[str, dict[str, Any]],
    remaining_intervals: int | None,
    discounted_amount: str | None,
    currency: str,
) -> None:
    payload = json_fixture("subscription/active_subscriptions.json")
    line_item = payload["data"]["appInstallation"]["activeSubscriptions"][0]["lineItems"][0]
    pricing = line_item["plan"]["pricingDetails"]
    price = {"amount": "100.00", "currencyCode": currency}
    discount = (
        None
        if discounted_amount is None
        else {
            "remainingDurationInIntervals": remaining_intervals,
            "priceAfterDiscount": {"amount": discounted_amount, "currencyCode": currency},
        }
    )
    pricing.update(price=price, discount=discount)
    mock_shopify_api["listActiveSubscriptions"] = payload

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.list_active_subscriptions()

    assert response == [
        {
            "id": "gid://shopify/AppSubscription/1234567890",
            "name": "BRONZE",
            "status": "ACTIVE",
            "test": False,
            "price": 100.0,
            "interval": "EVERY_30_DAYS",
            "recurring_price": price,
            "discount": discount,
        }
    ]


async def test_cancel_subscription(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["appSubscriptionCancel"] = json_fixture("subscription/cancel.json")

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.cancel_subscription("1234567890")

    assert response is True


async def test_update_redirect_csv(httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.upload_redirect_csv(
            [{"source_url": "https://example.com/1", "target_url": "https://example.com/2"}]
        )
    assert response == "https://upload.com/thing"


async def test_create_redirects_import(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["urlRedirectImportCreate"] = json_fixture("redirect_import_create.json")
    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.create_redirects_import("https://example.com/redirects.csv")
    assert (
        response
        == json_fixture("redirect_import_create.json")["data"]["urlRedirectImportCreate"]["urlRedirectImport"]["id"]
    )


async def test_submit_redirects_import(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["RedirectImportSubmit"] = json_fixture("redirect_import_submit.json")
    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.submit_redirects_import("gid://shopify/UrlRedirectImport/1")
    assert response == json_fixture("redirect_import_submit.json")["data"]["urlRedirectImportSubmit"]["job"]


TOKEN_URL = "https://test-store.myshopify.com/admin/oauth/access_token"
TOKEN_PAIR = {
    "access_token": "shpat_new",
    "scope": "read_products",
    "expires_in": 3600,
    "refresh_token": "shprt_new",
    "refresh_token_expires_in": 7776000,
}


async def test_exchange_code_requests_an_expiring_token(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(method="POST", url=TOKEN_URL, json=TOKEN_PAIR)

    assert await ShopifyClient.exchange_code("test-store", "code", "id", "secret") == TOKEN_PAIR
    body = json.loads(httpx_mock.get_requests()[0].content)
    assert body == {"client_id": "id", "client_secret": "secret", "code": "code", "expiring": "1"}


async def test_refresh_access_token(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(method="POST", url=TOKEN_URL, json=TOKEN_PAIR)

    assert await ShopifyClient.refresh_access_token("test-store", "shprt_old", "id", "secret") == TOKEN_PAIR
    body = json.loads(httpx_mock.get_requests()[0].content)
    assert body == {
        "client_id": "id",
        "client_secret": "secret",
        "grant_type": "refresh_token",
        "refresh_token": "shprt_old",
    }


async def test_migrate_to_expiring_token(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(method="POST", url=TOKEN_URL, json=TOKEN_PAIR)

    assert await ShopifyClient.migrate_to_expiring_token("test-store", "shpat_old", "id", "secret") == TOKEN_PAIR
    body = json.loads(httpx_mock.get_requests()[0].content)
    assert body["grant_type"] == "urn:ietf:params:oauth:grant-type:token-exchange"
    assert body["subject_token"] == "shpat_old"
    assert body["subject_token_type"] == body["requested_token_type"]
    assert body["requested_token_type"] == "urn:shopify:params:oauth:token-type:offline-access-token"
    assert body["expiring"] == "1"


@pytest.mark.parametrize("status_code", [400, 401])
async def test_token_grant_rejected(httpx_mock: HTTPXMock, status_code: int) -> None:
    httpx_mock.add_response(
        method="POST",
        url=TOKEN_URL,
        status_code=status_code,
        json={"error": "invalid_request", "error_description": "This request requires an active refresh_token"},
    )

    with pytest.raises(TokenGrantRejected) as exc:
        await ShopifyClient.refresh_access_token("test-store", "shprt_used", "id", "secret")
    assert exc.value.status_code == status_code
    assert exc.value.error_code == "invalid_request"
    assert exc.value.error_description == "This request requires an active refresh_token"


@pytest.mark.parametrize("body", ["not json", '["unexpected"]', '{"error": {"message": "invalid"}}'])
async def test_token_grant_rejected_with_unstructured_body(httpx_mock: HTTPXMock, body: str) -> None:
    httpx_mock.add_response(method="POST", url=TOKEN_URL, status_code=401, text=body)

    with pytest.raises(TokenGrantRejected) as exc:
        await ShopifyClient.refresh_access_token("test-store", "shprt_used", "id", "secret")
    assert exc.value.status_code == 401
    assert exc.value.error_code is None
    assert exc.value.error_description is None


@pytest.mark.parametrize(
    "body",
    [
        "<html><body>Oauth error invalid_grant: This request requires an active refresh_token</body></html>",
        "OAUTH ERROR invalid_grant: This request requires an active refresh_token",
    ],
)
async def test_token_grant_rejected_html_body_is_parsed(httpx_mock: HTTPXMock, body: str) -> None:
    httpx_mock.add_response(method="POST", url=TOKEN_URL, status_code=401, text=body)

    with pytest.raises(TokenGrantRejected) as exc:
        await ShopifyClient.refresh_access_token("test-store", "shprt_used", "id", "secret")
    assert exc.value.status_code == 401
    assert exc.value.error_code == "invalid_grant"
    assert exc.value.error_description == "This request requires an active refresh_token"


async def test_token_grant_server_error_is_not_a_rejection(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(method="POST", url=TOKEN_URL, status_code=503)

    with pytest.raises(httpx.HTTPStatusError):
        await ShopifyClient.refresh_access_token("test-store", "shprt_old", "id", "secret")


async def test_delete_collection(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionDelete"] = json_fixture("collection/delete.json")
    deleted_collection_id = "gid://shopify/Collection/1"

    async with ShopifyClient("test-store", "access-token") as client:
        response = await client.delete_collection(deleted_collection_id)

    assert response == deleted_collection_id


async def test_reorder_products_in_collection(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionReorderProducts"] = json_fixture("collection/reorder_products.json")
    async with ShopifyClient("test-store", "access-token") as client:
        moves: list[MoveInput] = [
            {"productId": "gid://shopify/Product/20995642", "newPosition": 1},
        ]
        response = await client.reorder_products_in_collection("gid://shopify/Collection/79210309", moves)

    assert response == json_fixture("collection/reorder_products.json")["data"]["collectionReorderProducts"]["job"]


async def test_reorder_products_in_collection_user_errors_with_code(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """CollectionReorderProductsUserError (API 2025-10+) includes ``code``."""
    mock_shopify_api["collectionReorderProducts"] = {
        "data": {
            "collectionReorderProducts": {
                "job": None,
                "userErrors": [
                    {
                        "field": ["moves", "0", "productId"],
                        "message": "The move is invalid.",
                        "code": "INVALID_MOVE",
                    }
                ],
            }
        }
    }
    async with ShopifyClient("test-store", "access-token") as client:
        moves: list[MoveInput] = [
            {"productId": "gid://shopify/Product/999", "newPosition": 1},
        ]
        with pytest.raises(
            CollectionReorderUserError,
            match=r"collectionReorderProducts user error: code=INVALID_MOVE",
        ) as exc_info:
            await client.reorder_products_in_collection("gid://shopify/Collection/79210309", moves)
    assert exc_info.value.code == "INVALID_MOVE"


REORDER_MOVES: list[MoveInput] = [{"productId": "gid://shopify/Product/1", "newPosition": 0}]


@pytest.fixture
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _no_sleep(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr("asyncio.sleep", _no_sleep)


@pytest.mark.parametrize(
    "first_failure",
    [
        {"exception": httpx.ConnectError("refused")},
        {"exception": httpx.ConnectTimeout("connect timed out")},
        {"exception": httpx.PoolTimeout("pool exhausted")},
        {"status_code": 429},
        {"json": {"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]}},
    ],
)
async def test_mutations_retry_failures_shopify_never_ran(
    httpx_mock: HTTPXMock, no_retry_wait: None, first_failure: dict[str, Any]
) -> None:
    if "exception" in first_failure:
        httpx_mock.add_exception(first_failure["exception"])
    else:
        httpx_mock.add_response(**first_failure)
    response = json_fixture("collection/reorder_products.json")
    httpx_mock.add_response(json=response)
    async with ShopifyClient("test", "token") as client:
        job = await client.reorder_products_in_collection("gid://shopify/Collection/1", REORDER_MOVES)
    assert job == response["data"]["collectionReorderProducts"]["job"]
    requests = httpx_mock.get_requests()
    assert len(requests) == 2
    assert requests[0].content == requests[1].content


@pytest.mark.parametrize(
    "failure",
    [
        {"exception": httpx.ReadTimeout("read timed out")},
        {"exception": httpx.ReadError("connection reset")},
        {"exception": httpx.WriteError("broken pipe")},
        {"exception": httpx.WriteTimeout("write timed out")},
        {"exception": httpx.RemoteProtocolError("server disconnected")},
        {"status_code": 500},
        {"status_code": 502},
        {"status_code": 504},
        {"status_code": 520},
        {"json": {"errors": [{"message": "Timeout", "extensions": {"code": "TIMEOUT"}}]}},
        {"json": {"errors": [{"message": "Internal", "extensions": {"code": "INTERNAL_SERVER_ERROR"}}]}},
    ],
)
async def test_mutations_never_resubmit_after_an_unknown_outcome(
    httpx_mock: HTTPXMock, no_retry_wait: None, failure: dict[str, Any]
) -> None:
    if "exception" in failure:
        httpx_mock.add_exception(failure["exception"])
    else:
        httpx_mock.add_response(**failure)

    async with ShopifyClient("test", "token") as client:
        with pytest.raises(ReorderOutcomeUnknownError) as exc:
            await client.reorder_products_in_collection("gid://shopify/Collection/1", REORDER_MOVES)
    if "exception" in failure:
        assert exc.value.__cause__ is failure["exception"]
    else:
        assert isinstance(exc.value.__cause__, RetriableException)
    assert len(httpx_mock.get_requests()) == 1


async def test_create_manual_collection(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionCreate"] = json_fixture("collection/create.json")

    async with ShopifyClient("test-store", "access-token") as client:
        collection = await client.create_manual_collection({"title": "New Custom Collection"})

    assert collection["id"] == "gid://shopify/Collection/999"
    assert collection["title"] == "New Custom Collection"


async def test_update_collection(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionUpdate"] = json_fixture("collection/update.json")

    async with ShopifyClient("test-store", "access-token") as client:
        collection = await client.update_collection(
            {"id": "gid://shopify/Collection/5001", "title": "Updated Collection"}
        )

    assert collection["id"] == "gid://shopify/Collection/5001"
    assert collection["title"] == "Updated Collection"
    assert collection["handle"] == "updated-collection"
    assert collection["sortOrder"] == "MANUAL"
    assert collection["templateSuffix"] == ""


async def test_duplicate_collection_defaults_to_unpublished(
    mock_shopify_api: dict[str, dict[str, Any]], httpx_mock: HTTPXMock
) -> None:
    mock_shopify_api["collectionDuplicate"] = json_fixture("collection/duplicate.json")

    async with ShopifyClient("test-store", "access-token") as client:
        collection = await client.duplicate_collection("gid://shopify/Collection/5001", "Summer Sale - COPY")

    assert collection == {"id": "gid://shopify/Collection/7001", "title": "Summer Sale - COPY"}
    sent = json.loads(httpx_mock.get_requests()[-1].content)["variables"]["input"]
    assert sent == {
        "collectionId": "gid://shopify/Collection/5001",
        "newTitle": "Summer Sale - COPY",
        "copyPublications": False,
    }


async def test_duplicate_collection_copies_publications_when_asked(
    mock_shopify_api: dict[str, dict[str, Any]], httpx_mock: HTTPXMock
) -> None:
    mock_shopify_api["collectionDuplicate"] = json_fixture("collection/duplicate.json")

    async with ShopifyClient("test-store", "access-token") as client:
        await client.duplicate_collection("gid://shopify/Collection/5001", "Summer Sale - COPY", copy_publications=True)

    sent = json.loads(httpx_mock.get_requests()[-1].content)["variables"]["input"]
    assert sent["copyPublications"] is True


async def test_duplicate_collection_surfaces_async_job(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionDuplicate"] = {
        "data": {
            "collectionDuplicate": {
                "collection": {"id": "gid://shopify/Collection/7001", "title": "Big - COPY"},
                "job": {"id": "gid://shopify/Job/abc", "done": False},
                "userErrors": [],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        collection = await client.duplicate_collection("gid://shopify/Collection/5001", "Big - COPY")

    assert collection["id"] == "gid://shopify/Collection/7001"
    assert collection["job"] == {"id": "gid://shopify/Job/abc", "done": False}


async def test_duplicate_collection_user_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionDuplicate"] = {
        "data": {
            "collectionDuplicate": {
                "collection": None,
                "job": None,
                "userErrors": [
                    {"code": "COLLECTION_NOT_FOUND", "field": ["collectionId"], "message": "Collection not found"}
                ],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.duplicate_collection("gid://shopify/Collection/404", "Nope")


async def test_add_products_to_collection(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionAddProducts"] = json_fixture("collection/add_products.json")

    async with ShopifyClient("test-store", "access-token") as client:
        result = await client.add_products_to_collection(
            "gid://shopify/Collection/5001",
            ["gid://shopify/Product/6001", "gid://shopify/Product/6002"],
        )

    assert result["id"] == "gid://shopify/Collection/5001"


async def test_remove_products_from_collection(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionRemoveProducts"] = json_fixture("collection/remove_products.json")

    async with ShopifyClient("test-store", "access-token") as client:
        job = await client.remove_products_from_collection(
            "gid://shopify/Collection/5001",
            ["gid://shopify/Product/6001", "gid://shopify/Product/6002"],
        )

    assert job == {"id": "gid://shopify/Job/af3cb206-d472-4a54-902b-f34df6af4eb5"}


async def test_create_manual_collection_user_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionCreate"] = {
        "data": {
            "collectionCreate": {
                "collection": None,
                "userErrors": [{"field": ["title"], "message": "Title is required"}],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.create_manual_collection({"title": ""})


async def test_update_collection_user_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionUpdate"] = {
        "data": {
            "collectionUpdate": {
                "collection": None,
                "userErrors": [{"field": ["id"], "message": "Collection not found"}],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.update_collection({"id": "gid://shopify/Collection/missing", "title": "X"})


async def test_add_products_to_collection_user_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionAddProducts"] = {
        "data": {
            "collectionAddProducts": {
                "collection": None,
                "userErrors": [{"field": ["id"], "message": "Smart collection"}],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.add_products_to_collection("gid://shopify/Collection/5001", ["gid://shopify/Product/6001"])


async def test_remove_products_from_collection_user_errors(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    mock_shopify_api["collectionRemoveProducts"] = {
        "data": {"collectionRemoveProducts": {"job": None, "userErrors": [{"field": ["id"], "message": "Not found"}]}}
    }

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.remove_products_from_collection(
                "gid://shopify/Collection/missing", ["gid://shopify/Product/6001"]
            )


SIMPLE_QUERY = Operation(type="query", name="testQuery", queries=[Query(name="shop", fields=["name"])])


async def test_graphql_token_expired(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(status_code=401)
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(TokenExpiredException):
            await client.graphql(SIMPLE_QUERY)


async def test_graphql_forbidden(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(status_code=403)
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(ForbiddenException):
            await client.graphql(SIMPLE_QUERY)


async def test_graphql_non_expiring_token_rejected_is_a_token_error(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        status_code=403,
        json={"errors": "Non-expiring access tokens are no longer accepted for the Admin API. See https://shopify.dev"},
    )
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(TokenExpiredException):
            await client.graphql(SIMPLE_QUERY)


async def test_graphql_connect_timeout_reraises_original(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On retry exhaustion the original httpx error must surface, not tenacity.RetryError,
    so callers can still classify it."""

    async def _no_sleep(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    httpx_mock.add_exception(httpx.ConnectTimeout("connect timed out"), is_reusable=True)

    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(httpx.ConnectTimeout):
            await client.graphql(SIMPLE_QUERY)


@pytest.mark.parametrize("status", [520, 521, 522, 523, 524])
def test_cloudflare_origin_errors_are_retriable(status: int) -> None:
    client = ShopifyClient("test-store", "access-token")
    response = httpx.Response(status_code=status, request=httpx.Request("POST", client.base_url))
    with pytest.raises(RetriableException):
        client._check_response_status(response)


async def test_graphql_pagination_max_limit(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    """Test that max_limit truncates results."""
    mock_shopify_api["GetItems"] = {
        "data": {
            "items": {
                "edges": [
                    {"node": {"id": "1"}},
                    {"node": {"id": "2"}},
                    {"node": {"id": "3"}},
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }

    query = Operation(
        type="query",
        name="GetItems",
        queries=[
            Query(
                name="items",
                fields=["id", Field(name="pageInfo", fields=["hasNextPage", "endCursor"])],
            )
        ],
    )

    async with ShopifyClient("test-store", "access-token") as client:
        results = await client.graphql_call_with_pagination(query, max_limit=2)

    assert len(results) == 2
    assert results[0]["id"] == "1"
    assert results[1]["id"] == "2"


async def test_graphql_pagination_with_nodes(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    """Test that pagination handles 'nodes' response format."""
    mock_shopify_api["GetThings"] = {
        "data": {
            "things": {
                "nodes": [
                    {"id": "1", "name": "A"},
                    {"id": "2", "name": "B"},
                ],
            }
        }
    }

    query = Operation(
        type="query",
        name="GetThings",
        queries=[Query(name="things", fields=["id", "name"])],
    )

    async with ShopifyClient("test-store", "access-token") as client:
        results = await client.graphql_call_with_pagination(query)

    assert len(results) == 2
    assert results[0] == {"id": "1", "name": "A"}


async def test_graphql_pagination_nested_entity(mock_shopify_api: dict[str, dict[str, Any]]) -> None:
    """Test pagination when the paginated connection is nested inside another object."""
    mock_shopify_api["GetChannels"] = {
        "data": {
            "shop": {
                "channels": {
                    "edges": [
                        {"node": {"id": "1", "name": "Online"}},
                        {"node": {"id": "2", "name": "POS"}},
                    ],
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                }
            }
        }
    }

    query = Operation(
        type="query",
        name="GetChannels",
        queries=[
            Query(
                name="shop",
                fields=[
                    Field(
                        name="channels",
                        fields=[
                            Field(name="edges", fields=[Field(name="node", fields=["id", "name"])]),
                            Field(name="pageInfo", fields=["hasNextPage", "endCursor"]),
                        ],
                    )
                ],
            )
        ],
    )

    async with ShopifyClient("test-store", "access-token") as client:
        results = await client.graphql_call_with_pagination(query)

    assert len(results) == 2
    assert results[0]["id"] == "1"


async def test_run_shopifyql_access_denied_missing_scope_raises_missing_scope_error(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """Pure scope denial (no mention of customer data) -> MissingScopeError."""
    mock_shopify_api["ShopifyqlQuery"] = {
        "errors": [
            {
                "message": "Access denied for shopifyqlQuery field. Required access: `read_reports` access scope.",
                "extensions": {"code": "ACCESS_DENIED", "requiredAccess": "`read_reports` access scope."},
                "path": ["shopifyqlQuery"],
            }
        ]
    }
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(MissingScopeError) as exc_info:
            await client.run_shopifyql("FROM sales SHOW total_sales SINCE -30d UNTIL today")
    assert exc_info.value.required_scope == "read_reports"


async def test_run_shopifyql_protected_customer_data_raises_shopifyql_unavailable_error(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """Access denial that cites Level 2 / protected customer data -> ShopifyQLUnavailableError.

    The merchant can't fix this by reinstalling — the app itself needs Level 2
    protected customer data access approved via Shopify Partners. Raising
    MissingScopeError here would misdirect callers into showing a reconnect CTA.
    """
    mock_shopify_api["ShopifyqlQuery"] = {
        "errors": [
            {
                "message": (
                    "Access denied for shopifyqlQuery field. Required access: "
                    "`read_reports` access scope. Also: Level 2 access to Customer data "
                    "including name, address, phone, and email fields."
                ),
                "extensions": {"code": "ACCESS_DENIED"},
                "path": ["shopifyqlQuery"],
            }
        ]
    }
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(ShopifyQLUnavailableError):
            await client.run_shopifyql("FROM sales SHOW total_sales SINCE -30d UNTIL today")


async def test_run_shopifyql_other_query_error_propagates(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    """Non-access errors (e.g. bad query syntax) still propagate as QueryError."""
    mock_shopify_api["ShopifyqlQuery"] = {
        "errors": [{"message": "Something unrelated went wrong.", "extensions": {"code": "INTERNAL"}}]
    }
    async with ShopifyClient("test-store", "access-token") as client:
        with pytest.raises(QueryError):
            await client.run_shopifyql("FROM sales SHOW total_sales SINCE -30d UNTIL today")


async def test_cancel_bulk_operation_returns_true_on_success(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    mock_shopify_api["bulkOperationCancel"] = {
        "data": {
            "bulkOperationCancel": {
                "bulkOperation": {"id": "gid://shopify/BulkOperation/1", "status": "CANCELING"},
                "userErrors": [],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        ok = await client.cancel_bulk_operation("gid://shopify/BulkOperation/1")

    assert ok is True


async def test_cancel_bulk_operation_returns_false_on_user_errors(
    mock_shopify_api: dict[str, dict[str, Any]],
) -> None:
    mock_shopify_api["bulkOperationCancel"] = {
        "data": {
            "bulkOperationCancel": {
                "bulkOperation": None,
                "userErrors": [{"field": ["id"], "message": "Bulk operation not found"}],
            }
        }
    }

    async with ShopifyClient("test-store", "access-token") as client:
        ok = await client.cancel_bulk_operation("gid://shopify/BulkOperation/missing")

    assert ok is False


async def test_tags_bulk_add_returns_job_id_when_wait_false(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["recentBulkOperations"] = _running_bulk_ops(0)
    mock_shopify_api["stagedUploadsCreate"] = json_fixture("staged_upload_create.json")
    httpx_mock.add_response(method="POST", url="https://upload.com/", json={})
    mock_shopify_api["bulkOperationRunMutation"] = json_fixture("bulk_operation_run_mutation.json")

    async with ShopifyClient("test-store", "access-token") as client:
        job_id = await client.tags_bulk_add(
            [{"id": "gid://shopify/Product/1", "tags": ["x"]}],
            wait=False,
        )

    assert job_id == BulkOperation("gid://shopify/BulkOperation/1")


def test_shopify_admin_client_error_is_base_for_custom_exceptions() -> None:
    from shopify_admin_client.exceptions import (
        BulkQueryInProgress,
        CollectionReorderUserError,
        ForbiddenException,
        InternalServerErrorException,
        InvalidRequest,
        MissingScopeError,
        QueryError,
        RetriableException,
        ShopifyClientError,
        ShopifyQLUnavailableError,
        ShopifyTimeoutException,
        ShopUnavailableException,
        ThrottledException,
        TokenExpiredException,
    )

    direct_subclasses = (
        QueryError,
        RetriableException,
        BulkQueryInProgress,
        ShopUnavailableException,
        TokenExpiredException,
        ForbiddenException,
        MissingScopeError,
        ShopifyQLUnavailableError,
        InvalidRequest,
        CollectionReorderUserError,
    )
    for cls in direct_subclasses:
        assert issubclass(cls, ShopifyClientError), f"{cls.__name__} must inherit from ShopifyClientError"

    # Transitive — these inherit via RetriableException
    transitive_subclasses = (ThrottledException, InternalServerErrorException, ShopifyTimeoutException)
    for cls in transitive_subclasses:
        assert issubclass(cls, ShopifyClientError), (
            f"{cls.__name__} must inherit (transitively) from ShopifyClientError"
        )


def _sent_metafields(httpx_mock: HTTPXMock, operation_name: str) -> list[dict[str, Any]]:
    for request in httpx_mock.get_requests():
        body = json.loads(request.content)
        if operation_name in body.get("query", ""):
            return list(body["variables"]["metafields"])
    raise AssertionError(f"no request for {operation_name}")


async def test_set_metafields_omits_unset_compare_digest(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["SetMetafields"] = {
        "data": {"metafieldsSet": {"metafields": [{"key": "k", "value": "v"}], "userErrors": []}}
    }
    async with ShopifyClient("test-store", "access-token") as client:
        await client.set_metafields(
            [MetafieldInput(namespace="my_app", ownerId="gid://shopify/Product/1", key="k", value="v")]
        )

    sent = _sent_metafields(httpx_mock, "SetMetafields")
    assert "compareDigest" not in sent[0]


async def test_compare_and_set_sends_null_only_when_explicit(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["CompareAndSetMetafields"] = {
        "data": {"metafieldsSet": {"metafields": [{"key": "claimed_by", "compareDigest": "d1"}], "userErrors": []}}
    }
    claim = MetafieldInput(
        namespace="my_app", ownerId="gid://shopify/Product/1", key="claimed_by", value="42", compareDigest=None
    )
    state = MetafieldInput(
        namespace="my_app", ownerId="gid://shopify/Product/1", key="claim_state", value="{}", type="json"
    )
    async with ShopifyClient("test-store", "access-token") as client:
        payload = await client.compare_and_set_metafields([claim, state])

    sent = _sent_metafields(httpx_mock, "CompareAndSetMetafields")
    by_key = {m["key"]: m for m in sent}
    assert "compareDigest" in by_key["claimed_by"] and by_key["claimed_by"]["compareDigest"] is None
    assert "compareDigest" not in by_key["claim_state"]
    assert (payload["metafields"] or [])[0]["compareDigest"] == "d1"


async def test_compare_and_set_surfaces_stale_object_without_raising(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["CompareAndSetMetafields"] = {
        "data": {
            "metafieldsSet": {
                "metafields": [],
                "userErrors": [{"field": ["metafields", "0"], "message": "stale", "code": "STALE_OBJECT"}],
            }
        }
    }
    claim = MetafieldInput(
        namespace="my_app", ownerId="gid://shopify/Product/1", key="claimed_by", value="42", compareDigest=None
    )
    async with ShopifyClient("test-store", "access-token") as client:
        payload = await client.compare_and_set_metafields([claim])

    assert payload["userErrors"][0]["code"] == "STALE_OBJECT"


async def test_compare_and_set_dual_write_rolls_back_both_on_stale(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    # Contract verified live on main-qa-store (3x): when claimed_by's compareDigest
    # is stale, metafieldsSet rolls back the WHOLE call — neither metafield is written
    # (empty `metafields`, one STALE_OBJECT). Callers rely on this so a lost claim cannot
    # leave an orphan claim_state.
    mock_shopify_api["CompareAndSetMetafields"] = {
        "data": {
            "metafieldsSet": {
                "metafields": [],
                "userErrors": [{"field": ["metafields", "0"], "message": "stale", "code": "STALE_OBJECT"}],
            }
        }
    }
    active = MetafieldInput(
        namespace="my_app", ownerId="gid://shopify/Product/1", key="claimed_by", value="42", compareDigest="stale"
    )
    state = MetafieldInput(
        namespace="my_app", ownerId="gid://shopify/Product/1", key="claim_state", value="{}", type="json"
    )
    async with ShopifyClient("test-store", "access-token") as client:
        payload = await client.compare_and_set_metafields([active, state])

    assert payload["userErrors"][0]["code"] == "STALE_OBJECT"
    assert payload["metafields"] == []


@pytest.mark.parametrize("user_errors", [[], [{"message": "boom"}]])
async def test_delete_metafields(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]], user_errors: list[dict[str, Any]]
) -> None:
    deleted_rows = (
        [] if user_errors else [{"ownerId": "gid://shopify/Product/1", "namespace": "my_app", "key": "claimed_by"}]
    )
    mock_shopify_api["DeleteMetafields"] = {
        "data": {"metafieldsDelete": {"deletedMetafields": deleted_rows, "userErrors": user_errors}}
    }
    identifiers = [MetafieldIdentifierInput(namespace="my_app", ownerId="gid://shopify/Product/1", key="claimed_by")]
    async with ShopifyClient("test-store", "access-token") as client:
        if user_errors:
            with pytest.raises(ValueError, match="Error deleting metafields"):
                await client.delete_metafields(identifiers)
        else:
            deleted = await client.delete_metafields(identifiers)
            assert deleted[0]["key"] == "claimed_by"


async def test_delete_metafields_filters_null_for_missing(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    # Shopify returns a null entry for an identifier whose metafield was already gone
    # (idempotent delete). It must not leak into the list[dict] return.
    mock_shopify_api["DeleteMetafields"] = {
        "data": {
            "metafieldsDelete": {
                "deletedMetafields": [
                    {"ownerId": "gid://shopify/Product/1", "namespace": "my_app", "key": "claimed_by"},
                    None,
                ],
                "userErrors": [],
            }
        }
    }
    identifiers = [
        MetafieldIdentifierInput(namespace="my_app", ownerId="gid://shopify/Product/1", key="claimed_by"),
        MetafieldIdentifierInput(namespace="my_app", ownerId="gid://shopify/Product/1", key="claim_state"),
    ]
    async with ShopifyClient("test-store", "access-token") as client:
        deleted = await client.delete_metafields(identifiers)

    assert deleted == [{"ownerId": "gid://shopify/Product/1", "namespace": "my_app", "key": "claimed_by"}]


async def test_find_products_by_metafield_paginated(
    httpx_mock: HTTPXMock, mock_shopify_api: dict[str, dict[str, Any]]
) -> None:
    mock_shopify_api["ProductsPaginated"] = {
        "data": {
            "products": {
                "edges": [
                    {"node": {"id": "gid://shopify/Product/1", "metafield": {"value": '{"status": "applied"}'}}},
                    {"node": {"id": "gid://shopify/Product/2", "metafield": None}},
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }
    async with ShopifyClient("test-store", "access-token") as client:
        rows = await client.find_products_by_metafield(
            query="metafields.my_app.claimed_by:'42'", namespace="my_app", key="claim_state"
        )

    assert rows == [
        {"id": "gid://shopify/Product/1", "value": '{"status": "applied"}'},
        {"id": "gid://shopify/Product/2", "value": None},
    ]
    request_body = json.loads(httpx_mock.get_requests()[-1].content)
    expected_query = """
        query ProductsPaginated($cursor: String $query: String) {
            products(first: 250 after: $cursor query: $query) {
                nodes {
                        id
                        metafield(namespace: "my_app" key: "claim_state") {
                            value
                        }
                    }
                pageInfo {
                    hasNextPage
                    endCursor
                }
            }
        }
    """
    assert format_query(request_body["query"]) == format_query(expected_query)


def test_shopify_proxy_only_applies_to_shopify_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)

    assert not ShopifyClient("test-store", "access-token").session._mounts

    monkeypatch.setenv("SHOPIFY_PROXY", "http://127.0.0.1:3128")
    proxied = ShopifyClient("test-store", "access-token").session
    assert [pattern.pattern for pattern in proxied._mounts] == ["all://"]


async def test_reorder_throttles_have_bounded_retries(httpx_mock: HTTPXMock, no_retry_wait: None) -> None:
    httpx_mock.add_response(status_code=429, is_reusable=True)
    async with ShopifyClient("test", "token") as client:
        with pytest.raises(ThrottledException):
            await client.reorder_products_in_collection("gid://shopify/Collection/1", REORDER_MOVES)
    assert len(httpx_mock.get_requests()) == 7

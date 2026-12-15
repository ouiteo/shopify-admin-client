"""Changing what is in a collection, through its sources."""

import json
from typing import Any

import pytest
from pytest_httpx import HTTPXMock

from shopify_admin_client import ShopifyClient
from shopify_admin_client.exceptions import UserError

HAND_PICKED = {"id": "picked", "shareable": False, "targetType": "PRODUCTS", "inclusion": {"conditions": []}}
CONDITIONS = {**HAND_PICKED, "id": "conditions", "inclusion": {"conditions": [{"id": "1"}]}}
SHARED = {**HAND_PICKED, "id": "shared", "shareable": True}
VARIANTS = {**HAND_PICKED, "id": "variants", "targetType": "VARIANTS"}
SUB_COLLECTIONS = {"id": "sub"}


@pytest.fixture
def client() -> ShopifyClient:
    return ShopifyClient("shop", "token")


def sources(httpx_mock: HTTPXMock, *found: dict[str, Any]) -> None:
    httpx_mock.add_response(json={"data": {"collection": {"id": "c", "sources": found}}})


def updated(httpx_mock: HTTPXMock, *found: dict[str, Any], job: str | None = None, error: str | None = None) -> None:
    payload = {
        "collection": {"id": "c", "sources": found},
        "job": {"id": job} if job else None,
        "userErrors": [{"field": None, "message": error}] if error else [],
    }
    httpx_mock.add_response(json={"data": {"collectionUpdate": payload}})


def changes(httpx_mock: HTTPXMock) -> list[dict[str, Any]]:
    sent = [json.loads(request.content)["variables"] for request in httpx_mock.get_requests()]
    return [variables["collection"] for variables in sent if "collection" in variables]


def picks(*product_ids: str) -> list[dict[str, str]]:
    return [{"productId": product_id} for product_id in product_ids]


async def test_products_are_added_to_the_hand_picked_source(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    sources(httpx_mock, SUB_COLLECTIONS, SHARED, VARIANTS, CONDITIONS, HAND_PICKED)
    updated(httpx_mock, HAND_PICKED, job="job")
    assert await client.add_products_to_collection("c", ["1", "2"]) == [{"id": "job"}]
    condition = {"id": "picked", "inclusion": {"selectionsToAdd": picks("1", "2")}}
    assert changes(httpx_mock) == [{"id": "c", "sourcesToUpdate": [{"condition": condition}]}]


async def test_a_source_is_created_then_reused_for_later_batches(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    products = [str(number) for number in range(251)]
    sources(httpx_mock, SHARED, CONDITIONS)
    updated(httpx_mock, SHARED, CONDITIONS, HAND_PICKED)
    updated(httpx_mock, SHARED, CONDITIONS, HAND_PICKED)
    assert await client.add_products_to_collection("c", products) == []

    create, update = changes(httpx_mock)
    assert create["sourcesToCreate"][0]["source"]["inclusion"] == {"selections": picks(*products[:250])}
    assert update["sourcesToUpdate"][0]["condition"] == {"id": "picked", "inclusion": {"selectionsToAdd": picks("250")}}


async def test_products_are_removed_from_every_source_of_its_own(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    sources(httpx_mock, SUB_COLLECTIONS, SHARED, CONDITIONS, HAND_PICKED)
    updated(httpx_mock, job="job")
    updated(httpx_mock)
    assert await client.remove_products_from_collection("c", ["1"]) == [{"id": "job"}]
    assert [change["sourcesToUpdate"][0]["condition"] for change in changes(httpx_mock)] == [
        {"id": source, "inclusion": {"selectionsToRemove": picks("1")}} for source in ("conditions", "picked")
    ]


def picked(httpx_mock: HTTPXMock, *product_ids: str, more: bool = False) -> None:
    nodes = [{"product": {"id": product_id}} for product_id in product_ids]
    selections = {"nodes": nodes, "pageInfo": {"hasNextPage": more}}
    httpx_mock.add_response(json={"data": {"node": {"inclusion": {"selections": selections}}}})


async def test_a_source_is_deleted_instead_of_emptied(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    sources(httpx_mock, HAND_PICKED)
    updated(httpx_mock, error="A source must have at least one product")
    picked(httpx_mock, "1", "2")
    updated(httpx_mock, job="job")
    # The second batch has no source left to change.
    products = [str(number) for number in range(251)]
    assert await client.remove_products_from_collection("c", products) == [{"id": "job"}]
    assert changes(httpx_mock)[1:] == [{"id": "c", "sourcesToDelete": ["picked"]}]


@pytest.mark.parametrize(("found", "more"), [(["1", "2"], False), (["1"], True)])
async def test_a_source_with_other_products_is_kept(
    httpx_mock: HTTPXMock, client: ShopifyClient, found: list[str], more: bool
) -> None:
    sources(httpx_mock, HAND_PICKED)
    updated(httpx_mock, error="Not allowed")
    picked(httpx_mock, *found, more=more)
    with pytest.raises(UserError, match="Not allowed"):
        await client.remove_products_from_collection("c", ["1"])
    assert len(changes(httpx_mock)) == 1


async def test_a_source_with_conditions_is_never_deleted(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    sources(httpx_mock, CONDITIONS)
    updated(httpx_mock, error="Not allowed")
    with pytest.raises(UserError, match="Not allowed"):
        await client.remove_products_from_collection("c", ["1"])
    assert len(changes(httpx_mock)) == 1


async def test_refused_changes_raise(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    sources(httpx_mock, HAND_PICKED)
    updated(httpx_mock, error="Product not found")
    with pytest.raises(UserError, match="Product not found"):
        await client.add_products_to_collection("c", ["1"])


async def test_missing_collection_raises(httpx_mock: HTTPXMock, client: ShopifyClient) -> None:
    httpx_mock.add_response(json={"data": {"collection": None}})
    with pytest.raises(ValueError, match="no collection"):
        await client.remove_products_from_collection("c", ["1"])

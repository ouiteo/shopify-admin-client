import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pytest_httpx import HTTPXMock

from shopify_admin_client import ShopifyClient

URL = "https://shop.myshopify.com/admin/api/2026-10/graphql.json"


class FakeShopify:
    """Stands in for Shopify over HTTP. It gives its answers in order, and keeps what it was sent."""

    def __init__(self, httpx_mock: HTTPXMock) -> None:
        self.http = httpx_mock

    def data(self, **data: Any) -> None:
        self.http.add_response(url=URL, json={"data": data})

    def mutation(self, name: str, *user_errors: dict[str, Any], **payload: Any) -> None:
        self.data(**{name: {**payload, "userErrors": list(user_errors)}})

    def errors(self, *codes: str, data: Any = None, **extensions: Any) -> None:
        errors = [{"message": f"it was {code}", "extensions": {"code": code}} for code in codes]
        self.http.add_response(url=URL, json={"data": data, "errors": errors, "extensions": extensions})

    def status(self, status: int, text: str = "", **headers: str) -> None:
        self.http.add_response(url=URL, status_code=status, text=text, headers=headers)

    def fails(self, error: type[httpx.TransportError]) -> None:
        self.http.add_exception(error("the network"), url=URL)

    def bulk(self, name: str = "node", **state: Any) -> None:
        """A bulk operation, as polling finds it or, given a mutation's name, as submitting returns it."""
        node = {
            "id": "gid://shopify/BulkOperation/1",
            "type": "QUERY",
            "status": "COMPLETED",
            "errorCode": None,
            "objectCount": "1",
            "url": None,
            "partialDataUrl": None,
            "completedAt": None,
            **state,
        }
        if name == "node":
            self.data(node=node)
        else:
            self.mutation(name, bulkOperation=node)

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.http.get_requests(url=URL)]

    @property
    def sent(self) -> list[tuple[str, dict[str, Any]]]:
        """The name and variables of each operation, in order."""
        found = []
        for body in self.bodies:
            name = re.match(r"(?:query|mutation)\s+(\w+)", body["query"])
            found.append((name[1] if name else "", body["variables"]))
        return found


@pytest.fixture
def shopify(httpx_mock: HTTPXMock) -> FakeShopify:
    return FakeShopify(httpx_mock)


@pytest.fixture
async def client() -> AsyncIterator[ShopifyClient]:
    async with ShopifyClient("shop", "token") as client:
        yield client


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The waits asked for, none of which happen."""
    asked: list[float] = []
    sleep = asyncio.sleep

    async def skip(seconds: float) -> None:
        asked.append(seconds)
        await sleep(0)

    monkeypatch.setattr(asyncio, "sleep", skip)
    return asked

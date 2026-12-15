import asyncio
import random
import re
from collections.abc import Awaitable, Callable, Generator
from typing import Any, TypeVar

import httpx

from .exceptions import InvalidRequestError, RetryableError

T = TypeVar("T")

_SHOP_DOMAIN_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*\.myshopify\.com")

# However long Shopify asks us to wait, longer than this is for the caller to decide.
MAX_WAIT = 60.0


def normalize_shop_domain(shop: str) -> str:
    """The shop's host, such as ``my-shop.myshopify.com``, from that or just ``my-shop``.

    Raises unless the result is a single label under myshopify.com, so that a URL built from it can't
    point anywhere else.
    """
    shop = shop.strip().lower()
    if not shop.endswith(".myshopify.com"):
        shop = f"{shop}.myshopify.com"
    if not _SHOP_DOMAIN_PATTERN.fullmatch(shop):
        raise InvalidRequestError("Invalid shop domain")
    return shop


def retry_wait(attempt: int, error: Exception) -> float:
    """Seconds to wait before trying again. ``attempt`` counts from 0.

    Part of it is random, so that clients throttled together don't all come back together.
    """
    backoff = min(MAX_WAIT, 2.0**attempt)
    known = error.retry_after if isinstance(error, RetryableError) else None
    if known is not None:
        return known + random.uniform(0, backoff)
    return random.uniform(backoff / 2, backoff)


def retry_after(response: httpx.Response) -> float | None:
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (KeyError, ValueError):  # it can also be a date
        return None


def batches(items: list[Any], size: int) -> Generator[list[Any], None, None]:
    return (items[start : start + size] for start in range(0, len(items), size))


def find_connection(data: Any) -> dict[str, Any] | None:
    """The outermost connection in a response: the first object holding ``edges`` or ``nodes``."""
    level = [data]
    while level:
        for value in level:
            if isinstance(value, dict) and ("edges" in value or isinstance(value.get("nodes"), list)):
                return value
        level = [child for value in level if isinstance(value, dict) for child in value.values()]
    return None


async def retrying(call: Callable[[], Awaitable[T]], retries: int) -> T:
    """Make a request that can safely be repeated, until it works or the retries run out."""
    attempt = 0
    while True:
        try:
            return await call()
        except (RetryableError, httpx.TransportError) as error:
            if attempt >= retries:
                raise
            await asyncio.sleep(retry_wait(attempt, error))
            attempt += 1


def user_errors(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """A mutation's errors, including any of another name such as ``mediaUserErrors``."""
    return [error for key, found in payload.items() if key.lower().endswith("usererrors") for error in found or []]

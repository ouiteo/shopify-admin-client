"""Count products in many stores at once. Shopify limits each store separately, so they don't slow each other down.

TOKENS='{"shop-one": "shpat_...", "shop-two": "shpat_..."}' python examples/many_shops.py
"""

import asyncio
import json
import os

import httpx

from shopify_admin_client import ShopifyClient, ShopifyClientError
from shopify_admin_client.types import ShopifyEntityCounts

AT_ONCE = asyncio.Semaphore(10)


async def count_products(shop: str, token: str) -> int:
    async with AT_ONCE, ShopifyClient(shop, token) as client:
        return await client.get_entity_count(ShopifyEntityCounts.productsCount)


async def main() -> None:
    tokens: dict[str, str] = json.loads(os.environ["TOKENS"])
    counts = await asyncio.gather(*[count_products(*item) for item in tokens.items()], return_exceptions=True)
    for shop, count in zip(tokens, counts, strict=True):
        if isinstance(count, ShopifyClientError | httpx.HTTPError):
            print(f"{shop}: failed, {count}")
        elif isinstance(count, BaseException):
            raise count
        else:
            print(f"{shop}: {count}")


if __name__ == "__main__":
    asyncio.run(main())

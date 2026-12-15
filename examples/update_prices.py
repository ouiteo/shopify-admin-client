"""Put 10% on the price of every product with a tag, and report what Shopify refused.

This changes real prices, so try it on a development store.

SHOP=my-shop TOKEN=shpat_... python examples/update_prices.py my-tag
"""

import asyncio
import os
import sys
from decimal import Decimal

from shopify_admin_client import Argument, Field, ShopifyClient
from shopify_admin_client.types import ProductVariantsRow

# Products with more variants than this would need fetch_bulk.
VARIANTS = Field(
    name="variants",
    arguments=[Argument(name="first", value=100)],
    fields=[Field(name="nodes", fields=["id", "price"])],
)


def raised(price: str) -> str:
    return str((Decimal(price) * Decimal("1.1")).quantize(Decimal("0.01")))


async def main(tag: str) -> None:
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        products = await client.fetch("products", ["id", VARIANTS], query=f"tag:'{tag}'", page_size=10)
        if not products:
            print("No products have that tag")
            return

        rows: list[ProductVariantsRow] = [
            {
                "productId": product["id"],
                "variants": [{"id": v["id"], "price": raised(v["price"])} for v in product["variants"]["nodes"]],
            }
            for product in products
        ]
        operation = await client.product_variants_bulk_update(rows)

        # An operation can complete although some of its rows were refused.
        for result in await client.bulk_mutation_results(operation):
            if not result["success"]:
                print(rows[result["line_number"]]["productId"], result["errors"])


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))

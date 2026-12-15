"""Export every variant to a CSV file, through one bulk operation.

SHOP=my-shop TOKEN=shpat_... python examples/export_products.py
"""

import asyncio
import csv
import os

from shopify_admin_client import ShopifyClient, edges

VARIANT = ["id", "sku", "price", "inventoryQuantity"]


async def main() -> None:
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        products = await client.fetch_bulk(
            "products",
            ["id", "title", edges("variants", VARIANT)],
            query="status:active",
            children={"ProductVariant": "variants"},
        )

    with open("variants.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["product", *VARIANT])
        for product in products:
            for variant in product.get("variants", []):
                writer.writerow([product["title"], *(variant[name] for name in VARIANT)])
    print(f"Wrote the variants of {len(products)} products")


if __name__ == "__main__":
    asyncio.run(main())

"""Export every variant to a CSV file, through one bulk operation.

SHOP=my-shop TOKEN=shpat_... python examples/export_products.py
"""

import asyncio
import csv
import os

from shopify_admin_client import Field, ShopifyClient
from shopify_admin_client.utils import wrap_edges

VARIANT = ["id", "sku", "price", "inventoryQuantity"]


async def main() -> None:
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        rows = await client.fetch_bulk(
            "products", ["id", "title", Field(name="variants", fields=wrap_edges([*VARIANT]))], query="status:active"
        )

    # Products and variants arrive in one list. A variant names its product in __parentId.
    titles = {row["id"]: row["title"] for row in rows if "__parentId" not in row}
    variants = [row for row in rows if "__parentId" in row]
    with open("variants.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["product", *VARIANT])
        writer.writerows([titles[row["__parentId"]], *(row[name] for name in VARIANT)] for row in variants)
    print(f"Wrote {len(variants)} variants")


if __name__ == "__main__":
    asyncio.run(main())

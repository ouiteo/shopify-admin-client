"""Print the last 30 days' best sellers with ShopifyQL. Needs the read_reports scope.

SHOP=my-shop TOKEN=shpat_... python examples/sales_report.py
"""

import asyncio
import os

from shopify_admin_client import ShopifyClient, shopifyql
from shopify_admin_client.exceptions import MissingScopeError


async def main() -> None:
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        try:
            report = await client.run_shopifyql(shopifyql.top_products_query(days=30, limit=10))
        except MissingScopeError as error:
            print(f"Give the app the {error.required_scope} scope first")
            return
    for row in report["rows"]:
        print(f"{row['total_sales']:>12}  {row['product_title']}")


if __name__ == "__main__":
    asyncio.run(main())

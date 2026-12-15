"""Print the last 30 days' best sellers with ShopifyQL. Needs the read_reports scope.

SHOP=my-shop TOKEN=shpat_... python examples/sales_report.py
"""

import asyncio
import os

from shopify_admin_client import AccessDeniedError, ShopifyClient, shopifyql


async def main() -> None:
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        try:
            report = await client.run_shopifyql(shopifyql.top_products_query(days=30, limit=10))
        except AccessDeniedError as error:
            print(f"The app needs more access: {error}")
            return
    for row in report["rows"]:
        print(f"{row['total_sales']:>12}  {row['product_title']}")


if __name__ == "__main__":
    asyncio.run(main())

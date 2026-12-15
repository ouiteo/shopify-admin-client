"""Add an image from your computer to a product. Needs the write_products scope.

SHOP=my-shop TOKEN=shpat_... python examples/upload_image.py gid://shopify/Product/1 photo.png
"""

import asyncio
import mimetypes
import os
import sys
from pathlib import Path

from shopify_admin_client import ShopifyClient

ADD_MEDIA = """
mutation AddMedia($product: ProductUpdateInput!, $media: [CreateMediaInput!]) {
  productUpdate(product: $product, media: $media) {
    product { id }
    userErrors { field message }
  }
}
"""


async def main(product_id: str, path: Path) -> None:
    mime_type = mimetypes.guess_type(path)[0] or "image/jpeg"
    async with ShopifyClient(os.environ["SHOP"], os.environ["TOKEN"]) as client:
        upload = await client.staged_upload("IMAGE", path.name, path.read_bytes(), mime_type)
        media = [{"originalSource": upload.resource_url, "mediaContentType": "IMAGE", "alt": path.stem}]
        await client.mutate(ADD_MEDIA, {"product": {"id": product_id}, "media": media})
    print("Added. Shopify processes it in the background")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2])))

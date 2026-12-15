"""Subscribe to a webhook, and check that the calls you receive are from Shopify."""

import json
from typing import Any

from shopify_admin_client import ShopifyClient
from shopify_admin_client.types import ShopifyWebhookTopic
from shopify_admin_client.utils import verify_webhook_hmac

CLIENT_SECRET = "your-client-secret"


async def subscribe(client: ShopifyClient) -> None:
    await client.subscribe_to_topic(
        ShopifyWebhookTopic.PRODUCTS_UPDATE,
        # An EventBridge ARN or a pubsub:// address works here too.
        {"uri": "https://app.example.com/webhooks", "includeFields": ["id", "title"]},
    )


def receive(body: bytes, hmac_header: str) -> dict[str, Any]:
    """Pass the raw body and the X-Shopify-Hmac-Sha256 header. Parsing the body first breaks the signature."""
    if not verify_webhook_hmac(body, hmac_header, CLIENT_SECRET):
        raise PermissionError("Not from Shopify")
    payload: dict[str, Any] = json.loads(body)
    return payload

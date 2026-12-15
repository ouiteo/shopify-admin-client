"""Subscribe to webhooks, check that they're from Shopify, and pick up a bulk operation when it finishes."""

import json

from shopify_admin_client import InvalidRequestError, ShopifyClient, ShopifyWebhookTopic, auth, queries

CLIENT_SECRET = "your-client-secret"


async def subscribe(client: ShopifyClient) -> None:
    # An EventBridge ARN or a pubsub:// address works here too.
    await client.subscribe_to_topic(
        ShopifyWebhookTopic.BULK_OPERATIONS_FINISH, {"uri": "https://app.example.com/webhooks"}
    )


async def start_export(client: ShopifyClient) -> str:
    """Start an export without waiting for it. Keep the ID, to recognise it later."""
    operation = await client.run_bulk_operation_query(
        queries.bulk("orders", ["id", "name"], query="created_at:>2026-01-01"), wait=False
    )
    return operation.id


async def receive(client: ShopifyClient, body: bytes, hmac_header: str) -> None:
    """Handle BULK_OPERATIONS_FINISH, given the raw body and the X-Shopify-Hmac-Sha256 header.

    Parsing the body before checking it breaks the signature. Shopify wants an answer within five seconds and can
    send the same webhook twice, so a real app would put this on a queue.
    """
    if not auth.verify_webhook(body, hmac_header, CLIENT_SECRET):
        raise InvalidRequestError("Not from Shopify")
    operation = await client.get_bulk_operation(json.loads(body)["admin_graphql_api_id"])
    if operation is None or operation.status != "COMPLETED":
        print(f"The export failed: {operation}")
        return
    async for order in client.bulk_results(operation):
        print(order["name"])

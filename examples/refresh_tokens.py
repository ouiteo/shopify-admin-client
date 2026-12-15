"""Keep using a store after its access token expires."""

from shopify_admin_client import ShopifyClient
from shopify_admin_client.types import AccessTokenResponse

CLIENT_ID = "your-client-id"
CLIENT_SECRET = "your-client-secret"

# Stands in for your database.
TOKENS: dict[str, AccessTokenResponse] = {}


def client_for(shop: str) -> ShopifyClient:
    async def refresh() -> str:
        # Each refresh token works once. If several processes share a store, hold a lock around this.
        tokens = await ShopifyClient.refresh_access_token(shop, TOKENS[shop]["refresh_token"], CLIENT_ID, CLIENT_SECRET)
        TOKENS[shop] = tokens
        return tokens["access_token"]

    return ShopifyClient(shop, TOKENS[shop]["access_token"], token_refresh_callback=refresh)

"""Install an app on a store. Call these from the routes of whichever web framework you use."""

import secrets

from shopify_admin_client import ShopifyClient
from shopify_admin_client.types import AccessTokenResponse
from shopify_admin_client.utils import verify_shopify_callback_params, verify_shopify_install_params

CLIENT_ID = "your-client-id"
CLIENT_SECRET = "your-client-secret"
SCOPES = ["read_products", "write_products"]


def install(query_params: dict[str, str]) -> tuple[str, str]:
    """Your app's URL. Returns where to redirect to, and a state to keep in the visitor's session."""
    verify_shopify_install_params(query_params, CLIENT_SECRET)
    state = secrets.token_urlsafe()
    url = ShopifyClient.generate_redirect_url(
        CLIENT_ID, SCOPES, query_params["shop"], state, "https://app.example.com/callback"
    )
    return url, state


async def callback(query_params: dict[str, str], expected_state: str) -> AccessTokenResponse:
    """Your redirect URL. Returns the store's tokens, to keep somewhere safe."""
    verify_shopify_callback_params(query_params, CLIENT_SECRET)
    if not secrets.compare_digest(query_params["state"], expected_state):
        raise PermissionError("This callback doesn't belong to this visitor")
    return await ShopifyClient.exchange_code(query_params["shop"], query_params["code"], CLIENT_ID, CLIENT_SECRET)

"""Install an app that isn't embedded. Call these from the routes of whichever web framework you use."""

import secrets

from shopify_admin_client import InvalidRequestError, Token, auth

CLIENT_ID = "your-client-id"
CLIENT_SECRET = "your-client-secret"
SCOPES = ["read_orders", "write_products"]


def install(query_params: dict[str, str]) -> tuple[str, str]:
    """Your app's URL. Returns where to redirect to, and a state to keep in the visitor's session."""
    shop = auth.verify_install(query_params, CLIENT_SECRET)
    state = secrets.token_urlsafe()
    return auth.authorize_url(shop, CLIENT_ID, SCOPES, "https://app.example.com/callback", state), state


async def callback(query_params: dict[str, str], state: str) -> tuple[str, Token]:
    """Your redirect URL, with the state from the visitor's session. Returns the store and its token to keep."""
    shop = auth.verify_callback(query_params, CLIENT_SECRET, state=state)
    token = await auth.exchange_code(shop, query_params["code"], CLIENT_ID, CLIENT_SECRET)
    if missing := auth.missing_scopes(SCOPES, token.scope):
        raise InvalidRequestError(f"{shop} didn't grant {', '.join(sorted(missing))}")
    return shop, token

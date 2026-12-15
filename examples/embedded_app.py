"""Serve an embedded app's requests. Call this from the routes of whichever web framework you use."""

from typing import Any

from shopify_admin_client import ShopifyClient, Token, auth

CLIENT_ID = "your-client-id"
CLIENT_SECRET = "your-client-secret"

# Stands in for your database.
TOKENS: dict[str, Token] = {}


async def shop_details(authorization_header: str) -> dict[str, Any]:
    """App Bridge sends "Authorization: Bearer <session token>" with every request.

    Answer ``InvalidRequestError`` with a 401 and an ``X-Shopify-Retry-Invalid-Session-Request: 1`` header, and App
    Bridge tries again with a new session token.
    """
    session_token = authorization_header.removeprefix("Bearer ")
    session = auth.verify_session_token(session_token, CLIENT_ID, CLIENT_SECRET)
    token = TOKENS.get(session.shop)
    if token is None or token.expires_within():
        token = await auth.exchange_session_token(session.shop, session_token, CLIENT_ID, CLIENT_SECRET)
        TOKENS[session.shop] = token
    async with ShopifyClient(session.shop, token.access_token) as client:
        return await client.get_shop()

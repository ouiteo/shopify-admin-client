"""Keep using a store after its access token expires, with several processes sharing its tokens."""

import asyncio
from collections import defaultdict

from shopify_admin_client import ShopifyClient, Token, TokenGrantError, auth

CLIENT_ID = "your-client-id"
CLIENT_SECRET = "your-client-secret"

# These stand in for your database. The lock has to be one that every process shares, such as SELECT ... FOR UPDATE.
TOKENS: dict[str, Token] = {}
LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def client_for(shop: str) -> ShopifyClient:
    async def refresh(rejected: str) -> str:
        async with LOCKS[shop]:
            token = TOKENS[shop]
            if token.access_token != rejected:
                return token.access_token  # another process got here first
            if token.refresh_token is None:
                raise RuntimeError(f"{shop} has to authorize the app again")
            try:
                token = await auth.refresh_access_token(shop, token.refresh_token, CLIENT_ID, CLIENT_SECRET)
            except TokenGrantError as error:
                if error.needs_authorization:
                    del TOKENS[shop]
                raise
            TOKENS[shop] = token
            return token.access_token

    return ShopifyClient(shop, TOKENS[shop].access_token, token_refresh_callback=refresh)

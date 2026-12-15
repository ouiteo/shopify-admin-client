"""Getting, refreshing and checking tokens, and checking that requests come from Shopify.

An embedded app swaps the session token from App Bridge for an access token, with ``verify_session_token``
and ``exchange_session_token``. An app that isn't embedded sends the merchant through ``authorize_url``, then
uses ``exchange_code``. An app for stores in your own organization can use ``client_credentials``.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Self
from urllib.parse import urlencode, urlsplit

import httpx

from ._utils import normalize_shop_domain, retry_after, retry_wait
from .exceptions import (
    InvalidRequestError,
    ResponseError,
    RetryableError,
    ServerError,
    ThrottledError,
    TokenGrantError,
)

TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ID_TOKEN = "urn:ietf:params:oauth:token-type:id_token"
ACCESS_TOKEN_TYPES = {
    "offline": "urn:shopify:params:oauth:token-type:offline-access-token",
    "online": "urn:shopify:params:oauth:token-type:online-access-token",
}
_OAUTH_ERROR = re.compile(r"Oauth error\s+([\w-]+)\s*:\s*([^<\r\n]+)", re.IGNORECASE)
_GRANT_ATTEMPTS = 4


@dataclass(frozen=True)
class Token:
    """An access token. Its secrets are left out of its ``repr``.

    ``expires_at`` is None for a token that doesn't expire. An online token has the user it acts for in
    ``associated_user``.
    """

    access_token: str = field(repr=False)
    scope: str = ""
    expires_at: datetime | None = None
    refresh_token: str | None = field(default=None, repr=False)
    refresh_token_expires_at: datetime | None = None
    associated_user: dict[str, Any] | None = field(default=None, repr=False)

    @classmethod
    def from_response(cls, body: Mapping[str, Any], *, now: datetime | None = None) -> Self:
        """Read Shopify's answer, turning its lifetimes in seconds into times."""
        now = now or datetime.now(UTC)

        def after(seconds: int | None) -> datetime | None:
            return None if seconds is None else now + timedelta(seconds=seconds)

        return cls(
            access_token=body["access_token"],
            scope=body.get("scope") or "",
            expires_at=after(body.get("expires_in")),
            refresh_token=body.get("refresh_token"),
            refresh_token_expires_at=after(body.get("refresh_token_expires_in")),
            associated_user=body.get("associated_user"),
        )

    def expires_within(self, margin: timedelta = timedelta(minutes=5)) -> bool:
        """Whether it has expired, or will soon enough to be worth refreshing now."""
        return self.expires_at is not None and datetime.now(UTC) + margin >= self.expires_at


@dataclass(frozen=True)
class SessionToken:
    """Who is using an embedded app, from a session token that checked out."""

    shop: str
    user_id: str
    expires_at: datetime
    claims: dict[str, Any] = field(repr=False)


###################
# Getting a token #
###################
def authorize_url(shop: str, client_id: str, scopes: Iterable[str], redirect_uri: str, state: str) -> str:
    """Where to send a merchant to install the app. Keep ``state`` in their session, to compare on the way back."""
    query = {"client_id": client_id, "scope": ",".join(scopes), "redirect_uri": redirect_uri, "state": state}
    return f"https://{normalize_shop_domain(shop)}/admin/oauth/authorize?{urlencode(query)}"


async def exchange_code(
    shop: str, code: str, client_id: str, client_secret: str, *, expiring: bool = True, proxy: str | None = None
) -> Token:
    """Swap the code from an install for an offline token. A code works once, so this is never retried."""
    grant = {"code": code, "expiring": str(int(expiring))}
    return await _grant(shop, client_id, client_secret, grant, proxy=proxy, attempts=1)


async def exchange_session_token(
    shop: str,
    session_token: str,
    client_id: str,
    client_secret: str,
    *,
    access: Literal["offline", "online"] = "offline",
    expiring: bool = True,
    proxy: str | None = None,
) -> Token:
    """Swap an embedded app's session token for an access token, without sending the merchant anywhere.

    An offline token is the app's own, for work in the background. An online one acts for the user, lasts a
    day and has no refresh token. Session tokens last a minute, so do this as soon as you receive one.
    """
    grant = {
        "grant_type": TOKEN_EXCHANGE,
        "subject_token": session_token,
        "subject_token_type": ID_TOKEN,
        "requested_token_type": ACCESS_TOKEN_TYPES[access],
        **({"expiring": str(int(expiring))} if access == "offline" else {}),
    }
    return await _grant(shop, client_id, client_secret, grant, proxy=proxy)


async def client_credentials(shop: str, client_id: str, client_secret: str, *, proxy: str | None = None) -> Token:
    """A token for a store in the same organization as the app, with no merchant involved.

    It has no refresh token. Ask for another when it expires.
    """
    return await _grant(shop, client_id, client_secret, {"grant_type": "client_credentials"}, proxy=proxy)


async def refresh_access_token(
    shop: str, refresh_token: str, client_id: str, client_secret: str, *, proxy: str | None = None
) -> Token:
    """Swap a refresh token for a new pair. Store both: the old refresh token stops working once the new is used.

    Two processes must not refresh the same shop at once. See ``TokenGrantError.needs_authorization`` for what
    to do when Shopify refuses.
    """
    grant = {"grant_type": "refresh_token", "refresh_token": refresh_token}
    return await _grant(shop, client_id, client_secret, grant, proxy=proxy)


async def migrate_to_expiring_token(
    shop: str, access_token: str, client_id: str, client_secret: str, *, proxy: str | None = None
) -> Token:
    """Swap an offline token that doesn't expire for one that does, with a refresh token.

    This can't be undone: Shopify retires the old token. Repeating the call with it returns the same pair for
    a week, so a lost answer can be recovered.
    """
    grant = {
        "grant_type": TOKEN_EXCHANGE,
        "subject_token": access_token,
        "subject_token_type": ACCESS_TOKEN_TYPES["offline"],
        "requested_token_type": ACCESS_TOKEN_TYPES["offline"],
        "expiring": "1",
    }
    return await _grant(shop, client_id, client_secret, grant, proxy=proxy)


async def _grant(
    shop: str,
    client_id: str,
    client_secret: str,
    grant: dict[str, str],
    *,
    proxy: str | None,
    attempts: int = _GRANT_ATTEMPTS,
) -> Token:
    url = f"https://{normalize_shop_domain(shop)}/admin/oauth/access_token"
    body = {"client_id": client_id, "client_secret": client_secret, **grant}
    async with httpx.AsyncClient(proxy=proxy, timeout=30) as client:
        for attempt in range(attempts):
            try:
                return _read_grant(shop, await client.post(url, json=body, headers={"Accept": "application/json"}))
            except (RetryableError, httpx.TransportError) as error:
                if attempt + 1 == attempts:
                    raise
                await asyncio.sleep(retry_wait(attempt, error))
    raise AssertionError("unreachable")  # pragma: no cover


def _read_grant(shop: str, response: httpx.Response) -> Token:
    status, text = response.status_code, response.text
    if status == 429:
        raise ThrottledError(f"Token request throttled for {shop}", retry_after=retry_after(response))
    if status >= 500:
        raise ServerError(f"Token request failed for {shop}: HTTP {status}")
    if status in (400, 401, 403):
        code, description = _oauth_error(response)
        message = f"Shopify refused a token for {shop}: {description or code or f'HTTP {status}'}"
        raise TokenGrantError(message, status_code=status, body=text, error_code=code, error_description=description)
    if status >= 300:
        raise ResponseError(f"Token request for {shop} got HTTP {status}", status_code=status, body=text)
    return Token.from_response(response.json())


def _oauth_error(response: httpx.Response) -> tuple[str | None, str | None]:
    """The error's code and description, from JSON or from the HTML page Shopify sometimes sends instead."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and isinstance(body.get("error"), str):
        description = body.get("error_description")
        return body["error"], description if isinstance(description, str) else None
    found = _OAUTH_ERROR.search(response.text)
    return (found[1], found[2].strip()) if found else (None, None)


##########
# Scopes #
##########
def missing_scopes(required: Iterable[str], granted: str | Iterable[str]) -> set[str]:
    """The scopes still to ask for. ``granted`` can be a token's ``scope``.

    Shopify leaves ``read_products`` out of what it grants when there is ``write_products``, which includes it.
    """
    have = {scope.strip() for scope in (granted.split(",") if isinstance(granted, str) else granted)}
    have |= {re.sub(r"^(unauthenticated_)?write_", r"\1read_", scope) for scope in have}
    return set(required) - have


#####################
# Checking requests #
#####################
def verify_webhook(body: bytes, hmac_header: str, client_secret: str) -> bool:
    """Whether a webhook is from Shopify. Pass the raw body and the ``X-Shopify-Hmac-Sha256`` header.

    The signature covers the body and not the other headers, ``X-Shopify-Shop-Domain`` included.
    """
    digest = hmac.new(client_secret.encode(), body, hashlib.sha256).digest()
    return bool(client_secret) and _same(base64.b64encode(digest).decode(), hmac_header)


def verify_install(params: Mapping[str, str], client_secret: str) -> str:
    """Check the query string Shopify opens the app with, and return the shop."""
    return _verify_query(params, client_secret, ("shop", "hmac", "timestamp"))


def verify_callback(params: Mapping[str, str], client_secret: str, *, state: str) -> str:
    """Check the query string Shopify sends the merchant back with, and return the shop.

    ``state`` is the one given to ``authorize_url``, from the visitor's own session.
    """
    shop = _verify_query(params, client_secret, ("code", "hmac", "shop", "state", "timestamp"))
    if not state or not _same(params["state"], state):
        raise InvalidRequestError("The state doesn't belong to this visitor")
    return shop


def _verify_query(params: Mapping[str, str], client_secret: str, required: tuple[str, ...]) -> str:
    if missing := [name for name in required if name not in params]:
        raise InvalidRequestError(f"Missing {', '.join(missing)}")
    message = "&".join(f"{name}={value}" for name, value in sorted(params.items()) if name != "hmac")
    expected = hmac.new(client_secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    if not client_secret or not _same(expected, params["hmac"]):
        raise InvalidRequestError("Invalid HMAC")
    return normalize_shop_domain(params["shop"])


def verify_session_token(token: str, client_id: str, client_secret: str, *, leeway: float = 10) -> SessionToken:
    """Check the session token App Bridge sends with each request from an embedded app.

    Raises ``InvalidRequestError`` unless Shopify signed it for this app and it's still valid. Answer that with a
    401. ``leeway`` is how many seconds the clocks may differ by.
    """
    try:
        header, payload, signature = token.split(".")
        signed = hmac.new(client_secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
        if (
            not client_secret
            or json.loads(_decode(header))["alg"] != "HS256"
            or not hmac.compare_digest(signed, _decode(signature))
        ):
            raise InvalidRequestError("Invalid session token signature")
        claims: dict[str, Any] = json.loads(_decode(payload))
        shop = str(urlsplit(claims["dest"]).hostname)
        issuer, audience = urlsplit(claims["iss"]).hostname, claims["aud"]
        not_before, expires = float(claims["nbf"]), float(claims["exp"])
        user_id = str(claims["sub"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise InvalidRequestError("Malformed session token") from None
    if audience != client_id:
        raise InvalidRequestError("The session token is for another app")
    if issuer != shop:
        raise InvalidRequestError("The session token's issuer isn't its shop")
    if not not_before - leeway <= time.time() < expires + leeway:
        raise InvalidRequestError("The session token has expired, or isn't valid yet")
    return SessionToken(normalize_shop_domain(shop), user_id, datetime.fromtimestamp(expires, UTC), claims)


def _decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _same(one: str, other: str) -> bool:
    # Bytes, because compare_digest raises on text that isn't ASCII, which anyone can send.
    return hmac.compare_digest(one.encode(errors="replace"), other.encode(errors="replace"))

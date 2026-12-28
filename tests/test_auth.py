import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pytest_httpx import HTTPXMock

from shopify_admin_client import (
    InvalidRequestError,
    ResponseError,
    ServerError,
    ThrottledError,
    Token,
    TokenGrantError,
    auth,
)

URL = "https://shop.myshopify.com/admin/oauth/access_token"
KEYS = ("id", "secret")


def grant(httpx_mock: HTTPXMock) -> dict[str, Any]:
    sent: dict[str, Any] = json.loads(httpx_mock.get_requests()[-1].content)
    assert (sent.pop("client_id"), sent.pop("client_secret")) == KEYS
    return sent


async def test_each_way_of_getting_a_token(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(url=URL, json={"access_token": "a"}, is_reusable=True)
    online, offline = (f"urn:shopify:params:oauth:token-type:{kind}-access-token" for kind in ("online", "offline"))
    exchange = {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange"}
    session = {**exchange, "subject_token": "jwt", "subject_token_type": "urn:ietf:params:oauth:token-type:id_token"}

    assert (await auth.exchange_code("shop", "code", *KEYS)).access_token == "a"
    assert grant(httpx_mock) == {"code": "code", "expiring": "1"}
    await auth.exchange_session_token("shop", "jwt", *KEYS)
    assert grant(httpx_mock) == {**session, "requested_token_type": offline, "expiring": "1"}
    await auth.exchange_session_token("shop", "jwt", *KEYS, access="online")
    assert grant(httpx_mock) == {**session, "requested_token_type": online}
    await auth.client_credentials("shop", *KEYS)
    assert grant(httpx_mock) == {"grant_type": "client_credentials"}
    await auth.refresh_access_token("shop", "r", *KEYS)
    assert grant(httpx_mock) == {"grant_type": "refresh_token", "refresh_token": "r"}
    await auth.migrate_to_expiring_token("shop", "old", *KEYS)
    assert grant(httpx_mock) == {
        **exchange,
        "subject_token": "old",
        "subject_token_type": offline,
        "requested_token_type": offline,
        "expiring": "1",
    }


def test_a_token_knows_when_it_expires() -> None:
    body = {
        "access_token": "shpat_1",
        "scope": "write_products",
        "expires_in": 3600,
        "refresh_token": "shprt_1",
        "refresh_token_expires_in": 7776000,
        "associated_user": {"email": "someone@example.com"},
    }
    token = Token.from_response(body, now=datetime(2026, 1, 1, tzinfo=UTC))
    assert token.expires_at == datetime(2026, 1, 1, 1, tzinfo=UTC)
    assert token.refresh_token_expires_at == datetime(2026, 4, 1, tzinfo=UTC)
    assert token.expires_within()
    assert not any(secret in repr(token) for secret in ("shpat_1", "shprt_1", "someone"))
    fresh = Token.from_response(body)
    assert not fresh.expires_within()
    assert fresh.expires_within(timedelta(hours=2))
    assert not Token("forever").expires_within()


async def test_a_refresh_survives_a_lost_answer(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_exception(httpx.ReadTimeout("lost"))
    httpx_mock.add_response(status_code=503)
    httpx_mock.add_response(status_code=429, headers={"Retry-After": "1"})
    httpx_mock.add_response(json={"access_token": "a"})
    assert (await auth.refresh_access_token("shop", "r", *KEYS)).access_token == "a"


@pytest.mark.parametrize(("status", "kind"), [(429, ThrottledError), (503, ServerError)])
async def test_a_code_is_never_sent_twice(httpx_mock: HTTPXMock, status: int, kind: type[Exception]) -> None:
    httpx_mock.add_response(status_code=status)
    with pytest.raises(kind):
        await auth.exchange_code("shop", "code", *KEYS)
    assert len(httpx_mock.get_requests()) == 1


SPENT = "This request requires an active refresh_token"


@pytest.mark.parametrize(
    ("status", "body", "code", "description", "needs_authorization"),
    [
        (401, {"error": "invalid_request", "error_description": SPENT}, "invalid_request", SPENT, True),
        (401, {"error": "invalid_grant", "error_description": SPENT}, "invalid_grant", SPENT, True),
        (400, {"error": "invalid_client"}, "invalid_client", None, False),
        (400, {"error": {"odd": "shape"}}, None, None, False),
        (400, "<p>Oauth error invalid_grant: No longer valid </p>", "invalid_grant", "No longer valid", False),
        (403, "nothing useful", None, None, False),
    ],
)
async def test_a_refused_grant_says_why(
    httpx_mock: HTTPXMock,
    status: int,
    body: Any,
    code: str | None,
    description: str | None,
    needs_authorization: bool,
) -> None:
    text = body if isinstance(body, str) else json.dumps(body)
    httpx_mock.add_response(status_code=status, text=text)
    with pytest.raises(TokenGrantError) as caught:
        await auth.refresh_access_token("shop", "r", *KEYS)
    error = caught.value
    assert (error.status_code, error.error_code, error.error_description) == (status, code, description)
    assert error.needs_authorization is needs_authorization


async def test_a_shop_that_does_not_exist(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(status_code=404)
    with pytest.raises(ResponseError):
        await auth.client_credentials("shop", *KEYS)


def test_authorize_url() -> None:
    url = httpx.URL(auth.authorize_url("shop", "id", ["read_products", "write_orders"], "https://app/back", "s"))
    assert (url.host, url.path) == ("shop.myshopify.com", "/admin/oauth/authorize")
    assert dict(url.params) == {
        "client_id": "id",
        "scope": "read_products,write_orders",
        "redirect_uri": "https://app/back",
        "state": "s",
    }


def test_write_scopes_include_their_read_scopes() -> None:
    required = ["read_products", "write_products", "read_orders", "unauthenticated_read_checkouts"]
    assert auth.missing_scopes(required, "write_products, unauthenticated_write_checkouts") == {"read_orders"}
    assert auth.missing_scopes(["read_orders"], ["read_orders"]) == set()


def test_verify_webhook() -> None:
    signature = base64.b64encode(hmac.new(b"secret", b"body", hashlib.sha256).digest()).decode()
    assert auth.verify_webhook(b"body", signature, "secret")
    for body, header, secret in [
        (b"other", signature, "secret"),
        (b"body", "", "secret"),
        (b"body", "é", "secret"),
        (b"body", "\udce9", "secret"),
        (b"body", base64.b64encode(hmac.new(b"", b"body", hashlib.sha256).digest()).decode(), ""),
    ]:
        assert not auth.verify_webhook(body, header, secret)


def signed(secret: str = "secret", **params: str) -> dict[str, str]:
    message = "&".join(f"{name}={value}" for name, value in sorted(params.items()))
    return {**params, "hmac": hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()}


def test_verify_install_and_callback() -> None:
    install = signed(shop="shop.myshopify.com", timestamp="1", host="x")
    callback = signed(shop="shop.myshopify.com", timestamp="1", code="c", state="s")
    assert auth.verify_install(install, "secret") == "shop.myshopify.com"
    assert auth.verify_callback(callback, "secret", state="s") == "shop.myshopify.com"

    with pytest.raises(InvalidRequestError, match="Missing code, state"):
        auth.verify_callback(install, "secret", state="s")
    with pytest.raises(InvalidRequestError, match="state"):
        auth.verify_callback(callback, "secret", state="another")
    with pytest.raises(InvalidRequestError, match="state"):
        auth.verify_callback(signed(shop="shop", timestamp="1", code="c", state=""), "secret", state="")
    with pytest.raises(InvalidRequestError, match="shop domain"):
        auth.verify_install(signed(shop="evil.com", timestamp="1"), "secret")
    for params, secret in [
        ({**install, "shop": "other"}, "secret"),
        ({**install, "hmac": "é"}, "secret"),
        (signed("", shop="shop", timestamp="1"), ""),
    ]:
        with pytest.raises(InvalidRequestError, match="HMAC"):
            auth.verify_install(params, secret)


def session_token(secret: str = "secret", alg: str = "HS256", **claims: Any) -> str:
    claims = {
        "iss": "https://shop.myshopify.com/admin",
        "dest": "https://shop.myshopify.com",
        "aud": "id",
        "sub": "42",
        "exp": time.time() + 60,
        "nbf": time.time(),
        **claims,
    }
    parts = [json.dumps({"alg": alg}), json.dumps(claims)]
    text = ".".join(base64.urlsafe_b64encode(part.encode()).decode().rstrip("=") for part in parts)
    signature = hmac.new(secret.encode(), text.encode(), hashlib.sha256).digest()
    return f"{text}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"


def test_a_session_token_says_who_is_there() -> None:
    session = auth.verify_session_token(session_token(sid="s"), *KEYS)
    assert (session.shop, session.user_id, session.claims["sid"]) == ("shop.myshopify.com", "42", "s")
    assert session.expires_at > datetime.now(UTC)


@pytest.mark.parametrize(
    ("token", "problem"),
    [
        (session_token("another secret"), "signature"),
        (session_token(alg="none"), "signature"),
        (session_token(aud="another app"), "another app"),
        (session_token(iss="https://other.myshopify.com/admin"), "issuer"),
        (session_token(iss="https://shop.myshopify.com"), "issuer"),
        (session_token(iss="https://shop.myshopify.com/admin/"), "issuer"),
        (session_token(iss="https://shop.myshopify.com/checkouts"), "issuer"),
        (session_token(iss="http://shop.myshopify.com/admin"), "issuer"),
        (session_token(iss="shop.myshopify.com/admin"), "issuer"),
        (session_token(dest="shop.myshopify.com"), "issuer"),
        (session_token(dest="https://shop"), "issuer"),
        (session_token(dest="https://SHOP.myshopify.com"), "issuer"),
        (session_token(dest="http://shop.myshopify.com"), "shop domain"),
        (session_token(dest="https://shop.myshopify.com/"), "shop domain"),
        (session_token(dest="https://shop.myshopify.com/admin"), "shop domain"),
        (session_token(exp=time.time() - 60), "expired"),
        (session_token(nbf=time.time() + 3600), "expired"),
        (session_token(iss="https://evil.com/admin", dest="https://evil.com"), "shop domain"),
        (session_token(exp="soon"), "Malformed"),
        (session_token(dest=None), "issuer"),
        (session_token(sub="42", iss=3), "issuer"),
        ("not a token", "Malformed"),
        ("é.é.é", "Malformed"),
    ],
)
def test_a_session_token_that_does_not_check_out(token: str, problem: str) -> None:
    with pytest.raises(InvalidRequestError, match=problem):
        auth.verify_session_token(token, *KEYS)


def test_a_session_token_needs_a_secret() -> None:
    with pytest.raises(InvalidRequestError):
        auth.verify_session_token(session_token(""), "id", "")

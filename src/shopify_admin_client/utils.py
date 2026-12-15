import base64
import hashlib
import hmac
import re
from collections.abc import Generator
from typing import Any

from graphql_query import Field

from .exceptions import InvalidRequest
from .types import BulkMutationResultRow, FieldsT

_SHOP_DOMAIN_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*\.myshopify\.com")


def verify_webhook_hmac(body: bytes, hmac_header: str, secret: str) -> bool:
    """
    Verify Shopify webhook signature using raw body and X-Shopify-Hmac-Sha256.

    Shopify signs the raw request body with HMAC-SHA256 and sends the digest
    base64-encoded in the X-Shopify-Hmac-Sha256 header.
    """
    if not hmac_header or not secret:
        return False
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    computed = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(computed, hmac_header)


def verify_shopify_install_params(query_params: dict[str, str], secret: str) -> dict[str, str]:
    """
    Verify query params for Shopify OAuth install request.

    Expects shop, hmac, timestamp (and optionally state). Validates HMAC
    by building the message from params (excluding hmac), sorted by key.
    """
    try:
        query_params["shop"]
        signature = query_params["hmac"]
        query_params["timestamp"]
    except KeyError:
        raise InvalidRequest("Missing required parameters (shop, hmac, timestamp)") from None

    params_to_verify = {k: v for k, v in query_params.items() if k != "hmac"}
    message = "&".join(f"{k}={v}" for k, v in sorted(params_to_verify.items()))
    expected = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise InvalidRequest("Invalid HMAC")

    return query_params


def verify_shopify_callback_params(query_params: dict[str, str], secret: str) -> dict[str, str]:
    """
    Verify query params for Shopify OAuth callback (code, hmac, shop, state, timestamp).
    """
    try:
        query_params["code"]
        query_params["hmac"]
        query_params["shop"]
        query_params["state"]
        query_params["timestamp"]
    except KeyError:
        raise InvalidRequest("Missing required parameters (code, hmac, shop, state, timestamp)") from None

    params_to_verify = {k: v for k, v in query_params.items() if k != "hmac"}
    message = "&".join(f"{k}={v}" for k, v in sorted(params_to_verify.items()))
    expected = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, query_params["hmac"]):
        raise InvalidRequest("Invalid HMAC")

    return query_params


def normalize_shop_domain(shop: str) -> str:
    """
    Normalize shop to hostname form (e.g. store.myshopify.com).

    Raises InvalidRequest unless the result is a single-label myshopify.com host, so a value
    that is later used to build a URL can't point anywhere else.
    """
    shop = shop.strip().lower()
    if not shop.endswith(".myshopify.com"):
        shop = f"{shop}.myshopify.com"
    if not _SHOP_DOMAIN_PATTERN.fullmatch(shop):
        raise InvalidRequest("Invalid shop domain")
    return shop


def get_error_codes(data: dict[str, Any]) -> set[str]:
    codes = set()
    for error in data.get("errors", []):
        codes.add(error.get("extensions", {}).get("code"))
    if data.get("error"):
        codes.add(data.get("error", {}).get("extensions", {}).get("code"))

    return codes


def format_query(query: str) -> str:
    """
    Format a GraphQL query string consistently.
    """
    return " ".join([x.strip() for x in query.split("\n")]).strip().replace("( ", "(").replace(" )", ")")


def wrap_edges(fields: FieldsT) -> FieldsT:
    """
    Helper function to wrap fields in edges/node structure for connections.
    """
    return [Field(name="edges", fields=[Field(name="node", fields=fields)])]


def find_connection(data: Any) -> dict[str, Any] | None:
    """The outermost connection in a response: the first object holding ``edges`` or ``nodes``."""
    level = [data]
    while level:
        for value in level:
            if isinstance(value, dict) and ("edges" in value or isinstance(value.get("nodes"), list)):
                return value
        level = [child for value in level if isinstance(value, dict) for child in value.values()]
    return None


def chunker(seq: list[Any], size: int) -> Generator[Any, None, None]:
    """
    Chunk up an iterable into the given size chunks
    """
    return (seq[pos : pos + size] for pos in range(0, len(seq), size))


def parse_bulk_mutation_results(rows: list[dict[str, Any]]) -> list[BulkMutationResultRow]:
    """Normalise the raw JSONL from a Shopify bulk mutation into a uniform shape.

    Each input row is one of:
      - ``{"data": {"<mutation>": {..., "userErrors": [...]}}, "__lineNumber": N}``
      - ``{"data": null, "errors": [...], "__lineNumber": N}``  (top-level GraphQL errors)
      - ``{"data": {"<mutation>": null, "userErrors": [...]}, "__lineNumber": N}``

    A row is ``success=True`` only when there are no top-level errors and no
    userErrors on the mutation payload. ``line_number`` echoes Shopify's
    ``__lineNumber`` field (0-indexed against the input JSONL) and is the
    only reliable way to correlate output back to input — Shopify does not
    guarantee result-row order matches input order.
    """
    out: list[BulkMutationResultRow] = []
    for row in rows:
        data: dict[str, Any] = row.get("data") or {}
        # Bulk-mutation result rows have at most one mutation key under data
        # (the inner mutation runs once per JSONL input row). Fail fast if
        # Shopify ever changes that contract.
        assert len(data) <= 1, f"unexpected multi-key bulk-mutation result: {list(data.keys())}"
        top_errors = list(row.get("errors") or [])
        mutation_payload: dict[str, Any] = next(iter(data.values()), {}) if data else {}
        user_errors = list((mutation_payload or {}).get("userErrors") or [])
        result: BulkMutationResultRow = {
            "success": not top_errors and not user_errors,
            "errors": top_errors + user_errors,
            "output": data,
        }
        line_number = row.get("__lineNumber")
        if isinstance(line_number, int):
            result["line_number"] = line_number
        out.append(result)
    return out

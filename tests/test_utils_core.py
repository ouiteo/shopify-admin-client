"""Tests for core utility functions (no pandas dependency)."""

import hashlib
import hmac

import pytest

from shopify_admin_client.exceptions import InvalidRequest
from shopify_admin_client.utils import (
    chunker,
    normalize_shop_domain,
    parse_bulk_mutation_results,
    verify_shopify_callback_params,
    verify_shopify_install_params,
    verify_webhook_hmac,
)

# ---------------------------------------------------------------------------
# get_next_page_info
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# verify_webhook_hmac
# ---------------------------------------------------------------------------


def test_verify_webhook_hmac_valid() -> None:
    secret = "my-secret"
    body = b'{"id": 123}'
    import base64

    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    computed = base64.b64encode(digest).decode("ascii")
    assert verify_webhook_hmac(body, computed, secret) is True


def test_verify_webhook_hmac_invalid() -> None:
    assert verify_webhook_hmac(b"body", "invalid-hmac", "secret") is False


def test_verify_webhook_hmac_empty_header() -> None:
    assert verify_webhook_hmac(b"body", "", "secret") is False


def test_verify_webhook_hmac_empty_secret() -> None:
    assert verify_webhook_hmac(b"body", "some-hmac", "") is False


# ---------------------------------------------------------------------------
# verify_shopify_install_params
# ---------------------------------------------------------------------------


def test_verify_shopify_install_params_valid() -> None:
    secret = "test-secret"
    params = {"shop": "test-store.myshopify.com", "timestamp": "1234567890"}
    # Compute valid HMAC
    message = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    expected_hmac = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    params["hmac"] = expected_hmac

    result = verify_shopify_install_params(params, secret)
    assert result["shop"] == "test-store.myshopify.com"


def test_verify_shopify_install_params_missing_params() -> None:
    with pytest.raises(InvalidRequest, match="Missing required parameters"):
        verify_shopify_install_params({"shop": "test"}, "secret")


def test_verify_shopify_install_params_invalid_hmac() -> None:
    params = {"shop": "test-store.myshopify.com", "timestamp": "123", "hmac": "invalid"}
    with pytest.raises(InvalidRequest, match="Invalid HMAC"):
        verify_shopify_install_params(params, "secret")


# ---------------------------------------------------------------------------
# verify_shopify_callback_params
# ---------------------------------------------------------------------------


def test_verify_shopify_callback_params_valid() -> None:
    secret = "test-secret"
    params = {
        "code": "abc123",
        "shop": "test-store.myshopify.com",
        "state": "nonce-value",
        "timestamp": "1234567890",
    }
    message = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    expected_hmac = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    params["hmac"] = expected_hmac

    result = verify_shopify_callback_params(params, secret)
    assert result["code"] == "abc123"


def test_verify_shopify_callback_params_missing_params() -> None:
    with pytest.raises(InvalidRequest, match="Missing required parameters"):
        verify_shopify_callback_params({"shop": "test", "hmac": "h"}, "secret")


def test_verify_shopify_callback_params_invalid_hmac() -> None:
    params = {
        "code": "abc",
        "hmac": "invalid",
        "shop": "test.myshopify.com",
        "state": "nonce",
        "timestamp": "123",
    }
    with pytest.raises(InvalidRequest, match="Invalid HMAC"):
        verify_shopify_callback_params(params, "secret")


# ---------------------------------------------------------------------------
# create_signature
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# normalize_shop_domain
# ---------------------------------------------------------------------------


def test_normalize_shop_domain_plain() -> None:
    assert normalize_shop_domain("my-store") == "my-store.myshopify.com"


def test_normalize_shop_domain_already_full() -> None:
    assert normalize_shop_domain("my-store.myshopify.com") == "my-store.myshopify.com"


def test_normalize_shop_domain_with_spaces() -> None:
    assert normalize_shop_domain("  My-Store  ") == "my-store.myshopify.com"


@pytest.mark.parametrize(
    "shop",
    [
        "",
        "evil.com",
        "x.myshopify.com.evil.com",
        "evil.com/x.myshopify.com",
        "evil.com#.myshopify.com",
        "https://x.myshopify.com",
        "x.myshopify.com/",
        "a.b.myshopify.com",
        "-x",
        "my store",
        "x\n.myshopify.com",
        ".myshopify.com",
    ],
)
def test_normalize_shop_domain_rejects_non_shop_hosts(shop: str) -> None:
    with pytest.raises(InvalidRequest):
        normalize_shop_domain(shop)


# ---------------------------------------------------------------------------
# chunker
# ---------------------------------------------------------------------------


def test_chunker() -> None:
    result = list(chunker([1, 2, 3, 4, 5], 2))
    assert result == [[1, 2], [3, 4], [5]]


def test_chunker_empty() -> None:
    result = list(chunker([], 3))
    assert result == []


def test_chunker_exact() -> None:
    result = list(chunker([1, 2, 3, 4], 2))
    assert result == [[1, 2], [3, 4]]


# ---------------------------------------------------------------------------
# parse_bulk_mutation_results
# ---------------------------------------------------------------------------


def test_parse_bulk_mutation_results_success_row() -> None:
    rows = [
        {
            "data": {
                "productUpdate": {
                    "product": {"id": "gid://shopify/Product/1", "status": "DRAFT"},
                    "userErrors": [],
                }
            },
            "__lineNumber": 0,
        },
    ]
    parsed = parse_bulk_mutation_results(rows)
    assert len(parsed) == 1
    assert parsed[0]["success"] is True
    assert parsed[0]["errors"] == []
    assert parsed[0]["output"]["productUpdate"]["product"]["id"] == "gid://shopify/Product/1"
    assert parsed[0]["line_number"] == 0


def test_parse_bulk_mutation_results_preserves_input_correlation_when_out_of_order() -> None:
    # Shopify does NOT guarantee result-row order matches input order — the
    # __lineNumber field is the only reliable correlation. Simulate that
    # rows arrive in 2,0,1 order and assert line_number is preserved.
    rows = [
        {"data": {"productUpdate": {"product": {"id": "p2"}, "userErrors": []}}, "__lineNumber": 2},
        {"data": {"productUpdate": {"product": {"id": "p0"}, "userErrors": []}}, "__lineNumber": 0},
        {"data": {"productUpdate": {"product": {"id": "p1"}, "userErrors": []}}, "__lineNumber": 1},
    ]
    parsed = parse_bulk_mutation_results(rows)
    assert [r["line_number"] for r in parsed] == [2, 0, 1]


def test_parse_bulk_mutation_results_user_error_marks_failure() -> None:
    rows = [
        {
            "data": {
                "productUpdate": {
                    "product": None,
                    "userErrors": [{"field": ["status"], "message": "Invalid status"}],
                }
            },
            "__lineNumber": 4,
        },
    ]
    parsed = parse_bulk_mutation_results(rows)
    assert parsed[0]["success"] is False
    assert parsed[0]["errors"] == [{"field": ["status"], "message": "Invalid status"}]
    assert parsed[0]["line_number"] == 4


def test_parse_bulk_mutation_results_top_level_error_marks_failure() -> None:
    rows = [
        {"data": None, "errors": [{"message": "Throttled"}], "__lineNumber": 7},
    ]
    parsed = parse_bulk_mutation_results(rows)
    assert parsed[0]["success"] is False
    assert parsed[0]["errors"] == [{"message": "Throttled"}]
    assert parsed[0]["output"] == {}
    assert parsed[0]["line_number"] == 7


def test_parse_bulk_mutation_results_missing_line_number_omitted() -> None:
    rows = [{"data": {"productUpdate": {"product": {"id": "p"}, "userErrors": []}}}]
    parsed = parse_bulk_mutation_results(rows)
    assert "line_number" not in parsed[0]


def test_parse_bulk_mutation_results_multi_key_data_fails_fast() -> None:
    rows = [{"data": {"productUpdate": {}, "extraneousField": {}}, "__lineNumber": 0}]
    with pytest.raises(AssertionError, match="multi-key bulk-mutation result"):
        parse_bulk_mutation_results(rows)


def test_parse_bulk_mutation_results_empty_input() -> None:
    assert parse_bulk_mutation_results([]) == []

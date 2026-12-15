from typing import Any

import pytest
from graphql_query import Field

from shopify_admin_client.utils import (
    get_error_codes,
    wrap_edges,
)


@pytest.mark.parametrize(
    "data",
    [
        {
            "errors": [
                {
                    "message": "Throttled",
                    "extensions": {"code": "THROTTLED", "documentation": "https://shopify.dev/api/usage/rate-limits"},
                }
            ]
        },
        {
            "error": {
                "message": "Throttled",
                "extensions": {"code": "THROTTLED", "documentation": "https://shopify.dev/api/usage/rate-limits"},
            }
        },
    ],
)
def test_get_error_codes(data: dict[str, Any]) -> None:
    assert get_error_codes(data) == {"THROTTLED"}


def test_wrap_edges() -> None:
    assert (
        Field(name="variants", fields=wrap_edges(["id"])).render().split()
        == "variants { edges { node { id } } }".split()
    )

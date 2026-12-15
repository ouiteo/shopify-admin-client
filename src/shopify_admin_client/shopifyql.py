"""Predefined ShopifyQL query string builders.

These helpers return ready-to-use ShopifyQL strings that can be passed straight
to ``ShopifyClient.run_shopifyql``. Each builder is a pure function that takes
trusted integer/keyword arguments and returns a string — no client coupling, no
state. See https://shopify.dev/docs/api/admin-graphql/latest/queries/shopifyqlQuery
for the underlying query language.

Example:
    >>> from shopify_admin_client import shopifyql
    >>> await client.run_shopifyql(shopifyql.overview_query(days=30))
"""

from __future__ import annotations

ALLOWED_TOP_PRODUCTS_ORDER_BY: frozenset[str] = frozenset({"total_sales", "ordered_items_quantity", "orders_count"})


def _validate_days(days: int) -> None:
    if days <= 0:
        raise ValueError(f"days must be positive, got {days}")


def overview_query(days: int) -> str:
    """Return a ShopifyQL query for top-line sales totals over the last N days."""
    _validate_days(days)
    return (
        "FROM sales "
        "SHOW total_sales, orders_count, average_order_value, ordered_items_quantity "
        f"SINCE -{days}d UNTIL today"
    )


def daily_sales_query(days: int) -> str:
    """Return a ShopifyQL query for daily sales time-series over the last N days."""
    _validate_days(days)
    return f"FROM sales SHOW total_sales, ordered_items_quantity GROUP BY day SINCE -{days}d UNTIL today ORDER BY day"


def top_products_query(
    days: int,
    limit: int = 10,
    order_by: str = "total_sales",
) -> str:
    """Return a ShopifyQL query for top products by a whitelisted metric."""
    _validate_days(days)
    if limit <= 0:
        raise ValueError(f"limit must be positive, got {limit}")
    if order_by not in ALLOWED_TOP_PRODUCTS_ORDER_BY:
        raise ValueError(f"order_by must be one of {sorted(ALLOWED_TOP_PRODUCTS_ORDER_BY)}, got {order_by!r}")
    return (
        "FROM sales "
        "SHOW total_sales, ordered_items_quantity "
        "GROUP BY product_id, product_title "
        f"SINCE -{days}d UNTIL today "
        f"ORDER BY {order_by} DESC "
        f"LIMIT {limit}"
    )


def orders_by_day_query(days: int) -> str:
    """Return a ShopifyQL query for daily order counts over the last N days."""
    _validate_days(days)
    return f"FROM sales SHOW orders_count GROUP BY day SINCE -{days}d UNTIL today ORDER BY day"

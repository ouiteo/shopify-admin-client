import pytest

from shopify_admin_client import shopifyql


def test_overview_query_returns_expected_string() -> None:
    assert shopifyql.overview_query(days=30) == (
        "FROM sales SHOW total_sales, orders_count, average_order_value, ordered_items_quantity SINCE -30d UNTIL today"
    )


def test_overview_query_rejects_non_positive_days() -> None:
    with pytest.raises(ValueError, match="days must be positive"):
        shopifyql.overview_query(days=0)
    with pytest.raises(ValueError, match="days must be positive"):
        shopifyql.overview_query(days=-1)


def test_daily_sales_query_returns_expected_string() -> None:
    assert shopifyql.daily_sales_query(days=7) == (
        "FROM sales SHOW total_sales, ordered_items_quantity GROUP BY day SINCE -7d UNTIL today ORDER BY day"
    )


def test_daily_sales_query_rejects_non_positive_days() -> None:
    with pytest.raises(ValueError, match="days must be positive"):
        shopifyql.daily_sales_query(days=0)


def test_top_products_query_default_args() -> None:
    assert shopifyql.top_products_query(days=14) == (
        "FROM sales "
        "SHOW total_sales, ordered_items_quantity "
        "GROUP BY product_id, product_title "
        "SINCE -14d UNTIL today "
        "ORDER BY total_sales DESC "
        "LIMIT 10"
    )


def test_top_products_query_custom_order_and_limit() -> None:
    result = shopifyql.top_products_query(days=30, limit=5, order_by="ordered_items_quantity")
    assert result == (
        "FROM sales "
        "SHOW total_sales, ordered_items_quantity "
        "GROUP BY product_id, product_title "
        "SINCE -30d UNTIL today "
        "ORDER BY ordered_items_quantity DESC "
        "LIMIT 5"
    )


def test_top_products_query_rejects_non_positive_days() -> None:
    with pytest.raises(ValueError, match="days must be positive"):
        shopifyql.top_products_query(days=0)


def test_top_products_query_rejects_non_positive_limit() -> None:
    with pytest.raises(ValueError, match="limit must be positive"):
        shopifyql.top_products_query(days=7, limit=0)


def test_top_products_query_rejects_unknown_order_by() -> None:
    with pytest.raises(ValueError, match="order_by must be one of"):
        shopifyql.top_products_query(days=7, order_by="DROP TABLE sales")


def test_orders_by_day_query_returns_expected_string() -> None:
    assert shopifyql.orders_by_day_query(days=7) == (
        "FROM sales SHOW orders_count GROUP BY day SINCE -7d UNTIL today ORDER BY day"
    )


def test_orders_by_day_query_rejects_non_positive_days() -> None:
    with pytest.raises(ValueError, match="days must be positive"):
        shopifyql.orders_by_day_query(days=-5)

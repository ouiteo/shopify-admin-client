from graphql_query import Field

from shopify_admin_client.queries import (
    cancel_bulk_operation,
    entity_count_query,
    get_bulk_operation_query,
    get_bulk_sub_query,
    get_metafield_delete_mutation,
    get_metafield_update_mutation,
    get_paginated_query,
    get_subscription_query,
    get_url_redirect_import_mutation,
    get_url_redirect_import_submit_mutation,
    list_active_subscriptions_query,
    product_variants_bulk_reorder_mutation,
    product_variants_bulk_update_mutation,
)
from shopify_admin_client.types import ShopifyEntityCounts
from shopify_admin_client.utils import format_query

#########################
# Webhook Subscriptions #
#########################


#########################
# Metafield Definitions #
#########################


def test_set_metafield_mutation() -> None:
    opeation = get_metafield_update_mutation("TestSetMetafields")

    expected = """
        mutation TestSetMetafields($metafields: [MetafieldsSetInput!]!) {
            metafieldsSet(metafields: $metafields) {
                metafields {
                    namespace
                    key
                    value
                    type
                    compareDigest
                }
                userErrors {
                    field
                    message
                    code
                }
            }
        }
    """
    assert format_query(opeation.render()) == format_query(expected)


def test_delete_metafield_mutation() -> None:
    operation = get_metafield_delete_mutation()

    expected = """
        mutation DeleteMetafields($metafields: [MetafieldIdentifierInput!]!) {
            metafieldsDelete(metafields: $metafields) {
                deletedMetafields {
                    ownerId
                    namespace
                    key
                }
                userErrors {
                    field
                    message
                }
            }
        }
    """
    assert format_query(operation.render()) == format_query(expected)


def test_get_bulk_sub_query_escapes_query_filter() -> None:
    rendered = get_bulk_sub_query("products", [Field(name="id")], 'metafields.my_app.claimed_by:"abc\\d"').render()
    # The inner search must be a valid GraphQL string literal: embedded quotes/backslashes
    # escaped, not passed through raw (which would terminate the string early).
    assert r'query: "metafields.my_app.claimed_by:\"abc\\d\""' in rendered


def test_cancel_bulk_operation() -> None:
    query = cancel_bulk_operation()

    expected = """
        mutation bulkOperationCancel($id: ID!) {
            bulkOperationCancel(id: $id) {
                bulkOperation {
                    id
                    status
                }
                userErrors {
                    field
                    message
                }
            }
        }
    """
    assert format_query(query.render()) == format_query(expected)


def test_get_get_bulk_operation_query() -> None:
    query = get_bulk_operation_query()

    expected = """
        query GetBulkOperation($id: ID!) {
            node(id: $id) {
                ... on BulkOperation {
                    id
                    status
                    errorCode
                    createdAt
                    completedAt
                    objectCount
                    fileSize
                    url
                    partialDataUrl
                    rootObjectCount
                    query
                    type
                }
            }
        }
    """

    assert format_query(query.render()) == format_query(expected)


def test_get_subscription_query() -> None:
    query = get_subscription_query()
    expected = """
        query checkAppSubscription($id: ID!) {
            node(id: $id) {
                ... on AppSubscription {
                    id
                    status
                }
            }
        }
    """
    assert format_query(query.render()) == format_query(expected)


def test_list_active_subscriptions_query() -> None:
    query = list_active_subscriptions_query()
    expected = """
        query listActiveSubscriptions {
            appInstallation {
                activeSubscriptions {
                    id
                    status
                    name
                    test
                    lineItems {
                        id
                        plan {
                            pricingDetails {
                                ... on AppRecurringPricing {
                                    price {
                                        amount
                                        currencyCode
                                    }
                                    interval
                                    discount {
                                        remainingDurationInIntervals
                                        priceAfterDiscount {
                                            amount
                                            currencyCode
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    """
    assert format_query(query.render()) == format_query(expected)


def test_get_url_redirect_import_mutation() -> None:
    query = get_url_redirect_import_mutation()
    expected = """
        mutation urlRedirectImportCreate($url: URL!) {
            urlRedirectImportCreate(url: $url) {
                urlRedirectImport {
                    id
                }
                userErrors {
                    message
                    field
                }
            }
        }
    """
    assert format_query(query.render()) == format_query(expected)


def test_get_url_redirect_import_submit_mutation() -> None:
    query = get_url_redirect_import_submit_mutation()
    expected = """
        mutation RedirectImportSubmit($id: ID!) {
            urlRedirectImportSubmit(id: $id) {
                job {
                    id
                    done
                }
                userErrors {
                    message
                    field
                }
            }
        }
    """
    assert format_query(query.render()) == format_query(expected)


def test_get_paginated_query() -> None:
    expected = """
    query ProductVariantsPaginated($cursor: String $query: String) {
        productVariants(first: 250 after: $cursor query: $query) {
            nodes { id title }
            pageInfo { hasNextPage endCursor }
        }
    }
    """
    query = get_paginated_query("productVariants", [Field(name="id"), "title"])
    assert format_query(query.render()) == format_query(expected)


def test_entity_count_query() -> None:
    assert format_query(entity_count_query(ShopifyEntityCounts.productsCount, search=True).render()) == (
        "query productsCount($query: String) { productsCount(limit: null query: $query) { count } }"
    )


def test_entity_count_query_sends_only_the_arguments_a_count_takes() -> None:
    rendered = format_query(entity_count_query(ShopifyEntityCounts.pendingOrdersCount).render())
    assert rendered == "query pendingOrdersCount { pendingOrdersCount { count } }"


# ================== temp query =========================


def test_product_variants_bulk_update_mutation_declares_allow_partial_updates() -> None:
    rendered = format_query(product_variants_bulk_update_mutation().render())
    assert "$allowPartialUpdates: Boolean" in rendered
    assert "allowPartialUpdates: $allowPartialUpdates" in rendered


def test_product_variants_bulk_reorder_mutation() -> None:
    rendered = format_query(product_variants_bulk_reorder_mutation().render())
    assert "($productId: ID! $positions: [ProductVariantPositionInput!]!)" in rendered
    assert "productVariantsBulkReorder(productId: $productId positions: $positions)" in rendered
    assert "userErrors { code field message }" in rendered

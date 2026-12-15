# shopify-admin-client

[![Build](https://github.com/ouiteo/shopify-admin-client/actions/workflows/build.yml/badge.svg)](https://github.com/ouiteo/shopify-admin-client/actions/workflows/build.yml)
[![PyPI](https://img.shields.io/pypi/v/shopify-admin-client)](https://pypi.org/project/shopify-admin-client/)

An async Python client for Shopify's [Admin GraphQL API](https://shopify.dev/docs/api/admin-graphql). You build queries from fields rather than long strings, and it handles paging, throttling, retries and bulk operations.

```bash
pip install shopify-admin-client
```

```python
import asyncio
from shopify_admin_client import Field, ShopifyClient


async def main() -> None:
    async with ShopifyClient("my-shop", "shpat_...") as client:
        products = await client.fetch(
            "products",
            ["id", "title", Field(name="featuredMedia", fields=["id", "alt"])],
            query="status:active",
        )
        print(len(products), products[0]["title"])


asyncio.run(main())
```

`fetch` reads every page and returns the nodes with just the fields you asked for. It needs Python 3.11 or later, and calls Admin API 2026-10 unless you pass `version`.

## Building queries

Queries are made of the objects in [graphql-query](https://github.com/denisart/graphql-query), which this package re-exports. They're ordinary Python values, so you can share, extend and combine them:

```python
from shopify_admin_client import Argument, Field, InlineFragment, Operation, Query, Variable

money = Field(name="shopMoney", fields=["amount", "currencyCode"])
order_fields = ["id", "name", Field(name="totalPriceSet", fields=[money])]

if include_lines:
    order_fields.append(
        Field(
            name="lineItems",
            arguments=[Argument(name="first", value=50)],
            fields=[Field(name="nodes", fields=["id", "title", "quantity"])],
        )
    )

orders = await client.fetch("orders", order_fields, query="created_at:>2026-01-01", page_size=50)
```

For anything that isn't a top-level list, build the whole operation and pass it to `graphql`:

```python
operation = Operation(
    type="query",
    name="ProductsById",
    variables=[Variable(name="ids", type="[ID!]!")],
    queries=[
        Query(
            name="nodes",
            arguments=[Argument(name="ids", value="$ids")],
            fields=["id", InlineFragment(type="Product", fields=["title", "handle"])],
        )
    ],
)
response = await client.graphql(operation, {"ids": ["gid://shopify/Product/1"]})
print(operation.render())  # the GraphQL it sends
```

`graphql_call_with_pagination` does the same for every page, as long as the operation takes `$cursor`.

## Bulk operations

`fetch_bulk` takes the same fields and search as `fetch`, and suits reads too large to page through. Read nested connections through `edges` and `node`:

```python
from shopify_admin_client.utils import wrap_edges

rows = await client.fetch_bulk("products", ["id", "title", Field(name="variants", fields=wrap_edges(["id", "sku"]))])
```

Each variant comes back as a row of its own, with its product's ID in `__parentId`.

Bulk writes have helpers for products, variants, inventory items, metafields, tags and publishing. They wait for the operation to finish unless you pass `wait=False`:

```python
operation = await client.tags_bulk_add([{"id": "gid://shopify/Product/1", "tags": ["sale"]}], wait=False)
print(operation.id)
```

For other mutations, use `run_bulk_operation_mutation`. Shopify runs five bulk operations of each type at once for each app on a shop. Beyond that you get `BulkQueryInProgress` or `BulkMutationInProgress`.

## ShopifyQL

[ShopifyQL](https://shopify.dev/docs/api/shopifyql) reads Shopify's own analytics, so totals don't have to be added up from orders. It needs the `read_reports` scope.

```python
from shopify_admin_client import shopifyql

result = await client.run_shopifyql(shopifyql.top_products_query(days=30, limit=5))
result = await client.run_shopifyql("FROM sales SHOW total_sales GROUP BY month SINCE -6m")
```

## Recipes

Each is a short, type-checked file to copy from:

| | |
|---|---|
| [Export every variant to CSV](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/export_products.py) | A bulk read with a nested connection |
| [Update prices in bulk](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/update_prices.py) | A bulk write, and finding the rows Shopify refused |
| [Report best sellers](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/sales_report.py) | ShopifyQL, and handling a missing scope |
| [Work with many stores at once](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/many_shops.py) | Concurrency, with failures kept apart |
| [Install an app](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/oauth.py) | OAuth from install request to tokens |
| [Refresh expiring tokens](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/refresh_tokens.py) | `token_refresh_callback` |
| [Receive webhooks](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/webhooks.py) | Subscribing, and checking signatures |

## What else is there

- **Metafields and metaobjects**, including compare-and-set writes
- **Collections:** create, update, duplicate, delete, add or remove products, and reorder
- **Webhooks:** subscriptions over HTTPS, EventBridge and Pub/Sub, and `verify_webhook_hmac` in `shopify_admin_client.utils`
- **OAuth:** the redirect URL, checks for install and callback requests, and code exchange and refresh for expiring offline tokens
- **App subscriptions, URL redirect imports, shop details and access scopes**

## Errors and retries

Errors from Shopify are raised as a `ShopifyClientError`, and network errors come through from [httpx](https://www.python-httpx.org). When a mutation returns `userErrors`, methods raise `UserError`. Two report it in what they return instead: `cancel_bulk_operation` and `compare_and_set_metafields`.

Throttling, server errors and dropped connections are retried with increasing waits, for up to seven attempts. **That includes mutations**, so one that Shopify ran just before the connection dropped can run twice. Collection reorders are the exception: they're only retried when Shopify can't have run them, and otherwise raise `ReorderOutcomeUnknownError`.

If your tokens expire, pass `token_refresh_callback`, an async function that returns a new one. It's called when Shopify answers 401, and the request is sent again.

To send only Shopify's traffic through a proxy, set `SHOPIFY_PROXY`.

## Contributing

See [CONTRIBUTING.md](https://github.com/ouiteo/shopify-admin-client/blob/main/CONTRIBUTING.md). The package is strictly typed, every line and branch is tested, and CI checks each query against the schema Shopify publishes.

Not affiliated with Shopify. MIT licensed.

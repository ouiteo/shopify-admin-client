# shopify-admin-client

[![Build](https://github.com/ouiteo/shopify-admin-client/actions/workflows/build.yml/badge.svg)](https://github.com/ouiteo/shopify-admin-client/actions/workflows/build.yml)
[![PyPI](https://img.shields.io/pypi/v/shopify-admin-client)](https://pypi.org/project/shopify-admin-client/)

An async Python client for Shopify's [Admin GraphQL API](https://shopify.dev/docs/api/admin-graphql). You build queries from fields rather than long strings, and it handles paging, rate limits, retries, bulk operations, file uploads and tokens.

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
        for product in products:
            print(product["title"])


asyncio.run(main())
```

`fetch` reads every page and returns the nodes with just the fields you asked for. Use `client.iterate` with the same arguments to go through them with `async for`, a page at a time.

It needs Python 3.11 or later, and is fully typed. [Getting a token](#tokens) is covered below.

## Why this package

It's for reading and changing a shop's data from Python, and it's only about the Admin GraphQL API. Shopify's own packages do different jobs:

- **[shopifyapp](https://pypi.org/project/shopifyapp/)** is the one Shopify maintains, and is about being a Shopify app. It verifies requests from the admin, extensions, webhooks, Flow and app proxies, and exchanges and refreshes tokens. For the Admin API it has one function, sync or async, which sends a query string and returns the result. Building queries, paging, bulk operations, `userErrors` and query cost limits are left to you.
- **[ShopifyAPI](https://github.com/Shopify/shopify_python_api)**, which shopifyapp replaces, is archived. It was built mainly around the older REST API, and was never async.

This one covers what comes after you have a token: queries made from fields, mutations that mustn't run twice, rate limits, bulk results that need putting back together, and tokens that expire mid-job. That suits standalone apps, background workers, data pipelines and scripts best, and it has the [OAuth flow](#tokens) that apps outside the admin need to install, which shopifyapp doesn't.

It works for embedded apps too, by itself or alongside shopifyapp: let that verify the request and get the token, then pass the token to `ShopifyClient`.

## Queries you can extend

Queries are made of the objects in [graphql-query](https://github.com/denisart/graphql-query), which this package re-exports. They're ordinary Python values, so you can share and combine them:

```python
from shopify_admin_client import Argument, Field, edges

money = Field(name="shopMoney", fields=["amount", "currencyCode"])
order_fields = ("id", "name", Field(name="totalPriceSet", fields=[money]))
line_items = edges("lineItems", ["id", "title", "quantity"], first=50)

orders = await client.fetch("orders", [*order_fields, line_items], query="created_at:>2026-01-01", page_size=50)
```

`fetch` pages through the orders. The connections inside them aren't paged, so each order has its first 50 line items here. Use a bulk operation when you need them all.

Every query this package sends is in `queries`, and `with_fields` adds to one without rewriting it:

```python
from shopify_admin_client import queries, with_fields

operation = with_fields(queries.product_update(), "productUpdate.product", ["handle", "vendor"])
payload = await client.mutate(operation, {"product": {"id": "gid://shopify/Product/1", "vendor": "Acme"}})
```

For anything else, write GraphQL in a string, or build an `Operation`. `graphql` returns Shopify's whole answer:

```python
response = await client.graphql("query Shop { shop { name taxesIncluded } }")
response["data"]["shop"]["name"]
```

| | |
|---|---|
| `graphql` | Run a query or mutation, and get `data` and `extensions` back |
| `mutate` | Run one mutation and get its payload, or a `UserError` if it returned `userErrors` |
| `paginate` | Every node of a query that takes `$cursor`, including one in a nested connection |

Arguments are best passed as variables. To write a value into a query, wrap it in `literal`, which quotes and escapes it: `Argument(name="query", value=literal("status:active"))`.

## Errors

Everything here inherits from `ShopifyClientError`, apart from connection failures, which come from [httpx](https://www.python-httpx.org) as `httpx.TransportError`.

| Error | When | What it has |
|---|---|---|
| `UserError` | A mutation was refused | `user_errors`, `codes` |
| `QueryError` | Shopify answered with GraphQL errors | `errors`, `codes`, and any partial `data` |
| `AccessDeniedError` | A scope or an approval is missing. A `QueryError` | `required_access` |
| `OutcomeUnknownError` | The connection failed once a mutation was sent, so it may have run | |
| `ThrottledError`, `ServerError` | Still failing after every retry. Both are `RetryableError` | `retry_after` |
| `TokenExpiredError` | The access token is no longer accepted | |
| `ShopUnavailableError` | The shop is frozen, locked or gone. A `ResponseError` | `status_code`, `body` |
| `ForbiddenError`, `ResponseError` | Any other HTTP error | `status_code`, `body` |
| `BulkLimitError` | No bulk operation slots are free | |
| `BulkOperationError` | A bulk operation failed, was canceled or ran out of time | `operation` |
| `TokenGrantError` | Shopify wouldn't issue or refresh a token. A `ResponseError` | `needs_authorization` |
| `InvalidRequestError` | A callback or session token doesn't check out | |

```python
try:
    await client.mutate(operation, variables)
except UserError as error:
    if "TAKEN" not in error.codes:
        raise
```

## Retries and rate limits

Throttling, server errors and dropped connections are retried up to six times, with increasing, randomised waits. When Shopify says how long to wait, or the query's cost shows when there'll be room for it, that's how long it waits. If that's over a minute you get the `ThrottledError` straight away.

**A mutation is only retried when Shopify can't have run it.** If the connection drops after it was sent, you get `OutcomeUnknownError` and can check before trying again. When running it twice does no harm, say so and it's retried like a query:

```python
await client.mutate(operation, variables, idempotent=True)
```

The client's own methods already do this where it's safe, such as for adding tags.

`max_retries` and `timeout` are set on the client. `timeout` is for each request. To limit a whole call, retries included, use `asyncio.timeout`:

```python
async with asyncio.timeout(20):
    products = await client.fetch("products", ["id"])
```

## Bulk operations

`fetch_bulk` takes the same fields and search as `fetch`, and suits reads too large to page through. Shopify returns nested nodes as separate rows, and `children` puts them back under their parents, at any depth:

```python
products = await client.fetch_bulk(
    "products",
    ["id", "title", edges("variants", ["id", "sku"]), edges("metafields", ["id", "value"])],
    children={"ProductVariant": "variants", "Metafield": "metafields"},
)
products[0]["variants"][0]["sku"]  # a product with no variants or metafields doesn't have the key
```

That holds everything in memory. To go through results of any size a parent at a time:

```python
from shopify_admin_client import iterate_nested, queries

query = queries.bulk("products", ["id", edges("variants", ["id", "sku"])])
operation = await client.run_bulk_operation_query(query, group_objects=True)
async for product in iterate_nested(client.bulk_results(operation), {"ProductVariant": "variants"}):
    ...
```

`bulk_results` streams the rows, and carries on from where it was if the download drops.

There are bulk writes for products, variants, inventory items, metafields, tags and publishing, and `run_bulk_operation_mutation` runs any other mutation once for each row. It uploads the rows for you. **An operation can complete although some rows were refused**, so check:

```python
rows = [{"id": "gid://shopify/Product/1", "tags": ["sale"]}]
operation = await client.run_bulk_operation_mutation(queries.tags_add(), rows)
for result in await client.bulk_mutation_results(operation):
    if not result["success"]:
        print(rows[result["line_number"]], result["errors"])
```

These wait until the operation finishes, however long that takes: pass `timeout` in seconds to the methods that take it, or use `asyncio.timeout`. With `wait=False` they return at once, and you can call `wait_for_bulk_operation` later or [let a webhook tell you](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/webhooks.py). If you stop waiting for a query, it's canceled, so it doesn't keep one of the five slots Shopify gives each app on a shop. A mutation is left to finish.

## Typed inputs

What you send is typed as well, with the names and fields of Shopify's own inputs, so your type checker finds a misspelt field, a missing ID or an unknown status before Shopify does:

```python
from shopify_admin_client.types import ProductVariantsRow

rows: list[ProductVariantsRow] = [
    {"productId": "gid://shopify/Product/1", "variants": [{"id": "gid://shopify/ProductVariant/1", "price": "9.99"}]}
]
await client.product_variants_bulk_update(rows)
```

They're ordinary dicts when your code runs, and nothing checks them then but Shopify. CI compares them with its published schema.

## Uploading files

`staged_upload` puts a file where Shopify can read it, and returns the URL to give a mutation:

```python
upload = await client.staged_upload("IMAGE", "photo.png", Path("photo.png").read_bytes(), "image/png")
media = [{"originalSource": upload.resource_url, "mediaContentType": "IMAGE"}]
```

## Tokens

| Your app | How it gets a token |
|---|---|
| Embedded in the admin | `auth.exchange_session_token`, with the session token from App Bridge |
| Not embedded | `auth.authorize_url`, then `auth.exchange_code` |
| For stores in your own organization | `auth.client_credentials` |

```python
from shopify_admin_client import auth

token = await auth.client_credentials("my-shop", client_id, client_secret)
async with ShopifyClient("my-shop", token.access_token) as client:
    ...
```

Offline tokens last an hour and come with a refresh token. Pass `token_refresh_callback`, and when Shopify rejects a token the client calls it, once however many requests are waiting, then sends them again. It's given the token that was rejected, so that [processes sharing a store](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/refresh_tokens.py) can tell whether another has already refreshed it. `auth.migrate_to_expiring_token` swaps an older token that doesn't expire.

`auth` also has `verify_session_token`, `verify_webhook`, `verify_install`, `verify_callback` and `missing_scopes`.

## ShopifyQL

[ShopifyQL](https://shopify.dev/docs/api/shopifyql) reads Shopify's own analytics, so totals don't have to be added up from orders. It needs the `read_reports` scope, and approval for protected customer data.

```python
from shopify_admin_client import shopifyql

result = await client.run_shopifyql(shopifyql.top_products_query(days=30, limit=5))
result = await client.run_shopifyql("FROM sales SHOW total_sales GROUP BY month SINCE -6m")
```

## What else is there

- **Metafields and metaobjects**, including compare-and-set writes
- **Collections:** create, update, duplicate, delete, add or remove products, and reorder
- **Webhooks** over HTTPS, EventBridge and Pub/Sub
- **App subscriptions, URL redirect imports, counts, shop details and access scopes**

## Recipes

Each is a short, type-checked file to copy from:

| | |
|---|---|
| [Export every variant to CSV](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/export_products.py) | A bulk read with a nested connection |
| [Update prices in bulk](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/update_prices.py) | A bulk write, and finding the rows Shopify refused |
| [Upload a product image](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/upload_image.py) | Staged uploads, and a mutation of your own |
| [Report best sellers](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/sales_report.py) | ShopifyQL, and handling missing access |
| [Work with many stores at once](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/many_shops.py) | Concurrency, with failures kept apart |
| [Serve an embedded app](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/embedded_app.py) | Session tokens and token exchange |
| [Install an app](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/oauth.py) | OAuth from install request to token |
| [Refresh expiring tokens](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/refresh_tokens.py) | Several processes sharing a store |
| [Receive webhooks](https://github.com/ouiteo/shopify-admin-client/blob/main/examples/webhooks.py) | Checking signatures, and finishing a bulk operation |

## Using it in your app

- **Keep a client open** for as long as you're working with a shop, as it reuses its connections. Share it between tasks, but not between event loops.
- **In a notebook**, `await` works at the top level. In synchronous code, wrap the work in one `asyncio.run`.
- **In tests**, [pytest-httpx](https://github.com/Colin-b/pytest_httpx) can answer in Shopify's place. Retries wait with `asyncio.sleep`, so use `max_retries=0` to see a failure at once.
- **Through a proxy:** pass `proxy`. It's used for the shop, and not for files in Shopify's storage.
- **Logging:** the `shopify_admin_client` logger reports each query's cost and every retry at `DEBUG`. It never logs tokens or data.

## Versions

The client calls Admin API 2026-10, which its queries are checked against. You can pass another `version`, though changing a collection's products needs a recent one. Until 1.0, a minor release may change this package's interface or move to a newer API version, and the release notes will say so.

## Contributing

See [CONTRIBUTING.md](https://github.com/ouiteo/shopify-admin-client/blob/main/CONTRIBUTING.md). The package is strictly typed, every line and branch is tested, and CI checks each query against the schema Shopify publishes.

Not affiliated with Shopify. MIT licensed.

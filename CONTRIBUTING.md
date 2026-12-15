# Contributing

Bug reports and pull requests are welcome. For a larger change, open an issue first so we can agree on it.

You need [uv](https://docs.astral.sh/uv/) and make.

```bash
make deps     # install everything
make lint     # format, and fix what can be fixed
make check    # formatting, lint and strict types
make test     # tests, which have to cover every line and branch
make schema   # check every query and input type against the schema Shopify publishes
```

## Testing against a store

`make live` runs the client against a real development store, and refuses any other kind. The tests create draft products, collections, metafields and so on, and delete them afterwards.

```bash
SHOP=my-dev-shop TOKEN=shpat_... make live
```

The token needs read and write scopes for products, inventory, publications and online store navigation. Counts it has no scope for are skipped. Set `SHOPIFY_PROXY` if the store has to be reached through a proxy. Creating app subscriptions, getting tokens and submitting a redirect import aren't covered.

## Adding a method

Put its query in `queries.py`, built from fields, and `make schema` picks it up. Type what it takes in `types.py`, under the name Shopify gives the input, and that's checked too. Send mutations with `mutate`, and pass `idempotent=True` only if running it twice leaves the store as running it once would. Tests go through `FakeShopify` in `tests/conftest.py`, which answers over HTTP, so they cover what's really sent.

## What belongs here

Things any Shopify app could use. Queries shaped around one app are better built in that app, with `fetch`, `graphql` or a subclass of `ShopifyClient`.

## Moving to a new API version

Change `SHOPIFY_ADMIN_API_VERSION`, then run `make schema` to see what no longer fits or is deprecated, then `make live`.

## Releasing

Merging to `main` updates a draft release. Publishing the draft publishes that version to PyPI.

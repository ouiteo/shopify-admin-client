# Contributing

Bug reports and pull requests are welcome. For a larger change, open an issue first so we can agree on it.

You need [uv](https://docs.astral.sh/uv/) and make.

```bash
make deps     # install everything
make lint     # format, and fix what can be fixed
make check    # formatting, lint and strict types
make test     # tests, which have to cover every line and branch
make schema   # check every query against the schema Shopify publishes
```

## Testing against a store

`make live` runs the client against a real development store, and refuses any other kind. The tests create draft products, collections, metafields and so on, and delete them afterwards.

```bash
SHOP=my-dev-shop TOKEN=shpat_... make live
```

The token needs read and write scopes for products, inventory, publications, metaobjects, metaobject definitions and online store navigation, and read scopes for whatever else the counts cover. Creating app subscriptions, OAuth and submitting a redirect import aren't covered.

## What belongs here

Things any Shopify app could use. Queries shaped around one app are better built in that app, with `fetch`, `graphql` or a subclass of `ShopifyClient`.

## Moving to a new API version

Change `SHOPIFY_ADMIN_API_VERSION`, then run `make schema` to see what no longer fits or is deprecated, then `make live`.

## Releasing

Merging to `main` updates a draft release. Publishing the draft publishes that version to PyPI.

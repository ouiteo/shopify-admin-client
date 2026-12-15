"""Check every query this package builds, and its enums, against the schema Shopify publishes."""

import inspect
import sys
from typing import Any

import httpx
from graphql import (
    ArgumentNode,
    FieldNode,
    GraphQLEnumType,
    GraphQLObjectType,
    GraphQLSchema,
    TypeInfo,
    TypeInfoVisitor,
    Visitor,
    build_client_schema,
    get_introspection_query,
    parse,
    validate,
    visit,
)

from shopify_admin_client import SHOPIFY_ADMIN_API_VERSION, Operation, Query, queries
from shopify_admin_client.types import ShopifyEntityCounts, ShopifyWebhookTopic

URL = f"https://shopify.dev/admin-graphql-direct-proxy/{SHOPIFY_ADMIN_API_VERSION}"

# Something valid for each required argument.
SAMPLES: dict[str, Any] = {
    "entity": "products",
    "fields": ["id"],
    "limit": 5,
    "name": "publishablePublish",
    "query": queries.tags_add_mutation(),
    "staged_upload_path": "tmp/rows.jsonl",
    "sub_query": Query(name="products", fields=["id"]),
}


def operations() -> list[tuple[str, str]]:
    found = []
    for name, build in inspect.getmembers(queries, inspect.isfunction):
        if build.__module__ != queries.__name__ or name == "entity_count_query":
            continue
        required = [p.name for p in inspect.signature(build).parameters.values() if p.default is p.empty]
        built = build(**{argument: SAMPLES[argument] for argument in required})
        found.append((name, built.render() if isinstance(built, Operation) else f"{{ {built.render()} }}"))
    return found + [(count, queries.entity_count_query(count).render()) for count in ShopifyEntityCounts]


class Deprecations(Visitor):
    """Collects the deprecated fields and arguments a query uses.

    graphql-core has a rule for this, but it can't read a schema that came from introspection.
    """

    def __init__(self, types: TypeInfo) -> None:
        super().__init__()
        self.types = types
        self.found: list[str] = []

    def enter_field(self, node: FieldNode, *_: Any) -> None:
        field = self.types.get_field_def()
        if field and field.deprecation_reason:
            self.found.append(f"{node.name.value} is deprecated. {field.deprecation_reason}")

    def enter_argument(self, node: ArgumentNode, *_: Any) -> None:
        argument = self.types.get_argument()
        if argument and argument.deprecation_reason:
            self.found.append(f"{node.name.value} is deprecated. {argument.deprecation_reason}")


def problems_in(schema: GraphQLSchema, text: str) -> list[str]:
    document = parse(text)
    types = TypeInfo(schema)
    deprecations = Deprecations(types)
    visit(document, TypeInfoVisitor(types, deprecations))
    return [error.message for error in validate(schema, document)] + deprecations.found


def main() -> int:
    response = httpx.post(URL, json={"query": get_introspection_query()}, timeout=120)
    response.raise_for_status()
    # Shopify's own deprecations break a rule of the schema check, so only the queries are checked.
    schema = build_client_schema(response.json()["data"], assume_valid=True)
    checked = operations()
    problems = [f"{name}: {problem}" for name, text in checked for problem in problems_in(schema, text)]

    topics = schema.type_map["WebhookSubscriptionTopic"]
    assert isinstance(topics, GraphQLEnumType) and isinstance(schema.query_type, GraphQLObjectType)
    problems += [f"Unknown webhook topic: {topic}" for topic in ShopifyWebhookTopic if topic not in topics.values]
    problems += [f"Missing webhook topic: {topic}" for topic in topics.values if topic not in list(ShopifyWebhookTopic)]

    print(
        "\n".join(problems)
        or f"{len(checked)} queries are valid, with nothing deprecated, in {SHOPIFY_ADMIN_API_VERSION}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

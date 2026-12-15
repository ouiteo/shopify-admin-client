"""Check every query this package builds, and its enums, against the schema Shopify publishes."""

import inspect
import sys
from typing import Any, Literal, get_args, get_origin, get_type_hints, is_typeddict

import httpx
from graphql import (
    ArgumentNode,
    FieldNode,
    GraphQLEnumType,
    GraphQLInputObjectType,
    GraphQLObjectType,
    GraphQLSchema,
    TypeInfo,
    TypeInfoVisitor,
    Visitor,
    build_client_schema,
    get_introspection_query,
    get_named_type,
    is_non_null_type,
    parse,
    validate,
    visit,
)

from shopify_admin_client import SHOPIFY_ADMIN_API_VERSION, queries, types
from shopify_admin_client.types import ShopifyEntityCounts, ShopifyWebhookTopic

URL = f"https://shopify.dev/admin-graphql-direct-proxy/{SHOPIFY_ADMIN_API_VERSION}"

# Something valid for each required argument.
SAMPLES: dict[str, Any] = {"entity": "products", "fields": ["id"], "search": True}


def operations() -> list[tuple[str, str]]:
    found = []
    for name, build in inspect.getmembers(queries, inspect.isfunction):
        if build.__module__ != queries.__name__ or name.startswith("_") or name == "count":
            continue
        required = [p.name for p in inspect.signature(build).parameters.values() if p.default is p.empty]
        built = build(**{argument: SAMPLES[argument] for argument in required})
        found.append((name, built.render()))
    return found + [(count, queries.count(count).render()) for count in ShopifyEntityCounts]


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


def choices(hint: Any) -> set[str]:
    """The values a Literal allows, wherever it is in a type."""
    if get_origin(hint) is Literal:
        return set(get_args(hint))
    return set().union(*[choices(part) for part in get_args(hint)])


def problems_in_input(schema: GraphQLSchema, name: str, ours: Any) -> list[str]:
    """Where an input type differs from Shopify's. Ours can require more, as Shopify's schema is lenient."""
    theirs = schema.type_map.get(name)
    if not isinstance(theirs, GraphQLInputObjectType):
        return [f"Shopify has no input called {name}"]
    hints = get_type_hints(ours)
    current = {key for key, field in theirs.fields.items() if not field.deprecation_reason}
    needed = {key for key, field in theirs.fields.items() if is_non_null_type(field.type)}
    found = [f"{name}.{key} isn't in Shopify's, or is deprecated" for key in hints.keys() - current]
    found += [f"{name}.{key} is missing" for key in current - hints.keys()]
    found += [f"{name}.{key} should be required" for key in needed - ours.__required_keys__]
    for key in hints.keys() & current:
        enum = get_named_type(theirs.fields[key].type)
        if choices(hints[key]) and (not isinstance(enum, GraphQLEnumType) or choices(hints[key]) != set(enum.values)):
            found.append(f"{name}.{key} has other values than Shopify's")
    return found


def main() -> int:
    response = httpx.post(URL, json={"query": get_introspection_query(input_value_deprecation=True)}, timeout=120)
    response.raise_for_status()
    # Shopify's own deprecations break a rule of the schema check, so only the queries are checked.
    schema = build_client_schema(response.json()["data"], assume_valid=True)
    checked = operations()
    problems = [f"{name}: {problem}" for name, text in checked for problem in problems_in(schema, text)]

    topics = schema.type_map["WebhookSubscriptionTopic"]
    assert isinstance(topics, GraphQLEnumType) and isinstance(schema.query_type, GraphQLObjectType)
    problems += [f"Unknown webhook topic: {topic}" for topic in ShopifyWebhookTopic if topic not in topics.values]
    problems += [f"Missing webhook topic: {topic}" for topic in topics.values if topic not in list(ShopifyWebhookTopic)]

    resources = schema.type_map["StagedUploadTargetGenerateUploadResource"]
    assert isinstance(resources, GraphQLEnumType)
    if choices(types.UploadResource) != set(resources.values):
        problems.append("UploadResource has other values than Shopify's")
    inputs = {name: kind for name, kind in vars(types).items() if is_typeddict(kind) and name.endswith("Input")}
    problems += [problem for name, kind in inputs.items() for problem in problems_in_input(schema, name, kind)]

    print(
        "\n".join(problems)
        or f"{len(checked)} queries and {len(inputs)} input types are valid, "
        f"with nothing deprecated, in {SHOPIFY_ADMIN_API_VERSION}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

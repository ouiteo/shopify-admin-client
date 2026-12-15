"""Queries made from Python have to come out as the GraphQL that was meant."""

from enum import Enum
from typing import Any

import pytest
from graphql import parse, print_ast, value_from_ast_untyped
from graphql.language import FieldNode, OperationDefinitionNode

from shopify_admin_client import (
    Argument,
    Field,
    Fragment,
    InlineFragment,
    Operation,
    Query,
    edges,
    literal,
    with_fields,
)


def flat(operation: Operation) -> str:
    return " ".join(print_ast(parse(operation.render())).split())


@pytest.mark.parametrize(
    "value",
    [
        "plain",
        'with "quotes", a \\ and a, comma',
        "line\nbreak and émoji 🎉",
        "",
        None,
        True,
        3,
        1.5,
        [],
        ["a, b", 'c"d'],
        [1, 2],
        [True, None],
        {},
        {"title": "Shirt", "tags": ["a, b"], "seo": {"title": "x, y"}, "empty": {}},
        [{"name": "Size", "values": [{"name": "S"}, {"name": "M"}]}, {"name": "Colour"}],
        [{"a": 1}, {}],
        [[{"a": True}]],
    ],
)
def test_literals_are_read_back_as_they_were(value: Any) -> None:
    operation = Operation(
        queries=[Query(name="x", arguments=[Argument(name="v", value=literal(value))], fields=["id"])]
    )
    definition = parse(operation.render()).definitions[0]
    assert isinstance(definition, OperationDefinitionNode)
    field = definition.selection_set.selections[0]
    assert isinstance(field, FieldNode)
    assert field.arguments
    assert value_from_ast_untyped(field.arguments[0].value) == value


def test_enums_are_not_quoted() -> None:
    class Status(Enum):
        ACTIVE = "ACTIVE"

    assert literal(Status.ACTIVE) == "ACTIVE"
    assert literal([Status.ACTIVE]) == "[ACTIVE]"


def test_edges() -> None:
    query = Query(name="products", fields=["id", edges("variants", ["id"], first=5, query="sku:a")])
    expected = '{ products { id variants(first: 5, query: "sku:a") { edges { node { id } } } } }'
    assert flat(Operation(queries=[query])) == expected


def test_edges_take_any_argument() -> None:
    metafields = edges("metafields", ["value"], keys=["custom.a", "custom.b"], reverse=True)
    rendered = Operation(type="query", queries=[Query(name="products", fields=[metafields])]).render()
    assert 'keys: ["custom.a", "custom.b"]' in rendered
    assert "reverse: true" in rendered


def test_fields_can_be_added_anywhere_without_changing_the_original() -> None:
    nodes = Field(name="nodes", alias="items", fields=["id", InlineFragment(type="Product", fields=["title"])])
    original = Operation(queries=[Query(name="products", fields=[Fragment(name="F", type="X", fields=["id"]), nodes])])
    before = original.render()
    assert "vendor" in with_fields(original, "products.nodes", ["vendor"]).render()
    extended = with_fields(original, "products.items.Product", ["handle", edges("variants", ["id"], first=1)])
    assert "... on Product { title handle variants(first: 1)" in flat(extended)
    assert original.render() == before


@pytest.mark.parametrize("path", ["orders", "products.edges", "products.nodes.id"])
def test_a_path_that_is_not_there_raises(path: str) -> None:
    operation = Operation(queries=[Query(name="products", fields=[Field(name="nodes", fields=["id"])])])
    with pytest.raises(ValueError, match="to extend"):
        with_fields(operation, path, ["title"])

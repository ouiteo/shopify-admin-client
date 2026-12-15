"""Helpers for queries made with graphql-query."""

import json
from collections.abc import Iterable
from enum import Enum
from typing import Any

from graphql_query import Argument, Field, Fragment, InlineFragment, Operation, Query

FieldT = str | Field | InlineFragment | Fragment
FieldsT = Iterable[FieldT]


def edges(name: str, fields: FieldsT, *, first: int | None = None, query: str | None = None, **others: Any) -> Field:
    """A nested connection, such as a product's ``variants``, read through ``edges`` and ``node``.

    Outside bulk operations Shopify needs ``first``, and returns no more than that many. Any other argument the
    connection takes can be passed as well, such as ``keys`` for metafields, and is written as ``literal`` does.
    """
    arguments = {"first": first, "query": query, **others}
    return Field(
        name=name,
        arguments=[Argument(name=key, value=literal(value)) for key, value in arguments.items() if value is not None],
        fields=[Field(name="edges", fields=[Field(name="node", fields=list(fields))])],
    )


def literal(value: Any) -> Any:
    """A Python value written into a query, for ``Argument(name=..., value=literal(...))``.

    graphql-query writes a plain string as it is, which suits variables and enums but not text. This quotes
    text, and turns dicts into input objects. Pass enum values as an ``Enum``. Variables are the better
    choice for anything that changes between calls.
    """
    if value is None:
        return "null"
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, dict):
        # An empty list of arguments would be written as [].
        return [Argument(name=key, value=literal(item)) for key, item in value.items()] or "{}"
    if isinstance(value, list | tuple):
        if value and all(isinstance(item, dict) and item for item in value):
            return [literal(item) for item in value]
        # graphql-query splits strings in lists at commas, so lists are written out here.
        return _inline(value)
    return value


def _inline(value: Any) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {_inline(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list | tuple):
        return f"[{', '.join(_inline(item) for item in value)}]"
    if isinstance(value, bool):
        return str(value).lower()
    return str(literal(value))


def with_fields(operation: Operation, path: str, fields: FieldsT) -> Operation:
    """A copy of an operation that reads more fields.

    ``path`` is where to add them, as names separated by dots, such as ``"products.nodes"``. An inline
    fragment goes by its type. The original isn't changed, so queries can be shared and extended freely::

        with_fields(queries.shop(), "shop", ["taxesIncluded"])
    """
    copy = operation.model_copy(deep=True)
    level: list[Any] = list(copy.queries)
    target: Any = None
    for name in path.split("."):
        target = next((item for item in level if name in _names(item)), None)
        if target is None:
            raise ValueError(f"There is no {name!r} to extend in {path!r}")
        level = target.fields
    target.fields = [*target.fields, *fields]
    return copy


def _names(item: Query | FieldT) -> set[str | None]:
    if isinstance(item, InlineFragment):
        return {item.type}
    return set() if isinstance(item, str | Fragment) else {item.name, item.alias}

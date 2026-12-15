"""Working with bulk operations and their results."""

from collections.abc import AsyncIterable, AsyncIterator, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NotRequired, TypedDict

from ._utils import user_errors

BulkType = Literal["QUERY", "MUTATION"]


@dataclass(frozen=True)
class BulkOperation:
    """The state of a bulk operation.

    ``url`` is where its results are, for a week. It's None until the operation completes, and stays None if
    there was nothing to return. An operation that failed or was canceled may have ``partial_data_url``. A
    canceled mutation can have changed things without saying so in either.
    """

    id: str
    type: BulkType
    status: str
    error_code: str | None = None
    object_count: int = 0
    url: str | None = None
    partial_data_url: str | None = None
    completed_at: datetime | None = None

    @property
    def finished(self) -> bool:
        return self.status in ("COMPLETED", "FAILED", "CANCELED", "EXPIRED")

    @classmethod
    def from_node(cls, node: Mapping[str, Any]) -> "BulkOperation":
        return cls(
            id=node["id"],
            type=node["type"],
            status=node["status"],
            error_code=node["errorCode"],
            object_count=int(node["objectCount"]),
            url=node["url"],
            partial_data_url=node["partialDataUrl"],
            completed_at=datetime.fromisoformat(node["completedAt"]) if node["completedAt"] else None,
        )


class BulkMutationResult(TypedDict):
    """What happened to one row of a bulk mutation.

    ``line_number`` is the row's index in what was sent. Results don't come back in order.
    """

    line_number: NotRequired[int]
    success: bool
    errors: list[dict[str, Any]]
    output: dict[str, Any]


def parse_bulk_mutation_results(rows: Iterable[dict[str, Any]]) -> list[BulkMutationResult]:
    """Make sense of a bulk mutation's results. An operation can complete although rows in it were refused."""
    results = []
    for row in rows:
        data: dict[str, Any] = row.get("data") or {}
        errors = list(row.get("errors") or [])
        for payload in data.values():
            errors += user_errors(payload or {})
        result: BulkMutationResult = {"success": not errors, "errors": errors, "output": data}
        if "__lineNumber" in row:
            result["line_number"] = row["__lineNumber"]
        results.append(result)
    return results


def nest_rows(rows: Iterable[dict[str, Any]], children: Mapping[str, str]) -> list[dict[str, Any]]:
    """Put a bulk query's rows back together, so each parent holds its children.

    Shopify writes the nodes of nested connections as rows of their own, which name their parent in
    ``__parentId``. ``children`` says which key to list each type under::

        nest_rows(rows, {"ProductVariant": "variants", "Metafield": "metafields"})

    A row's type is its ``__typename``, or else comes from its ``id``, so read one of them in every nested
    connection. Parents and children can come in any order and nest to any depth, and a child of several
    parents goes under each. Repeated rows, which large exports have, are dropped. A parent with no children
    of a type doesn't get the key.

    Raises ``ValueError`` rather than lose a row it can't place.
    """
    seen: set[tuple[str | None, str, str]] = set()
    roots: list[dict[str, Any]] = []
    parents: dict[str, list[dict[str, Any]]] = {}
    nested: list[tuple[str, str, dict[str, Any]]] = []
    for row in rows:
        node = dict(row)
        parent_id = node.pop("__parentId", None)
        kind = node.get("__typename") or _type_in(node.get("id"))
        if node_id := node.get("id"):
            if (parent_id, kind, node_id) in seen:
                continue
            seen.add((parent_id, kind, node_id))
            parents.setdefault(node_id, []).append(node)
        if parent_id is None:
            roots.append(node)
        elif kind not in children:
            raise ValueError(f"children has no key for {kind or 'a row with no id or __typename'}")
        else:
            nested.append((parent_id, children[kind], node))
    for parent_id, key, node in nested:
        if parent_id not in parents:
            raise ValueError(f"{parent_id} isn't among the rows. Read the id of everything that has children")
        for parent in parents[parent_id]:
            parent.setdefault(key, []).append(node)
    return roots


async def iterate_nested(
    rows: AsyncIterable[dict[str, Any]], children: Mapping[str, str]
) -> AsyncIterator[dict[str, Any]]:
    """``nest_rows`` one parent at a time, for results too big for memory.

    The operation must have run with ``group_objects=True``, which writes children straight after their parent.
    Only repeats within one parent are dropped.
    """
    family: list[dict[str, Any]] = []
    async for row in rows:
        if "__parentId" not in row and family:
            for parent in nest_rows(family, children):
                yield parent
            family = []
        family.append(row)
    for parent in nest_rows(family, children):
        yield parent


def _type_in(gid: Any) -> str:
    """``Product`` from ``gid://shopify/Product/1``."""
    parts = str(gid or "").split("/")
    return parts[-2] if len(parts) > 2 else ""

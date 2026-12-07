from typing import Annotated, Literal

from pydantic import Discriminator, Field, JsonValue, Tag

from cognite_query_lab.domain.base import DomainModel
from cognite_query_lab.domain.filters import Filter
from cognite_query_lab.domain.references import PropertyPath, SourceReference, ViewReference

Direction = Literal["outwards", "inwards"]
ChainTo = Literal["source", "destination"]


class Sort(DomainModel):
    property: PropertyPath
    direction: Literal["ascending", "descending"] | None = None
    nulls_first: bool | None = None


class Through(DomainModel):
    source: SourceReference
    identifier: str


class NodeExpression(DomainModel):
    from_: str | None = Field(default=None, alias="from")
    filter: Filter | None = None
    through: Through | None = None
    direction: Direction | None = None
    chain_to: ChainTo | None = None


class EdgeExpression(DomainModel):
    from_: str | None = Field(default=None, alias="from")
    filter: Filter | None = None
    node_filter: Filter | None = None
    termination_filter: Filter | None = None
    max_distance: int | None = None
    direction: Direction | None = None
    limit_each: int | None = None
    chain_to: ChainTo | None = None


class NodeResultSet(DomainModel):
    nodes: NodeExpression
    sort: list[Sort] | None = None
    limit: int | None = None


class EdgeResultSet(DomainModel):
    edges: EdgeExpression
    sort: list[Sort] | None = None
    post_sort: list[Sort] | None = None
    limit: int | None = None


def _result_set_kind(value: object) -> str | None:
    if isinstance(value, NodeResultSet):
        return "nodes"
    if isinstance(value, EdgeResultSet):
        return "edges"
    if isinstance(value, dict):
        kinds = [kind for kind in ("nodes", "edges") if kind in value]
        return kinds[0] if len(kinds) == 1 else None
    return None


ResultSetExpression = Annotated[
    Annotated[NodeResultSet, Tag("nodes")] | Annotated[EdgeResultSet, Tag("edges")],
    Discriminator(
        _result_set_kind,
        custom_error_type="invalid_result_set",
        custom_error_message="Result set expression must have exactly one of 'nodes' or 'edges'",
    ),
]


class SourceSelector(DomainModel):
    source: ViewReference
    properties: list[str]


class Select(DomainModel):
    sources: list[SourceSelector] | None = None
    sort: list[Sort] | None = None
    limit: int | None = None


class Query(DomainModel):
    with_: dict[str, ResultSetExpression] = Field(alias="with")
    select: dict[str, Select]
    parameters: dict[str, JsonValue] | None = None
    cursors: dict[str, str] | None = None
    include_typing: bool | None = None

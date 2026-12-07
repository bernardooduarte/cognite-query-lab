import json
from collections.abc import Iterator
from dataclasses import dataclass

from cognite_query_lab.domain.filters import (
    AndFilter,
    Bounds,
    ContainsAllFilter,
    ContainsAnyFilter,
    EqualsFilter,
    ExistsFilter,
    Filter,
    HasDataFilter,
    InFilter,
    InstanceReferencesFilter,
    MatchAllFilter,
    NestedFilter,
    NotFilter,
    OrFilter,
    OverlapsFilter,
    ParameterReference,
    PrefixFilter,
    RangeFilter,
)
from cognite_query_lab.domain.issues import JsonPath
from cognite_query_lab.domain.query import (
    DEFAULT_CHAIN_TO,
    DEFAULT_LIMIT,
    EdgeResultSet,
    NodeResultSet,
    Query,
    ResultSet,
    Select,
    Sort,
)
from cognite_query_lab.domain.references import (
    ContainerReference,
    PropertyPath,
    ViewReference,
)


@dataclass(frozen=True)
class Block:
    path: JsonPath
    text: str


@dataclass(frozen=True)
class RenderedCode:
    code: str | None
    unsupported: list[JsonPath]
    notes: list[str]


def describe_property(path: PropertyPath) -> str:
    match path:
        case [space, source, identifier]:
            return f"{space}:{source}.{identifier}"
    return ".".join(path)


def describe_view(view: ViewReference) -> str:
    return f"{view.space}:{view.external_id}/{view.version}"


def _source_id(source: ViewReference | ContainerReference) -> str:
    if isinstance(source, ViewReference):
        return describe_view(source)
    return f"{source.space}:{source.external_id}"


def describe_source(source: ViewReference | ContainerReference) -> str:
    return f"{source.type} {_source_id(source)}"


def describe_value(value: object) -> str:
    if isinstance(value, ParameterReference):
        return f"${value.parameter}"
    return json.dumps(value)


def _describe_bounds(bounds: Bounds) -> str:
    parts = [
        f"{operator} {describe_value(value)}"
        for operator, value in (
            (">", bounds.gt),
            (">=", bounds.gte),
            ("<", bounds.lt),
            ("<=", bounds.lte),
        )
        if value is not None
    ]
    return " and ".join(parts)


def _describe_operand(node: Filter) -> str:
    text = describe_filter(node)
    return f"({text})" if isinstance(node, AndFilter | OrFilter) else text


def describe_filter(node: Filter) -> str:
    match node:
        case EqualsFilter(equals=spec):
            return f"{describe_property(spec.property)} = {describe_value(spec.value)}"
        case InFilter(in_=spec):
            return f"{describe_property(spec.property)} in {describe_value(spec.values)}"
        case RangeFilter(range=spec):
            return f"{describe_property(spec.property)} {_describe_bounds(spec)}"
        case OverlapsFilter(overlaps=spec):
            start = describe_property(spec.start_property)
            end = describe_property(spec.end_property)
            return f"the range from {start} to {end} overlaps {_describe_bounds(spec)}"
        case PrefixFilter(prefix=spec):
            return f"{describe_property(spec.property)} starts with {describe_value(spec.value)}"
        case ExistsFilter(exists=spec):
            return f"{describe_property(spec.property)} exists"
        case ContainsAnyFilter(contains_any=spec):
            return (
                f"{describe_property(spec.property)} contains any of {describe_value(spec.values)}"
            )
        case ContainsAllFilter(contains_all=spec):
            return (
                f"{describe_property(spec.property)} contains all of {describe_value(spec.values)}"
            )
        case HasDataFilter(has_data=sources):
            return "has data in " + ", ".join(describe_source(source) for source in sources)
        case NestedFilter(nested=spec):
            scope = describe_property(spec.scope)
            return f"{scope} points to a node where {describe_filter(spec.filter)}"
        case InstanceReferencesFilter(instance_references=references):
            ids = ", ".join(
                f"{reference.space}:{reference.external_id}" for reference in references
            )
            return f"is one of {ids}"
        case MatchAllFilter():
            return "matches every instance"
        case AndFilter(and_=children):
            return " and ".join(_describe_operand(child) for child in children)
        case OrFilter(or_=children):
            return " or ".join(_describe_operand(child) for child in children)
        case NotFilter(not_=child):
            return f"not ({describe_filter(child)})"
    raise TypeError(f"filter not described: {type(node).__name__}")


def _describe_sort(items: list[Sort]) -> str:
    return ", ".join(
        f"{describe_property(item.property)} {item.direction or 'ascending'}" for item in items
    )


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _limit_sentence(result_set: ResultSet, noun: str) -> str:
    if result_set.limit is None:
        return f"Returns at most {_plural(DEFAULT_LIMIT, noun)} (API default)."
    return f"Returns at most {_plural(result_set.limit, noun)}."


def _default_note(value: object) -> str:
    return " (API default)" if value is None else ""


class _QueryDescriber:
    def __init__(self, query: Query) -> None:
        self._query = query

    def blocks(self) -> Iterator[Block]:
        query = self._query
        for name, result_set in query.with_.items():
            yield Block(("with", name), self._describe_result_set(name, result_set))
        for name, select in query.select.items():
            yield Block(("select", name), self._describe_select(name, select))
        for name, value in (query.parameters or {}).items():
            reference = json.dumps({"parameter": name})
            text = f"Parameter '{name}' is {json.dumps(value)}; filters refer to it as {reference}."
            yield Block(("parameters", name), text)
        for name in query.cursors or {}:
            yield Block(("cursors", name), f"Continues '{name}' from a previous page.")
        if query.include_typing:
            yield Block(("includeTyping",), "Asks for property type information in the response.")

    def _describe_result_set(self, name: str, result_set: NodeResultSet | EdgeResultSet) -> str:
        if isinstance(result_set, NodeResultSet):
            sentences = self._describe_nodes(result_set)
        else:
            sentences = self._describe_edges(result_set)
        if name not in self._query.select:
            sentences.append("Not selected, so its instances are only used by other result sets.")
        return " ".join(sentences)

    def _describe_nodes(self, result_set: NodeResultSet) -> list[str]:
        nodes = result_set.nodes
        sentences = [self._node_origin(result_set)]
        if nodes.filter is not None:
            sentences.append(f"Keeps nodes where {describe_filter(nodes.filter)}.")
        if result_set.sort:
            sentences.append(f"Sorted by {_describe_sort(result_set.sort)}.")
        sentences.append(_limit_sentence(result_set, "node"))
        return sentences

    def _node_origin(self, result_set: NodeResultSet) -> str:
        nodes = result_set.nodes
        if nodes.from_ is None:
            return "Node result set over all nodes."
        if nodes.through is not None:
            relation = f"{_source_id(nodes.through.source)}.{nodes.through.identifier}"
            direction = f"{nodes.effective_direction}{_default_note(nodes.direction)}"
            return (
                f"Node result set reached from '{nodes.from_}' through the direct relation "
                f"{relation}, direction {direction}."
            )
        source = self._query.with_.get(nodes.from_)
        if isinstance(source, EdgeResultSet):
            outwards = source.edges.effective_direction == "outwards"
            destination = (nodes.chain_to or DEFAULT_CHAIN_TO) == "destination"
            end = "end" if outwards == destination else "start"
            return f"Node result set made of the {end} nodes of the edges in '{nodes.from_}'."
        return f"Node result set that chains from '{nodes.from_}'."

    def _describe_edges(self, result_set: EdgeResultSet) -> list[str]:
        edges = result_set.edges
        if edges.from_ is None:
            sentences = ["Edge result set that does not start from another result set."]
        else:
            hops = (
                "with no hop limit"
                if edges.max_distance is None
                else f"up to {_plural(edges.max_distance, 'hop')}"
            )
            sentences = [
                f"Edge result set that follows edges {edges.effective_direction}"
                f"{_default_note(edges.direction)} from '{edges.from_}', {hops}."
            ]
        if edges.filter is not None:
            sentences.append(f"Keeps edges where {describe_filter(edges.filter)}.")
        if edges.node_filter is not None:
            sentences.append(
                "The node on the other side of each edge must match: "
                f"{describe_filter(edges.node_filter)}."
            )
        if edges.termination_filter is not None:
            sentences.append(
                f"Does not traverse beyond nodes where {describe_filter(edges.termination_filter)}."
            )
        if edges.limit_each is not None:
            sentences.append(
                f"Returns at most {_plural(edges.limit_each, 'edge')} for each node in "
                f"'{edges.from_}'."
            )
        if result_set.sort:
            sentences.append(f"Sorted by {_describe_sort(result_set.sort)}.")
        if result_set.post_sort:
            sentences.append(
                f"Sorted after the traversal by {_describe_sort(result_set.post_sort)}."
            )
        sentences.append(_limit_sentence(result_set, "edge"))
        return sentences

    @staticmethod
    def _describe_select(name: str, select: Select) -> str:
        parts = [
            ("all properties" if "*" in selector.properties else ", ".join(selector.properties))
            + f" from view {describe_view(selector.source)}"
            for selector in select.sources or []
        ]
        if parts:
            sentences = [f"Returns the instances of '{name}' with {' and '.join(parts)}."]
        else:
            sentences = [f"Returns the instances of '{name}' without properties."]
        if select.sort:
            sentences.append(f"Sorted by {_describe_sort(select.sort)}.")
        if select.limit is not None:
            sentences.append(f"At most {select.limit} of them are returned.")
        return " ".join(sentences)


def describe_query(query: Query) -> list[Block]:
    return list(_QueryDescriber(query).blocks())

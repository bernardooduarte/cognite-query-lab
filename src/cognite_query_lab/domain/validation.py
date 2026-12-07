from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

from cognite_query_lab.domain.filters import (
    AndFilter,
    Bounds,
    ContainsAllFilter,
    ContainsAnyFilter,
    EqualsFilter,
    Filter,
    InFilter,
    NestedFilter,
    NotFilter,
    OrFilter,
    OverlapsFilter,
    ParameterReference,
    PrefixFilter,
    RangeFilter,
)
from cognite_query_lab.domain.issues import Issue, JsonPath, Rule, Severity
from cognite_query_lab.domain.query import (
    MAX_LIMIT,
    EdgeExpression,
    EdgeResultSet,
    NodeExpression,
    NodeResultSet,
    Query,
    ResultSetExpression,
)

Check = Callable[[Query], Iterator[Issue]]


def _node_sets(query: Query) -> Iterator[tuple[str, NodeResultSet]]:
    for name, result_set in query.with_.items():
        if isinstance(result_set, NodeResultSet):
            yield name, result_set


def _edge_sets(query: Query) -> Iterator[tuple[str, EdgeResultSet]]:
    for name, result_set in query.with_.items():
        if isinstance(result_set, EdgeResultSet):
            yield name, result_set


def _expressions(query: Query) -> Iterator[tuple[str, str, NodeExpression | EdgeExpression]]:
    for name, result_set in query.with_.items():
        if isinstance(result_set, NodeResultSet):
            yield name, "nodes", result_set.nodes
        else:
            yield name, "edges", result_set.edges


def _resolve(query: Query, name: str | None) -> ResultSetExpression | None:
    return query.with_.get(name) if name is not None else None


def check_through_required(query: Query) -> Iterator[Issue]:
    for name, result_set in _node_sets(query):
        nodes = result_set.nodes
        if isinstance(_resolve(query, nodes.from_), NodeResultSet) and nodes.through is None:
            yield Issue(
                severity=Severity.ERROR,
                path=("with", name, "nodes", "through"),
                rule=Rule.THROUGH_REQUIRED,
                message=f"through is required when 'from' refers to the node result set "
                f"'{nodes.from_}'",
            )


def check_chain_to_without_edge_source(query: Query) -> Iterator[Issue]:
    for name, kind, expression in _expressions(query):
        if expression.chain_to is None:
            continue
        if not isinstance(_resolve(query, expression.from_), EdgeResultSet):
            yield Issue(
                severity=Severity.WARNING,
                path=("with", name, kind, "chainTo"),
                rule=Rule.CHAIN_TO_WITHOUT_EDGE_SOURCE,
                message="chainTo has no effect unless 'from' refers to an edge result set",
            )


def check_limit_each_without_effect(query: Query) -> Iterator[Issue]:
    for name, result_set in _edge_sets(query):
        edges = result_set.edges
        if edges.limit_each is None:
            continue
        if edges.from_ is None or edges.max_distance != 1:
            yield Issue(
                severity=Severity.WARNING,
                path=("with", name, "edges", "limitEach"),
                rule=Rule.LIMIT_EACH_WITHOUT_EFFECT,
                message="limitEach only has an effect together with 'from' and maxDistance=1",
            )


def check_limit_out_of_range(query: Query) -> Iterator[Issue]:
    for name, result_set in query.with_.items():
        limit = result_set.limit
        if limit is not None and not 1 <= limit <= MAX_LIMIT:
            yield Issue(
                severity=Severity.ERROR,
                path=("with", name, "limit"),
                rule=Rule.LIMIT_OUT_OF_RANGE,
                message=f"limit must be between 1 and {MAX_LIMIT}, got {limit}",
            )


ValueKind = Literal["any", "list", "range"]

EXPECTED_VALUE = {"list": "a list", "range": "a string or a number"}


@dataclass(frozen=True)
class _ParameterUse:
    path: JsonPath
    operator: str
    kind: ValueKind
    name: str


def _filters(query: Query) -> Iterator[tuple[JsonPath, Filter]]:
    for name, kind, expression in _expressions(query):
        candidates: dict[str, Filter | None] = {"filter": expression.filter}
        if isinstance(expression, EdgeExpression):
            candidates["nodeFilter"] = expression.node_filter
            candidates["terminationFilter"] = expression.termination_filter
        for key, candidate in candidates.items():
            if candidate is not None:
                yield ("with", name, kind, key), candidate


def _value_use(
    value: object, path: JsonPath, operator: str, kind: ValueKind
) -> Iterator[_ParameterUse]:
    if isinstance(value, ParameterReference):
        yield _ParameterUse(path, operator, kind, value.parameter)


def _bound_uses(bounds: Bounds, path: JsonPath, operator: str) -> Iterator[_ParameterUse]:
    for key, value in (
        ("gt", bounds.gt),
        ("gte", bounds.gte),
        ("lt", bounds.lt),
        ("lte", bounds.lte),
    ):
        yield from _value_use(value, (*path, key), operator, "range")


def _parameter_uses(node: Filter, path: JsonPath) -> Iterator[_ParameterUse]:
    match node:
        case EqualsFilter(equals=spec):
            yield from _value_use(spec.value, (*path, "equals", "value"), "equals", "any")
        case PrefixFilter(prefix=spec):
            yield from _value_use(spec.value, (*path, "prefix", "value"), "prefix", "any")
        case InFilter(in_=spec):
            yield from _value_use(spec.values, (*path, "in", "values"), "in", "list")
        case ContainsAnyFilter(contains_any=spec):
            yield from _value_use(
                spec.values, (*path, "containsAny", "values"), "containsAny", "list"
            )
        case ContainsAllFilter(contains_all=spec):
            yield from _value_use(
                spec.values, (*path, "containsAll", "values"), "containsAll", "list"
            )
        case RangeFilter(range=spec):
            yield from _bound_uses(spec, (*path, "range"), "range")
        case OverlapsFilter(overlaps=spec):
            yield from _bound_uses(spec, (*path, "overlaps"), "overlaps")
        case AndFilter(and_=children):
            for index, child in enumerate(children):
                yield from _parameter_uses(child, (*path, "and", index))
        case OrFilter(or_=children):
            for index, child in enumerate(children):
                yield from _parameter_uses(child, (*path, "or", index))
        case NotFilter(not_=child):
            yield from _parameter_uses(child, (*path, "not"))
        case NestedFilter(nested=spec):
            yield from _parameter_uses(spec.filter, (*path, "nested", "filter"))


def _fits(value: JsonValue, kind: ValueKind) -> bool:
    if kind == "list":
        return isinstance(value, list)
    if kind == "range":
        return isinstance(value, str | int | float) and not isinstance(value, bool)
    return True


def check_parameters(query: Query) -> Iterator[Issue]:
    parameters = query.parameters or {}
    for root, node in _filters(query):
        for use in _parameter_uses(node, root):
            if use.name not in parameters:
                yield Issue(
                    severity=Severity.ERROR,
                    path=use.path,
                    rule=Rule.UNKNOWN_PARAMETER,
                    message=f"parameter '{use.name}' is not defined in 'parameters'",
                )
                continue
            value = parameters[use.name]
            if not _fits(value, use.kind):
                yield Issue(
                    severity=Severity.ERROR,
                    path=use.path,
                    rule=Rule.PARAMETER_TYPE_MISMATCH,
                    message=f"parameter '{use.name}' is used by '{use.operator}' and must be "
                    f"{EXPECTED_VALUE[use.kind]}, got {type(value).__name__}",
                )


def check_cursor_with_custom_sort(query: Query) -> Iterator[Issue]:
    for name in query.cursors or {}:
        result_set = query.with_.get(name)
        if result_set is not None and result_set.sort:
            yield Issue(
                severity=Severity.WARNING,
                path=("cursors", name),
                rule=Rule.CURSOR_WITH_CUSTOM_SORT,
                message=f"cursor on '{name}' combined with a custom sort only works if the sort "
                "is backed by a cursorable index",
            )


def check_sort_on_recursive_traversal(query: Query) -> Iterator[Issue]:
    for name, result_set in _edge_sets(query):
        if result_set.sort and result_set.edges.max_distance != 1:
            yield Issue(
                severity=Severity.WARNING,
                path=("with", name, "sort"),
                rule=Rule.SORT_ON_RECURSIVE_TRAVERSAL,
                message="use postSort to sort a recursive edge traversal; "
                "sort only applies as expected with maxDistance=1",
            )


def check_inwards_direct_relation(query: Query) -> Iterator[Issue]:
    for name, result_set in _node_sets(query):
        nodes = result_set.nodes
        if nodes.through is not None and nodes.effective_direction == "inwards":
            yield Issue(
                severity=Severity.WARNING,
                path=("with", name, "nodes", "through"),
                rule=Rule.INWARDS_DIRECT_RELATION,
                message=f"inwards traversal of '{nodes.through.identifier}' cannot run on /query "
                "if the direct relation is a list (targetsList=true); use /search for that case",
            )


def check_unused_result_set(query: Query) -> Iterator[Issue]:
    chained = {expression.from_ for _, _, expression in _expressions(query)}
    for name in query.with_:
        if name not in chained and name not in query.select:
            yield Issue(
                severity=Severity.WARNING,
                path=("with", name),
                rule=Rule.UNUSED_RESULT_SET,
                message=f"result set '{name}' is neither selected nor used as 'from'; "
                "it is not run but still adds query processing overhead",
            )


def check_unknown_result_set(query: Query) -> Iterator[Issue]:
    for name, kind, expression in _expressions(query):
        if expression.from_ is not None and expression.from_ not in query.with_:
            yield Issue(
                severity=Severity.ERROR,
                path=("with", name, kind, "from"),
                rule=Rule.UNKNOWN_RESULT_SET,
                message=f"'from' refers to '{expression.from_}', which is not defined in 'with'",
            )
    for name in query.cursors or {}:
        if name not in query.with_:
            yield Issue(
                severity=Severity.ERROR,
                path=("cursors", name),
                rule=Rule.UNKNOWN_RESULT_SET,
                message=f"cursor refers to '{name}', which is not defined in 'with'",
            )


def _from_of(query: Query, name: str) -> str | None:
    result_set = query.with_[name]
    if isinstance(result_set, NodeResultSet):
        return result_set.nodes.from_
    return result_set.edges.from_


def _cycle_through(query: Query, start: str) -> list[str] | None:
    chain = [start]
    current = _from_of(query, start)
    while current is not None and current in query.with_:
        if current == start:
            return [*chain, start]
        if current in chain:
            return None
        chain.append(current)
        current = _from_of(query, current)
    return None


def check_circular_reference(query: Query) -> Iterator[Issue]:
    for name, kind, _ in _expressions(query):
        cycle = _cycle_through(query, name)
        if cycle is not None:
            yield Issue(
                severity=Severity.ERROR,
                path=("with", name, kind, "from"),
                rule=Rule.CIRCULAR_REFERENCE,
                message=f"result set '{name}' depends on itself: {' -> '.join(cycle)}",
            )


CHECKS: tuple[Check, ...] = (
    check_unknown_result_set,
    check_circular_reference,
    check_through_required,
    check_chain_to_without_edge_source,
    check_limit_each_without_effect,
    check_limit_out_of_range,
    check_parameters,
    check_cursor_with_custom_sort,
    check_sort_on_recursive_traversal,
    check_inwards_direct_relation,
    check_unused_result_set,
)


def validate_query(query: Query) -> list[Issue]:
    return [issue for check in CHECKS for issue in check(query)]

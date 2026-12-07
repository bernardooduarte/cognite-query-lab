import base64
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import JsonValue

from cognite_query_lab.domain.filters import (
    AndFilter,
    EqualsFilter,
    Filter,
    HasDataFilter,
    InFilter,
    NotFilter,
    OrFilter,
    ParameterReference,
    PrefixFilter,
)
from cognite_query_lab.domain.issues import JsonPath
from cognite_query_lab.domain.query import (
    DEFAULT_CHAIN_TO,
    ChainTo,
    Direction,
    EdgeExpression,
    NodeResultSet,
    Query,
    Select,
)
from cognite_query_lab.domain.references import (
    ContainerReference,
    InstanceId,
    PropertyPath,
    ViewReference,
)
from cognite_query_lab.domain.results import (
    EdgeInstance,
    Instance,
    NodeInstance,
    PropertyValues,
    QueryResult,
)

ContainerId = tuple[str, str]
ViewId = tuple[str, str, str]
InstanceKey = tuple[str, str]
ContainerData = Mapping[ContainerId, Mapping[str, JsonValue]]

SIMULATED_VERSION = 1
SIMULATED_TIME = 1_704_067_200_000


@dataclass(frozen=True)
class StoredNode:
    space: str
    external_id: str
    type: InstanceId | None = None
    data: ContainerData = field(default_factory=dict)


@dataclass(frozen=True)
class StoredEdge:
    space: str
    external_id: str
    type: InstanceId
    start_node: InstanceId
    end_node: InstanceId
    data: ContainerData = field(default_factory=dict)


StoredInstance = StoredNode | StoredEdge


@dataclass(frozen=True)
class Graph:
    nodes: Sequence[StoredNode]
    edges: Sequence[StoredEdge]
    views: Mapping[ViewId, ContainerId]


class UnsupportedQueryError(Exception):
    def __init__(self, paths: list[JsonPath]) -> None:
        listed = ", ".join(".".join(str(part) for part in path) for path in paths)
        super().__init__(f"not simulated by the in-memory adapter: {listed}")
        self.paths = paths


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"offset:{offset}".encode()).decode()


def decode_cursor(cursor: str) -> int:
    try:
        prefix, _, offset = base64.urlsafe_b64decode(cursor.encode()).decode().partition(":")
        if prefix == "offset":
            return int(offset)
    except ValueError:
        pass
    raise ValueError(f"invalid cursor: {cursor!r}")


def _unsupported_in_filter(node: Filter, path: JsonPath) -> Iterator[JsonPath]:
    match node:
        case AndFilter(and_=children):
            for index, child in enumerate(children):
                yield from _unsupported_in_filter(child, (*path, "and", index))
        case OrFilter(or_=children):
            for index, child in enumerate(children):
                yield from _unsupported_in_filter(child, (*path, "or", index))
        case NotFilter(not_=child):
            yield from _unsupported_in_filter(child, (*path, "not"))
        case EqualsFilter() | InFilter() | PrefixFilter() | HasDataFilter():
            return
        case _:
            yield (*path, next(iter(node.to_dict())))


def find_unsupported(query: Query) -> list[JsonPath]:
    paths: list[JsonPath] = []
    for name, result_set in query.with_.items():
        base: JsonPath = ("with", name)
        if result_set.sort:
            paths.append((*base, "sort"))
        if isinstance(result_set, NodeResultSet):
            nodes = result_set.nodes
            if nodes.filter is not None:
                paths.extend(_unsupported_in_filter(nodes.filter, (*base, "nodes", "filter")))
            if nodes.through is not None:
                paths.append((*base, "nodes", "through"))
            continue
        edges = result_set.edges
        if result_set.post_sort:
            paths.append((*base, "postSort"))
        if edges.filter is not None:
            paths.extend(_unsupported_in_filter(edges.filter, (*base, "edges", "filter")))
        for key, value in (
            ("nodeFilter", edges.node_filter),
            ("terminationFilter", edges.termination_filter),
            ("limitEach", edges.limit_each),
        ):
            if value is not None:
                paths.append((*base, "edges", key))
    for name, select in query.select.items():
        if name not in query.with_:
            paths.append(("select", name))
        if select.sort:
            paths.append(("select", name, "sort"))
        if select.limit is not None:
            paths.append(("select", name, "limit"))
    if query.include_typing:
        paths.append(("includeTyping",))
    return paths


def _key(instance: StoredInstance | InstanceId) -> InstanceKey:
    return (instance.space, instance.external_id)


def _base_property(instance: StoredInstance, attribute: str) -> object:
    if attribute == "space":
        return instance.space
    if attribute == "externalId":
        return instance.external_id
    if attribute == "type":
        return instance.type.to_dict() if instance.type is not None else None
    return None


@dataclass(frozen=True)
class _Page:
    instances: Sequence[StoredInstance]
    next_cursor: str | None


class InMemoryInstanceQuery:
    def __init__(self, graph: Graph) -> None:
        self._graph = graph

    def query(self, query: Query) -> QueryResult:
        unsupported = find_unsupported(query)
        if unsupported:
            raise UnsupportedQueryError(unsupported)
        return _Execution(self._graph, query).result()


class _Execution:
    def __init__(self, graph: Graph, query: Query) -> None:
        self._graph = graph
        self._query = query
        self._pages: dict[str, _Page] = {}

    def result(self) -> QueryResult:
        items: dict[str, list[Instance]] = {}
        next_cursor: dict[str, str] = {}
        for name, select in self._query.select.items():
            page = self._page(name)
            items[name] = [self._render(instance, select) for instance in page.instances]
            if page.next_cursor is not None:
                next_cursor[name] = page.next_cursor
        return QueryResult(items=items, next_cursor=next_cursor)

    def _page(self, name: str) -> _Page:
        if name not in self._pages:
            result_set = self._query.with_[name]
            matches: list[StoredInstance]
            if isinstance(result_set, NodeResultSet):
                matches = [*self._match_nodes(result_set)]
            else:
                matches = [*self._match_edges(result_set.edges)]
            matches.sort(key=_key)
            cursor = (self._query.cursors or {}).get(name)
            start = decode_cursor(cursor) if cursor is not None else 0
            end = start + result_set.effective_limit
            has_more = end < len(matches)
            self._pages[name] = _Page(matches[start:end], encode_cursor(end) if has_more else None)
        return self._pages[name]

    def _match_nodes(self, result_set: NodeResultSet) -> Iterator[StoredNode]:
        nodes = result_set.nodes
        reachable = None if nodes.from_ is None else self._chained_keys(nodes.from_, nodes.chain_to)
        for node in self._graph.nodes:
            if reachable is not None and _key(node) not in reachable:
                continue
            if nodes.filter is None or self._satisfies(nodes.filter, node):
                yield node

    def _match_edges(self, edges: EdgeExpression) -> list[StoredEdge]:
        def accepts(edge: StoredEdge) -> bool:
            return edges.filter is None or self._satisfies(edges.filter, edge)

        if edges.from_ is None:
            return [edge for edge in self._graph.edges if accepts(edge)]
        start = self._chained_keys(edges.from_, edges.chain_to)
        return self._traverse(start, edges.effective_direction, edges.max_distance, accepts)

    def _chained_keys(self, source_name: str, chain_to: ChainTo | None) -> set[InstanceKey]:
        source = self._query.with_[source_name]
        instances = self._page(source_name).instances
        if isinstance(source, NodeResultSet):
            return {_key(instance) for instance in instances}
        outwards = source.edges.effective_direction == "outwards"
        destination = (chain_to or DEFAULT_CHAIN_TO) == "destination"
        take_end_node = outwards == destination
        return {
            _key(edge.end_node if take_end_node else edge.start_node)
            for edge in instances
            if isinstance(edge, StoredEdge)
        }

    def _traverse(
        self,
        start: set[InstanceKey],
        direction: Direction,
        max_distance: int | None,
        accepts: Callable[[StoredEdge], bool],
    ) -> list[StoredEdge]:
        found: dict[InstanceKey, StoredEdge] = {}
        visited = set(start)
        frontier = set(start)
        depth = 0
        while frontier and (max_distance is None or depth < max_distance):
            depth += 1
            reached: set[InstanceKey] = set()
            for edge in self._graph.edges:
                near, far = (
                    (edge.start_node, edge.end_node)
                    if direction == "outwards"
                    else (edge.end_node, edge.start_node)
                )
                if _key(near) in frontier and _key(edge) not in found and accepts(edge):
                    found[_key(edge)] = edge
                    reached.add(_key(far))
            frontier = reached - visited
            visited |= reached
        return list(found.values())

    def _satisfies(self, node: Filter, instance: StoredInstance) -> bool:
        match node:
            case EqualsFilter(equals=spec):
                return self._value_at(instance, spec.property) == self._resolve(spec.value)
            case InFilter(in_=spec):
                values = self._resolve(spec.values)
                return (
                    isinstance(values, list) and self._value_at(instance, spec.property) in values
                )
            case PrefixFilter(prefix=spec):
                value = self._value_at(instance, spec.property)
                prefix = self._resolve(spec.value)
                return (
                    isinstance(value, str) and isinstance(prefix, str) and value.startswith(prefix)
                )
            case HasDataFilter(has_data=sources):
                return all(self._container_of(source) in instance.data for source in sources)
            case AndFilter(and_=children):
                return all(self._satisfies(child, instance) for child in children)
            case OrFilter(or_=children):
                return any(self._satisfies(child, instance) for child in children)
            case NotFilter(not_=child):
                return not self._satisfies(child, instance)
        raise TypeError(f"filter not simulated: {type(node).__name__}")

    def _resolve(self, value: object) -> object:
        if isinstance(value, ParameterReference):
            return (self._query.parameters or {})[value.parameter]
        return value

    def _value_at(self, instance: StoredInstance, path: PropertyPath) -> object:
        match path:
            case ["node" | "edge" as kind, attribute]:
                if (kind == "node") != isinstance(instance, StoredNode):
                    return None
                return _base_property(instance, attribute)
            case [space, source, identifier]:
                container = self._container_named(space, source)
                if container is None:
                    return None
                return instance.data.get(container, {}).get(identifier)
        return None

    def _container_named(self, space: str, source: str) -> ContainerId | None:
        external_id, slash, version = source.partition("/")
        if slash:
            return self._graph.views.get((space, external_id, version))
        return (space, source)

    def _container_of(self, source: ViewReference | ContainerReference) -> ContainerId | None:
        if isinstance(source, ViewReference):
            return self._graph.views.get((source.space, source.external_id, source.version))
        return (source.space, source.external_id)

    def _render(self, instance: StoredInstance, select: Select) -> NodeInstance | EdgeInstance:
        body: dict[str, object] = {
            "space": instance.space,
            "externalId": instance.external_id,
            "version": SIMULATED_VERSION,
            "createdTime": SIMULATED_TIME,
            "lastUpdatedTime": SIMULATED_TIME,
        }
        if instance.type is not None:
            body["type"] = instance.type
        properties = self._selected_properties(instance, select)
        if properties is not None:
            body["properties"] = properties
        if isinstance(instance, StoredEdge):
            body |= {
                "instanceType": "edge",
                "startNode": instance.start_node,
                "endNode": instance.end_node,
            }
            return EdgeInstance.model_validate(body)
        body["instanceType"] = "node"
        return NodeInstance.model_validate(body)

    def _selected_properties(
        self, instance: StoredInstance, select: Select
    ) -> PropertyValues | None:
        if not select.sources:
            return None
        values: PropertyValues = {}
        for selector in select.sources:
            view = selector.source
            container = self._container_of(view)
            stored = instance.data.get(container) if container is not None else None
            if not stored:
                continue
            wanted = {
                identifier: value
                for identifier, value in stored.items()
                if "*" in selector.properties or identifier in selector.properties
            }
            if wanted:
                values.setdefault(view.space, {})[f"{view.external_id}/{view.version}"] = wanted
        return values

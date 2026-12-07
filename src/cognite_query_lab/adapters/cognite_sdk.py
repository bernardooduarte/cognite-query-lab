from collections.abc import Callable, Mapping, Sequence
from typing import Any

from cognite.client import CogniteClient
from cognite.client.config import ClientConfig
from cognite.client.credentials import OAuthClientCredentials
from cognite.client.data_classes import filters as sdk_filters
from cognite.client.data_classes.data_modeling.ids import ContainerId, PropertyId, ViewId
from cognite.client.data_classes.data_modeling.instances import InstanceSort
from cognite.client.data_classes.data_modeling.query import (
    EdgeResultSetExpression,
    NodeResultSetExpression,
    SourceSelector,
)
from cognite.client.data_classes.data_modeling.query import Query as SdkQuery
from cognite.client.data_classes.data_modeling.query import QueryResult as SdkQueryResult
from cognite.client.data_classes.data_modeling.query import (
    ResultSetExpression as SdkResultSetExpression,
)
from cognite.client.data_classes.data_modeling.query import Select as SdkSelect

from cognite_query_lab.domain.filters import (
    AndFilter,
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
from cognite_query_lab.domain.query import (
    DEFAULT_CHAIN_TO,
    NodeResultSet,
    Query,
    ResultSetExpression,
    Select,
    Sort,
    Through,
)
from cognite_query_lab.domain.references import ContainerReference, ViewReference
from cognite_query_lab.domain.results import EdgeInstance, Instance, NodeInstance, QueryResult

CLIENT_NAME = "cognite-query-lab"
CLIENT_SETTINGS = (
    "COGNITE_PROJECT",
    "COGNITE_BASE_URL",
    "COGNITE_TOKEN_URL",
    "COGNITE_CLIENT_ID",
    "COGNITE_CLIENT_SECRET",
    "COGNITE_SCOPES",
)

RunQuery = Callable[[SdkQuery, bool], SdkQueryResult]


class MissingSettingsError(Exception):
    def __init__(self, names: list[str]) -> None:
        super().__init__(f"missing environment variables: {', '.join(names)}")
        self.names = names


def require_settings(env: Mapping[str, str], names: Sequence[str]) -> dict[str, str]:
    missing = [name for name in names if not env.get(name)]
    if missing:
        raise MissingSettingsError(missing)
    return {name: env[name] for name in names}


def client_from_env(env: Mapping[str, str]) -> CogniteClient:
    settings = require_settings(env, CLIENT_SETTINGS)
    credentials = OAuthClientCredentials(
        token_url=settings["COGNITE_TOKEN_URL"],
        client_id=settings["COGNITE_CLIENT_ID"],
        client_secret=settings["COGNITE_CLIENT_SECRET"],
        scopes=[scope.strip() for scope in settings["COGNITE_SCOPES"].split(",") if scope.strip()],
    )
    config = ClientConfig(
        client_name=CLIENT_NAME,
        project=settings["COGNITE_PROJECT"],
        credentials=credentials,
        base_url=settings["COGNITE_BASE_URL"],
    )
    return CogniteClient(config)


def _value(value: object) -> Any:
    if isinstance(value, ParameterReference):
        return sdk_filters.ParameterValue(value.parameter)
    return value


def _view_id(view: ViewReference) -> ViewId:
    return ViewId(view.space, view.external_id, view.version)


def to_sdk_filter(node: Filter) -> sdk_filters.Filter:
    match node:
        case EqualsFilter(equals=spec):
            return sdk_filters.Equals(spec.property, _value(spec.value))
        case InFilter(in_=spec):
            return sdk_filters.In(spec.property, _value(spec.values))
        case RangeFilter(range=spec):
            return sdk_filters.Range(
                spec.property,
                gt=_value(spec.gt),
                gte=_value(spec.gte),
                lt=_value(spec.lt),
                lte=_value(spec.lte),
            )
        case OverlapsFilter(overlaps=spec):
            return sdk_filters.Overlaps(
                spec.start_property,
                spec.end_property,
                gt=_value(spec.gt),
                gte=_value(spec.gte),
                lt=_value(spec.lt),
                lte=_value(spec.lte),
            )
        case PrefixFilter(prefix=spec):
            return sdk_filters.Prefix(spec.property, _value(spec.value))
        case ExistsFilter(exists=spec):
            return sdk_filters.Exists(spec.property)
        case ContainsAnyFilter(contains_any=spec):
            return sdk_filters.ContainsAny(spec.property, _value(spec.values))
        case ContainsAllFilter(contains_all=spec):
            return sdk_filters.ContainsAll(spec.property, _value(spec.values))
        case HasDataFilter(has_data=sources):
            views = [_view_id(source) for source in sources if isinstance(source, ViewReference)]
            containers = [
                ContainerId(source.space, source.external_id)
                for source in sources
                if isinstance(source, ContainerReference)
            ]
            return sdk_filters.HasData(containers=containers or None, views=views or None)
        case NestedFilter(nested=spec):
            return sdk_filters.Nested(spec.scope, to_sdk_filter(spec.filter))
        case InstanceReferencesFilter(instance_references=references):
            return sdk_filters.InstanceReferences(
                [(reference.space, reference.external_id) for reference in references]
            )
        case MatchAllFilter():
            return sdk_filters.MatchAll()
        case AndFilter(and_=children):
            return sdk_filters.And(*(to_sdk_filter(child) for child in children))
        case OrFilter(or_=children):
            return sdk_filters.Or(*(to_sdk_filter(child) for child in children))
        case NotFilter(not_=child):
            return sdk_filters.Not(to_sdk_filter(child))
    raise TypeError(f"filter not translated: {type(node).__name__}")


def _optional_filter(node: Filter | None) -> sdk_filters.Filter | None:
    return to_sdk_filter(node) if node is not None else None


def _sort(items: list[Sort] | None) -> list[InstanceSort]:
    return [
        InstanceSort(item.property, item.direction or "ascending", item.nulls_first)
        for item in items or []
    ]


def _through(through: Through) -> PropertyId:
    source = through.source
    if isinstance(source, ViewReference):
        return PropertyId(_view_id(source), through.identifier)
    return PropertyId(ContainerId(source.space, source.external_id), through.identifier)


def _result_set(result_set: ResultSetExpression) -> SdkResultSetExpression:
    if isinstance(result_set, NodeResultSet):
        nodes = result_set.nodes
        return NodeResultSetExpression(
            from_=nodes.from_,
            filter=_optional_filter(nodes.filter),
            sort=_sort(result_set.sort) or None,
            limit=result_set.limit,
            through=_through(nodes.through) if nodes.through is not None else None,
            direction=nodes.effective_direction,
            chain_to=nodes.chain_to or DEFAULT_CHAIN_TO,
        )
    edges = result_set.edges
    return EdgeResultSetExpression(
        from_=edges.from_,
        filter=_optional_filter(edges.filter),
        limit=result_set.limit,
        sort=_sort(result_set.sort),
        direction=edges.effective_direction,
        chain_to=edges.chain_to or DEFAULT_CHAIN_TO,
        max_distance=edges.max_distance,
        node_filter=_optional_filter(edges.node_filter),
        termination_filter=_optional_filter(edges.termination_filter),
        limit_each=edges.limit_each,
        post_sort=_sort(result_set.post_sort),
    )


def _select(select: Select) -> SdkSelect:
    return SdkSelect(
        sources=[
            SourceSelector(_view_id(selector.source), properties=list(selector.properties))
            for selector in select.sources or []
        ],
        sort=_sort(select.sort),
        limit=select.limit,
    )


def to_sdk_query(query: Query) -> SdkQuery:
    parameters: dict[str, Any] = dict(query.parameters or {})
    return SdkQuery(
        with_={name: _result_set(result_set) for name, result_set in query.with_.items()},
        select={name: _select(select) for name, select in query.select.items()},
        parameters=parameters,
        cursors=dict(query.cursors or {}),
    )


def _instance(body: dict[str, Any]) -> NodeInstance | EdgeInstance:
    if not body.get("properties"):
        body.pop("properties", None)
    if body["instanceType"] == "edge":
        return EdgeInstance.model_validate(body)
    return NodeInstance.model_validate(body)


def from_sdk_result(result: SdkQueryResult, query: Query) -> QueryResult:
    items: dict[str, list[Instance]] = {
        name: [_instance(instance.dump(camel_case=True)) for instance in result.get(name, [])]
        for name in query.select
    }
    next_cursor = {
        name: cursor
        for name, cursor in result.cursors.items()
        if name in query.select and cursor is not None
    }
    return QueryResult(items=items, next_cursor=next_cursor)


class CogniteSdkInstanceQuery:
    def __init__(self, run: RunQuery) -> None:
        self._run = run

    @classmethod
    def from_client(cls, client: CogniteClient) -> "CogniteSdkInstanceQuery":
        def run(sdk_query: SdkQuery, include_typing: bool) -> SdkQueryResult:
            return client.data_modeling.instances.query(sdk_query, include_typing=include_typing)

        return cls(run)

    def query(self, query: Query) -> QueryResult:
        sdk_result = self._run(to_sdk_query(query), bool(query.include_typing))
        return from_sdk_result(sdk_result, query)

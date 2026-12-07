from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from industrial_model import Engine, ValidationMode, ViewInstance, and_, col, not_, or_, select
from industrial_model.config import DataModelId
from industrial_model.statements import Column, Statement

from cognite_query_lab.adapters.cognite_sdk import client_from_env, require_settings
from cognite_query_lab.adapters.equipment_models import ViewKey
from cognite_query_lab.adapters.unsupported import UnsupportedQueryError
from cognite_query_lab.domain.filters import (
    AndFilter,
    ContainsAllFilter,
    ContainsAnyFilter,
    EqualsFilter,
    ExistsFilter,
    Filter,
    HasDataFilter,
    InFilter,
    NotFilter,
    OrFilter,
    ParameterReference,
    PrefixFilter,
    RangeFilter,
)
from cognite_query_lab.domain.issues import JsonPath
from cognite_query_lab.domain.query import NodeResultSet, Query
from cognite_query_lab.domain.references import PropertyPath, ViewReference
from cognite_query_lab.domain.results import Instance, NodeInstance, QueryResult

ModelRegistry = Mapping[ViewKey, type[ViewInstance]]

DATA_MODEL_SETTINGS = (
    "COGNITE_DATA_MODEL_SPACE",
    "COGNITE_DATA_MODEL_EXTERNAL_ID",
    "COGNITE_DATA_MODEL_VERSION",
)
BASE_PROPERTIES = frozenset({"externalId", "space"})

# industrial-model annotates its expressions as bool so they compose with == and &.
Condition = bool


def engine_from_env(env: Mapping[str, str]) -> Engine:
    settings = require_settings(env, DATA_MODEL_SETTINGS)
    data_model_id = DataModelId(
        space=settings["COGNITE_DATA_MODEL_SPACE"],
        external_id=settings["COGNITE_DATA_MODEL_EXTERNAL_ID"],
        version=settings["COGNITE_DATA_MODEL_VERSION"],
    )
    return Engine(cognite_client=client_from_env(env), data_model_id=data_model_id)


def _root_view(node: Filter | None, path: JsonPath) -> tuple[ViewReference | None, JsonPath]:
    candidates: list[tuple[Filter, JsonPath]] = [(node, path)] if node is not None else []
    if isinstance(node, AndFilter):
        candidates = [(child, (*path, "and", index)) for index, child in enumerate(node.and_)]
    for candidate, candidate_path in candidates:
        if isinstance(candidate, HasDataFilter) and len(candidate.has_data) == 1:
            (source,) = candidate.has_data
            if isinstance(source, ViewReference):
                return source, (*candidate_path, "hasData")
    return None, path


class _Translator:
    def __init__(self, query: Query, view: ViewReference) -> None:
        self._query = query
        self._view = view
        self.unsupported: list[JsonPath] = []

    def column(self, path: PropertyPath) -> Column | None:
        match path:
            case ["node", "externalId" | "space" as attribute]:
                return col(attribute)
            case [space, source, identifier]:
                view = self._view
                if space == view.space and source == f"{view.external_id}/{view.version}":
                    return col(identifier)
        return None

    def literal(self, value: object) -> Any:
        if isinstance(value, ParameterReference):
            return (self._query.parameters or {})[value.parameter]
        return value

    def condition(self, node: Filter, path: JsonPath) -> Condition | None:
        match node:
            case EqualsFilter(equals=spec):
                if (column := self.column(spec.property)) is not None:
                    return column.equals_(self.literal(spec.value))
            case InFilter(in_=spec):
                if (column := self.column(spec.property)) is not None:
                    return column.in_(self.literal(spec.values))
            case PrefixFilter(prefix=spec):
                if (column := self.column(spec.property)) is not None:
                    return column.prefix(self.literal(spec.value))
            case ExistsFilter(exists=spec):
                if (column := self.column(spec.property)) is not None:
                    return column.exists_()
            case ContainsAnyFilter(contains_any=spec):
                if (column := self.column(spec.property)) is not None:
                    return column.contains_any_(self.literal(spec.values))
            case ContainsAllFilter(contains_all=spec):
                if (column := self.column(spec.property)) is not None:
                    return column.contains_all_(self.literal(spec.values))
            case RangeFilter(range=spec):
                if (column := self.column(spec.property)) is not None:
                    bounds = (
                        (column.gt_, spec.gt),
                        (column.gte_, spec.gte),
                        (column.lt_, spec.lt),
                        (column.lte_, spec.lte),
                    )
                    comparisons = [
                        compare(self.literal(bound))
                        for compare, bound in bounds
                        if bound is not None
                    ]
                    return comparisons[0] if len(comparisons) == 1 else and_(*comparisons)
            case AndFilter(and_=children):
                return self._combine(children, (*path, "and"), and_)
            case OrFilter(or_=children):
                return self._combine(children, (*path, "or"), or_)
            case NotFilter(not_=child):
                inner = self.condition(child, (*path, "not"))
                return not_(inner) if inner is not None else None
        self.unsupported.append((*path, next(iter(node.to_dict()))))
        return None

    def _combine(
        self,
        children: Sequence[Filter],
        path: JsonPath,
        combine: Callable[..., Condition],
    ) -> Condition | None:
        parts = [self.condition(child, (*path, index)) for index, child in enumerate(children)]
        if any(part is None for part in parts):
            return None
        return combine(*parts)


class _Translation:
    def __init__(self, name: str, view: ViewReference, statement: Statement[ViewInstance]) -> None:
        self.name = name
        self.view = view
        self.statement = statement


def _translate(query: Query, models: ModelRegistry) -> _Translation:
    names = list(query.with_)
    if not names:
        raise UnsupportedQueryError([("with",)])
    name, extra = names[0], names[1:]
    unsupported: list[JsonPath] = [("with", other) for other in extra]
    result_set = query.with_[name]
    base: JsonPath = ("with", name)
    if not isinstance(result_set, NodeResultSet):
        raise UnsupportedQueryError([base, *unsupported])

    nodes = result_set.nodes
    for key, value in (
        ("from", nodes.from_),
        ("through", nodes.through),
        ("chainTo", nodes.chain_to),
    ):
        if value is not None:
            unsupported.append((*base, "nodes", key))

    filter_path: JsonPath = (*base, "nodes", "filter")
    view, view_path = _root_view(nodes.filter, filter_path)
    model = models.get((view.space, view.external_id, view.version)) if view else None
    if view is None or model is None:
        raise UnsupportedQueryError([*unsupported, view_path])

    translator = _Translator(query, view)
    conditions: list[Condition] = []
    members = nodes.filter.and_ if isinstance(nodes.filter, AndFilter) else []
    for index, member in enumerate(members):
        if (*filter_path, "and", index, "hasData") == view_path:
            continue
        condition = translator.condition(member, (*filter_path, "and", index))
        if condition is not None:
            conditions.append(condition)

    sorts: list[tuple[Column, Literal["ascending", "descending"]]] = []
    for index, item in enumerate(result_set.sort or []):
        if item.nulls_first is not None:
            translator.unsupported.append((*base, "sort", index, "nullsFirst"))
        column = translator.column(item.property)
        if column is None:
            translator.unsupported.append((*base, "sort", index, "property"))
        else:
            sorts.append((column, item.direction or "ascending"))

    unsupported.extend(translator.unsupported)
    for other, selected in query.select.items():
        if other != name:
            unsupported.append(("select", other))
            continue
        if selected.sort:
            unsupported.append(("select", name, "sort"))
        if selected.limit is not None:
            unsupported.append(("select", name, "limit"))
        for index, selector in enumerate(selected.sources or []):
            if selector.source != view:
                unsupported.append(("select", name, "sources", index))
    if unsupported:
        raise UnsupportedQueryError(unsupported)

    statement = select(model).limit(result_set.effective_limit)
    for condition in conditions:
        statement = statement.where(condition)
    for column, direction in sorts:
        statement = statement.sort(column, direction)
    cursor = (query.cursors or {}).get(name)
    if cursor is not None:
        statement = statement.cursor(cursor)
    return _Translation(name, view, statement)


def to_statement(query: Query, models: ModelRegistry) -> tuple[str, Statement[ViewInstance]]:
    translation = _translate(query, models)
    return translation.name, translation.statement


class IndustrialModelInstanceQuery:
    def __init__(
        self,
        engine: Engine,
        models: ModelRegistry,
        validation_mode: ValidationMode = "raiseOnError",
    ) -> None:
        self._engine = engine
        self._models = models
        self._validation_mode = validation_mode

    def query(self, query: Query) -> QueryResult:
        translation = _translate(query, self._models)
        page = self._engine.query(translation.statement, validation_mode=self._validation_mode)
        return self._result(query, translation, page.data, page.next_cursor)

    def query_all_pages(self, query: Query) -> QueryResult:
        translation = _translate(query, self._models)
        data = self._engine.query_all_pages(
            translation.statement, validation_mode=self._validation_mode
        )
        return self._result(query, translation, data, None)

    def _result(
        self,
        query: Query,
        translation: _Translation,
        data: Sequence[ViewInstance],
        next_cursor: str | None,
    ) -> QueryResult:
        selected = query.select.get(translation.name)
        sources = selected.sources if selected is not None and selected.sources else []
        wanted = [identifier for selector in sources for identifier in selector.properties]
        items: list[Instance] = [self._instance(model, translation.view, wanted) for model in data]
        cursors = {translation.name: next_cursor} if next_cursor is not None else {}
        return QueryResult(items={translation.name: items}, next_cursor=cursors)

    @staticmethod
    def _instance(model: ViewInstance, view: ViewReference, wanted: list[str]) -> NodeInstance:
        values = {
            key: value
            for key, value in model.model_dump(by_alias=True, exclude_unset=True).items()
            if key not in BASE_PROPERTIES and ("*" in wanted or key in wanted)
        }
        body: dict[str, object] = {
            "instanceType": "node",
            "space": model.space,
            "externalId": model.external_id,
        }
        if values:
            body["properties"] = {view.space: {f"{view.external_id}/{view.version}": values}}
        return NodeInstance.model_validate(body)

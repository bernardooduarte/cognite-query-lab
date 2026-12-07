import json
from types import SimpleNamespace
from typing import Any, cast

import pytest
from cognite.client import CogniteClient
from cognite.client.data_classes.data_modeling import NodeListWithCursor
from cognite.client.data_classes.data_modeling.query import Query as SdkQuery
from cognite.client.data_classes.data_modeling.query import QueryResult as SdkQueryResult
from industrial_model import DataModelId, Engine, ViewMapperCache, ViewProperty, ViewSchema
from industrial_model.statements import BoolExpression, LeafExpression
from pydantic import ValidationError

from cognite_query_lab.adapters.equipment_models import EQUIPMENT_MODELS
from cognite_query_lab.adapters.industrial_model import IndustrialModelInstanceQuery, to_statement
from cognite_query_lab.adapters.unsupported import UnsupportedQueryError
from cognite_query_lab.domain.ports import InstanceQueryPort
from cognite_query_lab.domain.query import Query

PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}
HAS_PUMP_DATA = {"hasData": [PUMP_VIEW]}
PUMP_SCHEMA = ViewSchema(
    space="equipment",
    external_id="Pump",
    version="v1",
    properties={
        "manufacturer": ViewProperty(kind="mapped"),
        "ratedFlow": ViewProperty(kind="mapped"),
    },
)


def pump_query(
    *filters: dict[str, Any], properties: list[str] | None = None, **extra: Any
) -> Query:
    return Query.model_validate(
        {
            "with": {"pumps": {"nodes": {"filter": {"and": [HAS_PUMP_DATA, *filters]}}, **extra}},
            "select": {
                "pumps": {"sources": [{"source": PUMP_VIEW, "properties": properties or ["*"]}]}
            },
            "parameters": {"maker": "Acme"},
        }
    )


class StubInstancesAPI:
    def __init__(self, pages: list[SdkQueryResult]) -> None:
        self.pages = pages
        self.received: list[dict[str, Any]] = []

    async def query(self, query: SdkQuery) -> SdkQueryResult:
        self.received.append(json.loads(json.dumps(query.dump())))
        return self.pages.pop(0)


def offline_engine(*pages: SdkQueryResult) -> tuple[Engine, StubInstancesAPI]:
    instances = StubInstancesAPI(list(pages))
    async_client = SimpleNamespace(data_modeling=SimpleNamespace(instances=instances))
    client = SimpleNamespace(get_async_client=lambda: async_client)
    engine = Engine(
        cognite_client=cast(CogniteClient, client),
        data_model_id=DataModelId(external_id="Equipment", space="equipment", version="v1"),
        view_mapper_cache=ViewMapperCache([PUMP_SCHEMA]),
    )
    return engine, instances


def pump_node(external_id: str, **properties: Any) -> dict[str, Any]:
    return {
        "instanceType": "node",
        "space": "equipment",
        "externalId": external_id,
        "version": 1,
        "createdTime": 1,
        "lastUpdatedTime": 1,
        "properties": {"equipment": {"Pump/v1": properties}},
    }


def pump_page(*nodes: dict[str, Any], cursor: str | None = None) -> SdkQueryResult:
    return SdkQueryResult.load(
        {"Pump": list(nodes)}, {"Pump": NodeListWithCursor}, cursors={"Pump": cursor}
    )


def test_translates_filters_to_where_expressions() -> None:
    query = pump_query(
        {"equals": {"property": ["equipment", "Pump/v1", "manufacturer"], "value": "Acme"}},
        {"in": {"property": ["node", "externalId"], "values": ["pump42", "pump43"]}},
        {"not": {"prefix": {"property": ["node", "externalId"], "value": "old"}}},
    )

    name, statement = to_statement(query, EQUIPMENT_MODELS)

    assert name == "pumps"
    assert statement.get_values().where_clauses == [
        LeafExpression(property="manufacturer", operator="==", value="Acme"),
        LeafExpression(property="externalId", operator="in", value=["pump42", "pump43"]),
        BoolExpression(
            operator="not",
            filters=[LeafExpression(property="externalId", operator="prefix", value="old")],
        ),
    ]


def test_inlines_parameter_values_because_the_library_has_no_parameters() -> None:
    query = pump_query(
        {
            "equals": {
                "property": ["equipment", "Pump/v1", "manufacturer"],
                "value": {"parameter": "maker"},
            }
        }
    )

    _, statement = to_statement(query, EQUIPMENT_MODELS)

    assert statement.get_values().where_clauses == [
        LeafExpression(property="manufacturer", operator="==", value="Acme")
    ]


def test_range_becomes_one_comparison_per_bound() -> None:
    query = pump_query(
        {"range": {"property": ["equipment", "Pump/v1", "ratedFlow"], "gte": 10, "lt": 200}}
    )

    _, statement = to_statement(query, EQUIPMENT_MODELS)

    assert statement.get_values().where_clauses == [
        BoolExpression(
            operator="and",
            filters=[
                LeafExpression(property="ratedFlow", operator=">=", value=10),
                LeafExpression(property="ratedFlow", operator="<", value=200),
            ],
        )
    ]


def test_uses_api_default_limit_instead_of_library_default() -> None:
    _, statement = to_statement(pump_query(), EQUIPMENT_MODELS)

    assert statement.get_values().limit == 100


def test_carries_sort_limit_and_cursor() -> None:
    query = pump_query(
        sort=[{"property": ["equipment", "Pump/v1", "ratedFlow"], "direction": "descending"}],
        limit=5,
    )
    query = query.model_copy(update={"cursors": {"pumps": "page-2"}})

    _, statement = to_statement(query, EQUIPMENT_MODELS)
    values = statement.get_values()

    assert [(column.property, direction) for column, direction in values.sort_clauses] == [
        ("ratedFlow", "descending")
    ]
    assert values.limit == 5
    assert values.cursor == "page-2"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            {
                "with": {
                    "pumps": {"nodes": {"filter": HAS_PUMP_DATA}},
                    "flows": {"edges": {"from": "pumps"}},
                },
                "select": {"pumps": {}},
            },
            [("with", "flows")],
        ),
        (
            {"with": {"pumps": {"nodes": {}}}, "select": {"pumps": {}}},
            [("with", "pumps", "nodes", "filter")],
        ),
        (
            {
                "with": {
                    "pumps": {
                        "nodes": {
                            "filter": {
                                "and": [
                                    HAS_PUMP_DATA,
                                    {
                                        "instanceReferences": [
                                            {"space": "equipment", "externalId": "p"}
                                        ]
                                    },
                                ]
                            }
                        }
                    }
                },
                "select": {"pumps": {}},
            },
            [("with", "pumps", "nodes", "filter", "and", 1, "instanceReferences")],
        ),
        (
            {
                "with": {
                    "valves": {
                        "nodes": {
                            "filter": {
                                "hasData": [
                                    {
                                        "type": "view",
                                        "space": "other",
                                        "externalId": "Valve",
                                        "version": "v9",
                                    }
                                ]
                            }
                        }
                    }
                },
                "select": {"valves": {}},
            },
            [("with", "valves", "nodes", "filter", "hasData")],
        ),
        (
            {
                "with": {
                    "pumps": {
                        "nodes": {"filter": HAS_PUMP_DATA},
                        "sort": [{"property": ["node", "externalId"], "nullsFirst": True}],
                    }
                },
                "select": {"pumps": {}},
            },
            [("with", "pumps", "sort", 0, "nullsFirst")],
        ),
    ],
    ids=["two-result-sets", "no-root-view", "instance-references", "unknown-view", "nulls-first"],
)
def test_rejects_queries_outside_the_single_view_subset(
    body: dict[str, Any], expected: list[tuple[str | int, ...]]
) -> None:
    with pytest.raises(UnsupportedQueryError) as error:
        to_statement(Query.model_validate(body), EQUIPMENT_MODELS)

    assert error.value.paths == expected


def test_industrial_model_names_the_result_set_after_the_view() -> None:
    engine, instances = offline_engine(pump_page(pump_node("pump42", manufacturer="Acme")))
    query = pump_query(
        {"equals": {"property": ["equipment", "Pump/v1", "manufacturer"], "value": "Acme"}}
    )

    IndustrialModelInstanceQuery(engine, EQUIPMENT_MODELS).query(query)

    sent = instances.received[0]
    assert list(sent["with"]) == ["Pump"]
    assert sent["with"]["Pump"]["limit"] == 100
    assert sent["with"]["Pump"]["nodes"]["filter"] == {
        "and": [
            {"hasData": [PUMP_VIEW]},
            {"equals": {"property": ["equipment", "Pump/v1", "manufacturer"], "value": "Acme"}},
        ]
    }
    assert sent["select"]["Pump"]["sources"][0]["source"] == PUMP_VIEW


def test_maps_models_back_to_instances_under_the_query_name() -> None:
    engine, _ = offline_engine(
        pump_page(pump_node("pump42", manufacturer="Acme", ratedFlow=120.0), cursor="next")
    )
    adapter = IndustrialModelInstanceQuery(engine, EQUIPMENT_MODELS)
    port: InstanceQueryPort = adapter

    result = port.query(pump_query(properties=["manufacturer"], limit=1))

    (pump,) = result.items["pumps"]
    assert pump.external_id == "pump42"
    assert pump.properties == {"equipment": {"Pump/v1": {"manufacturer": "Acme"}}}
    assert pump.version is None
    assert result.next_cursor == {"pumps": "next"}


def test_raise_on_error_fails_on_an_item_that_does_not_fit_the_model() -> None:
    engine, _ = offline_engine(pump_page(pump_node("pump42", ratedFlow="fast")))

    with pytest.raises(ValidationError):
        IndustrialModelInstanceQuery(engine, EQUIPMENT_MODELS).query(pump_query())


def test_ignore_on_error_silently_drops_items_that_do_not_fit_the_model() -> None:
    engine, _ = offline_engine(
        pump_page(pump_node("pump42", ratedFlow="fast"), pump_node("pump43", ratedFlow=80.0))
    )
    adapter = IndustrialModelInstanceQuery(
        engine, EQUIPMENT_MODELS, validation_mode="ignoreOnError"
    )

    result = adapter.query(pump_query())

    assert [pump.external_id for pump in result.items["pumps"]] == ["pump43"]


def test_query_all_pages_follows_cursors_until_the_last_page() -> None:
    engine, instances = offline_engine(
        pump_page(pump_node("pump42"), cursor="page-2"),
        pump_page(pump_node("pump43")),
    )

    result = IndustrialModelInstanceQuery(engine, EQUIPMENT_MODELS).query_all_pages(
        pump_query(limit=1)
    )

    assert [pump.external_id for pump in result.items["pumps"]] == ["pump42", "pump43"]
    assert result.next_cursor == {}
    assert [sent["cursors"] for sent in instances.received] == [
        {"Pump": None},
        {"Pump": "page-2"},
    ]

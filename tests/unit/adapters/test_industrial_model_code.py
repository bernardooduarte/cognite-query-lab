from types import SimpleNamespace
from typing import Any

import pytest
from industrial_model import ViewInstance
from industrial_model.statements import Statement

from cognite_query_lab.adapters.equipment_models import EQUIPMENT_MODELS
from cognite_query_lab.adapters.industrial_model import to_statement
from cognite_query_lab.adapters.industrial_model_code import IndustrialModelCodeRenderer
from cognite_query_lab.domain.ports import QueryCodeRenderer
from cognite_query_lab.domain.query import Query

PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}
VALVE_VIEW = {"type": "view", "space": "equipment", "externalId": "Valve", "version": "v1"}
MANUFACTURER = ["equipment", "Pump/v1", "manufacturer"]
RATED_FLOW = ["equipment", "Pump/v1", "ratedFlow"]
EXTERNAL_ID = ["node", "externalId"]


def single_view_query(view: dict[str, Any], *filters: dict[str, Any], **extra: Any) -> Query:
    name = "pumps" if view is PUMP_VIEW else "valves"
    return Query.model_validate(
        {
            "with": {
                name: {"nodes": {"filter": {"and": [{"hasData": [view]}, *filters]}}, **extra}
            },
            "select": {name: {}},
            "parameters": {"maker": "Acme"},
        }
    )


def run_rendered(code: str) -> Statement[ViewInstance]:
    namespace: dict[str, Any] = {"engine": SimpleNamespace(query=lambda statement: statement)}
    exec(code, namespace)
    statement: Statement[ViewInstance] = namespace["statement"]
    return statement


def snapshot(statement: Statement[ViewInstance]) -> dict[str, Any]:
    values = statement.get_values()
    return {
        "entity": statement.entity,
        "where": values.where_clauses,
        "sort": [(column.property, direction) for column, direction in values.sort_clauses],
        "limit": values.limit,
        "cursor": values.cursor,
    }


ROUND_TRIP_QUERIES = {
    "equals-parameter": single_view_query(
        PUMP_VIEW, {"equals": {"property": MANUFACTURER, "value": {"parameter": "maker"}}}
    ),
    "range-and-sort": single_view_query(
        PUMP_VIEW,
        {"range": {"property": RATED_FLOW, "gt": 10, "lte": 200.5}},
        sort=[{"property": RATED_FLOW, "direction": "descending"}, {"property": EXTERNAL_ID}],
        limit=10,
    ),
    "boolean-operators": single_view_query(
        VALVE_VIEW,
        {
            "or": [
                {"in": {"property": ["equipment", "Valve/v1", "sizeInches"], "values": [2, 6]}},
                {"not": {"prefix": {"property": EXTERNAL_ID, "value": "old"}}},
            ]
        },
        {"exists": {"property": ["equipment", "Valve/v1", "status"]}},
    ),
    "contains": single_view_query(
        PUMP_VIEW,
        {"containsAny": {"property": MANUFACTURER, "values": ["Acme", "Flowtech"]}},
        {"containsAll": {"property": MANUFACTURER, "values": ["Acme"]}},
    ),
    "cursor": single_view_query(PUMP_VIEW).model_copy(update={"cursors": {"pumps": "page-2"}}),
}


@pytest.mark.parametrize("query", ROUND_TRIP_QUERIES.values(), ids=ROUND_TRIP_QUERIES.keys())
def test_rendered_code_builds_the_same_statement_as_the_adapter(query: Query) -> None:
    rendered = IndustrialModelCodeRenderer(EQUIPMENT_MODELS).render(query)

    assert rendered.code is not None
    _, expected = to_statement(query, EQUIPMENT_MODELS)
    assert snapshot(run_rendered(rendered.code)) == snapshot(expected)


def test_renders_readable_code() -> None:
    query = single_view_query(
        PUMP_VIEW,
        {"equals": {"property": MANUFACTURER, "value": {"parameter": "maker"}}},
        {"range": {"property": RATED_FLOW, "gte": 100}},
        sort=[{"property": RATED_FLOW, "direction": "descending"}],
        limit=10,
    )
    renderer: QueryCodeRenderer = IndustrialModelCodeRenderer(EQUIPMENT_MODELS)

    rendered = renderer.render(query)

    assert rendered.code == (
        "from industrial_model import col, select\n"
        "\n"
        "from cognite_query_lab.adapters.equipment_models import Pump\n"
        "\n"
        "statement = (\n"
        "    select(Pump)\n"
        "    .where(col(Pump.manufacturer) == 'Acme')\n"
        "    .where(col(Pump.rated_flow) >= 100)\n"
        "    .desc(Pump.rated_flow)\n"
        "    .limit(10)\n"
        ")\n"
        "result = engine.query(statement)\n"
    )
    assert rendered.unsupported == []


def test_notes_what_differs_from_the_raw_query() -> None:
    query = single_view_query(
        PUMP_VIEW, {"equals": {"property": MANUFACTURER, "value": {"parameter": "maker"}}}
    )

    rendered = IndustrialModelCodeRenderer(EQUIPMENT_MODELS).render(query)

    assert rendered.notes == [
        "industrial-model names the result set 'Pump' after the view, not 'pumps'.",
        "industrial-model has no query parameters; 'maker' is inlined as 'Acme'.",
        "industrial-model always adds hasData on equipment:Pump/v1 to the filter.",
    ]


def test_reports_unsupported_paths_instead_of_code() -> None:
    query = Query.model_validate(
        {
            "with": {
                "pumps": {"nodes": {"filter": {"hasData": [PUMP_VIEW]}}},
                "flows": {"edges": {"from": "pumps"}},
            },
            "select": {"pumps": {}},
        }
    )

    rendered = IndustrialModelCodeRenderer(EQUIPMENT_MODELS).render(query)

    assert rendered.code is None
    assert rendered.unsupported == [("with", "flows")]
    assert rendered.notes == []

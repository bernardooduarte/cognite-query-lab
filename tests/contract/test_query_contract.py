import json
from pathlib import Path
from typing import Any

import pytest

from cognite_query_lab.adapters.unsupported import UnsupportedQueryError
from cognite_query_lab.domain.ports import InstanceQueryPort
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.results import QueryResult
from cognite_query_lab.domain.validation import validate_query

CASES_FILE = Path(__file__).parents[1] / "fixtures" / "contract_cases.json"
CASES: list[dict[str, Any]] = json.loads(CASES_FILE.read_text(encoding="utf-8"))

VALVE_PAGE_QUERY = {
    "with": {
        "valves": {
            "nodes": {
                "filter": {
                    "hasData": [
                        {
                            "type": "view",
                            "space": "equipment",
                            "externalId": "Valve",
                            "version": "v1",
                        }
                    ]
                }
            },
            "limit": 1,
        }
    },
    "select": {"valves": {}},
}


def external_ids(result: QueryResult) -> dict[str, list[str]]:
    return {
        name: sorted(instance.external_id for instance in items)
        for name, items in result.items.items()
    }


def properties_by_id(result: QueryResult, name: str) -> dict[str, Any]:
    return {instance.external_id: instance.properties for instance in result.items[name]}


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_cases_are_valid_queries(case: dict[str, Any]) -> None:
    assert validate_query(Query.model_validate(case["query"])) == []


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_adapter_answers_or_refuses_explicitly(
    port: InstanceQueryPort, refused: frozenset[str], case: dict[str, Any]
) -> None:
    query = Query.model_validate(case["query"])

    if case["id"] in refused:
        with pytest.raises(UnsupportedQueryError):
            port.query(query)
        return

    result = port.query(query)

    assert external_ids(result) == case["expect"]
    for name, expected in case.get("expectProperties", {}).items():
        assert properties_by_id(result, name) == expected


def test_following_next_cursor_returns_every_instance_once(port: InstanceQueryPort) -> None:
    query = Query.model_validate(VALVE_PAGE_QUERY)
    seen: list[str] = []

    for _ in range(10):
        result = port.query(query)
        seen.extend(instance.external_id for instance in result.items["valves"])
        cursor = result.next_cursor.get("valves")
        if cursor is None:
            break
        query = query.model_copy(update={"cursors": {"valves": cursor}})

    assert sorted(seen) == ["valve1", "valve2", "valve3", "valve4"]

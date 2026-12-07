from collections.abc import Callable
from typing import Any

import pytest

from cognite_query_lab.adapters.in_memory import InMemoryInstanceQuery
from cognite_query_lab.adapters.sample_graph import SAMPLE_GRAPH
from cognite_query_lab.adapters.unsupported import UnsupportedQueryError
from cognite_query_lab.domain.ports import InstanceQueryPort
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.results import EdgeInstance, NodeInstance, QueryResult

PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}
VALVE_VIEW = {"type": "view", "space": "equipment", "externalId": "Valve", "version": "v1"}
FLOWS_TO = {"space": "types", "externalId": "flows-to"}
EXTERNAL_ID = ["node", "externalId"]


def run(body: dict[str, Any]) -> QueryResult:
    return InMemoryInstanceQuery(SAMPLE_GRAPH).query(Query.model_validate(body))


def external_ids(result: QueryResult, name: str) -> list[str]:
    return [instance.external_id for instance in result.items[name]]


def traversal(edges: dict[str, Any], **target: Any) -> dict[str, Any]:
    return {
        "with": {
            "start": {"nodes": {"filter": {"in": {"property": EXTERNAL_ID, "values": ["pump42"]}}}},
            "hops": {"edges": {"from": "start", **edges}},
            "targets": {"nodes": {"from": "hops", **target}},
        },
        "select": {"targets": {}},
    }


def test_satisfies_instance_query_port() -> None:
    port: InstanceQueryPort = InMemoryInstanceQuery(SAMPLE_GRAPH)

    assert callable(port.query)


def test_runs_documentation_pump_example(load_example: Callable[[str], dict[str, Any]]) -> None:
    result = run(load_example("pump_flows_to_valves"))

    assert set(result.items) == {"pumps", "valves"}
    assert external_ids(result, "pumps") == ["pump42"]
    assert external_ids(result, "valves") == ["valve1", "valve2"]
    assert result.next_cursor == {}


def test_unbounded_traversal_reaches_nodes_beyond_first_hop() -> None:
    result = run(traversal({}))

    assert external_ids(result, "targets") == ["valve1", "valve2", "valve3"]


def test_max_distance_stops_traversal() -> None:
    result = run(traversal({"maxDistance": 1}))

    assert external_ids(result, "targets") == ["valve1", "valve2"]


def test_inwards_traversal_walks_edges_backwards() -> None:
    body = {
        "with": {
            "start": {"nodes": {"filter": {"in": {"property": EXTERNAL_ID, "values": ["valve3"]}}}},
            "upstream": {"edges": {"from": "start", "direction": "inwards", "maxDistance": 2}},
            "sources": {"nodes": {"from": "upstream"}},
        },
        "select": {"sources": {}},
    }

    assert external_ids(run(body), "sources") == ["pump42", "valve1"]


def test_chain_to_source_returns_the_starting_side_of_edges() -> None:
    body = {
        "with": {
            "pumps": {"nodes": {"filter": {"hasData": [PUMP_VIEW]}}},
            "flows": {"edges": {"from": "pumps", "maxDistance": 1}},
            "feeding": {"nodes": {"from": "flows", "chainTo": "source"}},
        },
        "select": {"feeding": {}},
    }

    assert external_ids(run(body), "feeding") == ["pump42", "pump43"]


def test_edge_filter_restricts_which_edges_are_traversed() -> None:
    other_type = {"space": "types", "externalId": "feeds"}
    edge_filter = {"equals": {"property": ["edge", "type"], "value": other_type}}

    assert external_ids(run(traversal({"filter": edge_filter})), "targets") == []


def test_target_nodes_can_be_filtered() -> None:
    closed = {"equals": {"property": ["equipment", "Valve/v1", "status"], "value": "closed"}}

    assert external_ids(run(traversal({}, filter=closed)), "targets") == ["valve2"]


@pytest.mark.parametrize(
    ("node_filter", "expected"),
    [
        (
            {"equals": {"property": ["equipment", "Pump/v1", "manufacturer"], "value": "Acme"}},
            ["pump42", "pump43"],
        ),
        (
            {"equals": {"property": ["equipment", "Pump", "manufacturer"], "value": "Flowtech"}},
            ["pump44"],
        ),
        ({"in": {"property": EXTERNAL_ID, "values": ["pump42", "valve9"]}}, ["pump42"]),
        (
            {"prefix": {"property": EXTERNAL_ID, "value": "valve"}},
            ["valve1", "valve2", "valve3", "valve4"],
        ),
        (
            {
                "equals": {
                    "property": ["node", "type"],
                    "value": {"space": "types", "externalId": "pump"},
                }
            },
            ["pump42", "pump43", "pump44"],
        ),
        ({"hasData": [VALVE_VIEW]}, ["valve1", "valve2", "valve3", "valve4"]),
        (
            {"hasData": [{"type": "container", "space": "equipment", "externalId": "Pump"}]},
            ["pump42", "pump43", "pump44"],
        ),
        (
            {
                "and": [
                    {"hasData": [PUMP_VIEW]},
                    {
                        "not": {
                            "equals": {
                                "property": ["equipment", "Pump/v1", "manufacturer"],
                                "value": "Acme",
                            }
                        }
                    },
                ]
            },
            ["pump44"],
        ),
        (
            {
                "or": [
                    {"equals": {"property": EXTERNAL_ID, "value": "pump44"}},
                    {
                        "equals": {
                            "property": ["equipment", "Valve/v1", "status"],
                            "value": "closed",
                        }
                    },
                ]
            },
            ["pump44", "valve2"],
        ),
    ],
    ids=[
        "equals-view-property",
        "equals-container-property",
        "in",
        "prefix",
        "equals-node-type",
        "has-data-view",
        "has-data-container",
        "and-not",
        "or",
    ],
)
def test_node_filters(node_filter: dict[str, Any], expected: list[str]) -> None:
    body = {"with": {"found": {"nodes": {"filter": node_filter}}}, "select": {"found": {}}}

    assert external_ids(run(body), "found") == expected


def test_resolves_parameter_references() -> None:
    body = {
        "with": {
            "found": {
                "nodes": {
                    "filter": {"in": {"property": EXTERNAL_ID, "values": {"parameter": "ids"}}}
                }
            }
        },
        "select": {"found": {}},
        "parameters": {"ids": ["pump43", "valve4"]},
    }

    assert external_ids(run(body), "found") == ["pump43", "valve4"]


def test_paginates_with_next_cursor() -> None:
    def page(cursor: str | None) -> QueryResult:
        body: dict[str, Any] = {
            "with": {"pumps": {"nodes": {"filter": {"hasData": [PUMP_VIEW]}}, "limit": 2}},
            "select": {"pumps": {}},
        }
        if cursor is not None:
            body["cursors"] = {"pumps": cursor}
        return run(body)

    first = page(None)
    second = page(first.next_cursor["pumps"])

    assert external_ids(first, "pumps") == ["pump42", "pump43"]
    assert external_ids(second, "pumps") == ["pump44"]
    assert second.next_cursor == {}


def test_limit_applies_before_chaining() -> None:
    body = traversal({"maxDistance": 1})
    body["with"]["hops"]["limit"] = 1

    assert external_ids(run(body), "targets") == ["valve1"]


def test_selects_listed_properties_of_a_view() -> None:
    body = {
        "with": {
            "pump": {"nodes": {"filter": {"in": {"property": EXTERNAL_ID, "values": ["pump42"]}}}}
        },
        "select": {"pump": {"sources": [{"source": PUMP_VIEW, "properties": ["manufacturer"]}]}},
    }

    (pump,) = run(body).items["pump"]

    assert isinstance(pump, NodeInstance)
    assert pump.properties == {"equipment": {"Pump/v1": {"manufacturer": "Acme"}}}


def test_selects_all_properties_with_wildcard() -> None:
    body = {
        "with": {
            "pump": {"nodes": {"filter": {"in": {"property": EXTERNAL_ID, "values": ["pump42"]}}}}
        },
        "select": {"pump": {"sources": [{"source": PUMP_VIEW, "properties": ["*"]}]}},
    }

    (pump,) = run(body).items["pump"]

    assert pump.properties == {
        "equipment": {"Pump/v1": {"manufacturer": "Acme", "ratedFlow": 120.0}}
    }


def test_returns_no_properties_without_sources() -> None:
    (pump,) = run(
        {
            "with": {
                "pump": {
                    "nodes": {"filter": {"in": {"property": EXTERNAL_ID, "values": ["pump42"]}}}
                }
            },
            "select": {"pump": {}},
        }
    ).items["pump"]

    assert pump.properties is None
    assert pump.to_dict() == {
        "instanceType": "node",
        "space": "equipment",
        "externalId": "pump42",
        "version": 1,
        "createdTime": pump.created_time,
        "lastUpdatedTime": pump.last_updated_time,
        "type": {"space": "types", "externalId": "pump"},
    }


def test_selected_edges_carry_type_and_endpoints() -> None:
    body = traversal({"maxDistance": 1})
    body["select"] = {"hops": {}}

    edges = run(body).items["hops"]

    assert all(isinstance(edge, EdgeInstance) for edge in edges)
    assert [
        (edge.start_node.external_id, edge.end_node.external_id)
        for edge in edges
        if isinstance(edge, EdgeInstance)
    ] == [
        ("pump42", "valve1"),
        ("pump42", "valve2"),
    ]
    assert all(isinstance(edge, EdgeInstance) and edge.type.to_dict() == FLOWS_TO for edge in edges)


def test_rejects_features_it_does_not_simulate() -> None:
    body = {
        "with": {
            "sites": {
                "nodes": {"filter": {"range": {"property": ["s", "Site/v1", "area"], "gt": 1}}},
                "sort": [{"property": EXTERNAL_ID}],
            },
            "locations": {
                "nodes": {
                    "from": "sites",
                    "through": {"source": PUMP_VIEW, "identifier": "location"},
                }
            },
        },
        "select": {"locations": {}},
    }

    with pytest.raises(UnsupportedQueryError) as error:
        run(body)

    assert error.value.paths == [
        ("with", "sites", "sort"),
        ("with", "sites", "nodes", "filter", "range"),
        ("with", "locations", "nodes", "through"),
    ]


def test_rejects_malformed_cursor() -> None:
    body = {"with": {"pumps": {"nodes": {}}}, "select": {"pumps": {}}, "cursors": {"pumps": "???"}}

    with pytest.raises(ValueError, match="cursor"):
        run(body)

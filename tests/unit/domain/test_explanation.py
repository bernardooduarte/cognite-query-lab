from collections.abc import Callable
from typing import Any

import pytest
from pydantic import TypeAdapter

from cognite_query_lab.domain.explanation import Block, describe_filter, describe_query
from cognite_query_lab.domain.filters import Filter
from cognite_query_lab.domain.query import Query

LoadExample = Callable[[str], dict[str, Any]]

PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}
RATED_FLOW = ["equipment", "Pump/v1", "ratedFlow"]
EXTERNAL_ID = ["node", "externalId"]


def parse_filter(body: dict[str, Any]) -> Filter:
    return TypeAdapter(Filter).validate_python(body)


def block_text(blocks: list[Block], *path: str | int) -> str:
    (text,) = [block.text for block in blocks if block.path == path]
    return text


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"equals": {"property": EXTERNAL_ID, "value": "pump42"}}, 'node.externalId = "pump42"'),
        (
            {"equals": {"property": EXTERNAL_ID, "value": {"parameter": "id"}}},
            "node.externalId = $id",
        ),
        ({"in": {"property": EXTERNAL_ID, "values": ["a", "b"]}}, 'node.externalId in ["a", "b"]'),
        (
            {"range": {"property": RATED_FLOW, "gte": 10, "lt": 200}},
            "equipment:Pump/v1.ratedFlow >= 10 and < 200",
        ),
        (
            {"prefix": {"property": EXTERNAL_ID, "value": "pump"}},
            'node.externalId starts with "pump"',
        ),
        ({"exists": {"property": RATED_FLOW}}, "equipment:Pump/v1.ratedFlow exists"),
        (
            {"containsAny": {"property": ["equipment", "Pump/v1", "tags"], "values": ["x"]}},
            'equipment:Pump/v1.tags contains any of ["x"]',
        ),
        (
            {"containsAll": {"property": ["equipment", "Pump/v1", "tags"], "values": ["x"]}},
            'equipment:Pump/v1.tags contains all of ["x"]',
        ),
        ({"hasData": [PUMP_VIEW]}, "has data in view equipment:Pump/v1"),
        (
            {"hasData": [{"type": "container", "space": "equipment", "externalId": "Pump"}]},
            "has data in container equipment:Pump",
        ),
        (
            {
                "nested": {
                    "scope": ["equipment", "Pump/v1", "site"],
                    "filter": {"equals": {"property": EXTERNAL_ID, "value": "s1"}},
                }
            },
            'equipment:Pump/v1.site points to a node where node.externalId = "s1"',
        ),
        (
            {"instanceReferences": [{"space": "equipment", "externalId": "pump42"}]},
            "is one of equipment:pump42",
        ),
        ({"matchAll": {}}, "matches every instance"),
        (
            {
                "and": [
                    {"hasData": [PUMP_VIEW]},
                    {
                        "or": [
                            {"equals": {"property": EXTERNAL_ID, "value": "a"}},
                            {"not": {"exists": {"property": RATED_FLOW}}},
                        ]
                    },
                ]
            },
            "has data in view equipment:Pump/v1 and "
            '(node.externalId = "a" or not (equipment:Pump/v1.ratedFlow exists))',
        ),
    ],
)
def test_describes_filters_as_readable_expressions(body: dict[str, Any], expected: str) -> None:
    assert describe_filter(parse_filter(body)) == expected


def test_describes_every_block_of_the_documentation_example(load_example: LoadExample) -> None:
    query = Query.model_validate(load_example("pump_flows_to_valves"))

    blocks = describe_query(query)

    assert [block.path for block in blocks] == [
        ("with", "pumps"),
        ("with", "pump_flows_to_valves"),
        ("with", "valves"),
        ("select", "pumps"),
        ("select", "valves"),
        ("parameters", "pumpExternalId"),
    ]
    assert block_text(blocks, "with", "pumps") == (
        "Node result set over all nodes. "
        "Keeps nodes where node.externalId = $pumpExternalId. "
        "Returns at most 1 node."
    )
    assert block_text(blocks, "with", "pump_flows_to_valves") == (
        "Edge result set that follows edges outwards from 'pumps', up to 1 hop. "
        'Keeps edges where edge.type = {"space": "types", "externalId": "flows-to"}. '
        "Returns at most 100 edges (API default). "
        "Not selected, so its instances are only used by other result sets."
    )
    assert block_text(blocks, "with", "valves") == (
        "Node result set made of the end nodes of the edges in 'pump_flows_to_valves'. "
        "Returns at most 100 nodes (API default)."
    )
    assert block_text(blocks, "select", "pumps") == (
        "Returns the instances of 'pumps' without properties."
    )
    assert block_text(blocks, "parameters", "pumpExternalId") == (
        "Parameter 'pumpExternalId' is \"pump42\"; filters refer to it as "
        '{"parameter": "pumpExternalId"}.'
    )


def test_inwards_traversal_chains_to_start_nodes_by_default() -> None:
    query = Query.model_validate(
        {
            "with": {
                "valve": {"nodes": {}},
                "flows": {"edges": {"from": "valve", "direction": "inwards"}},
                "upstream": {"nodes": {"from": "flows"}},
            },
            "select": {"upstream": {}},
        }
    )

    blocks = describe_query(query)

    assert block_text(blocks, "with", "flows").startswith(
        "Edge result set that follows edges inwards from 'valve', with no hop limit."
    )
    assert block_text(blocks, "with", "upstream").startswith(
        "Node result set made of the start nodes of the edges in 'flows'."
    )


def test_describes_direct_relation_traversal_without_guessing_its_meaning() -> None:
    site_view = {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"}
    query = Query.model_validate(
        {
            "with": {
                "sites": {"nodes": {}},
                "locations": {
                    "nodes": {
                        "from": "sites",
                        "through": {"source": site_view, "identifier": "location"},
                    }
                },
            },
            "select": {"locations": {}},
        }
    )

    assert block_text(describe_query(query), "with", "locations").startswith(
        "Node result set reached from 'sites' through the direct relation "
        "sites:Site/v1.location, direction inwards (API default)."
    )


def test_describes_traversal_options_sorting_and_selection() -> None:
    query = Query.model_validate(
        {
            "with": {
                "pumps": {
                    "nodes": {"filter": {"hasData": [PUMP_VIEW]}},
                    "sort": [{"property": RATED_FLOW, "direction": "descending"}],
                },
                "flows": {
                    "edges": {
                        "from": "pumps",
                        "maxDistance": 1,
                        "nodeFilter": {"exists": {"property": RATED_FLOW}},
                        "terminationFilter": {"prefix": {"property": EXTERNAL_ID, "value": "x"}},
                        "limitEach": 3,
                    },
                    "postSort": [{"property": ["edge", "externalId"]}],
                    "limit": 50,
                },
            },
            "select": {
                "pumps": {
                    "sources": [{"source": PUMP_VIEW, "properties": ["manufacturer", "ratedFlow"]}],
                    "limit": 5,
                },
                "flows": {"sources": [{"source": PUMP_VIEW, "properties": ["*"]}]},
            },
            "cursors": {"pumps": "abc"},
            "includeTyping": True,
        }
    )

    blocks = describe_query(query)

    assert block_text(blocks, "with", "pumps") == (
        "Node result set over all nodes. "
        "Keeps nodes where has data in view equipment:Pump/v1. "
        "Sorted by equipment:Pump/v1.ratedFlow descending. "
        "Returns at most 100 nodes (API default)."
    )
    assert block_text(blocks, "with", "flows") == (
        "Edge result set that follows edges outwards (API default) from 'pumps', up to 1 hop. "
        "The node on the other side of each edge must match: "
        "equipment:Pump/v1.ratedFlow exists. "
        'Does not traverse beyond nodes where node.externalId starts with "x". '
        "Returns at most 3 edges for each node in 'pumps'. "
        "Sorted after the traversal by edge.externalId ascending. "
        "Returns at most 50 edges."
    )
    assert block_text(blocks, "select", "pumps") == (
        "Returns the instances of 'pumps' with manufacturer, ratedFlow from view "
        "equipment:Pump/v1. At most 5 of them are returned."
    )
    assert block_text(blocks, "select", "flows") == (
        "Returns the instances of 'flows' with all properties from view equipment:Pump/v1."
    )
    assert block_text(blocks, "cursors", "pumps") == "Continues 'pumps' from a previous page."
    assert block_text(blocks, "includeTyping") == (
        "Asks for property type information in the response."
    )

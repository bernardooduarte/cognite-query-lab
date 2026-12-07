from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from cognite_query_lab.domain.filters import (
    AndFilter,
    EqualsFilter,
    HasDataFilter,
    InFilter,
    ParameterReference,
)
from cognite_query_lab.domain.query import EdgeResultSet, NodeResultSet, Query
from cognite_query_lab.domain.references import ContainerReference, ViewReference

LoadExample = Callable[[str], dict[str, Any]]


def test_pump_example_chains_nodes_through_edges(load_example: LoadExample) -> None:
    query = Query.model_validate(load_example("pump_flows_to_valves"))

    pumps = query.with_["pumps"]
    flows = query.with_["pump_flows_to_valves"]
    valves = query.with_["valves"]
    assert isinstance(pumps, NodeResultSet)
    assert isinstance(flows, EdgeResultSet)
    assert isinstance(valves, NodeResultSet)
    assert pumps.limit == 1
    assert flows.edges.from_ == "pumps"
    assert flows.edges.max_distance == 1
    assert flows.edges.direction == "outwards"
    assert valves.nodes.from_ == "pump_flows_to_valves"
    assert query.parameters == {"pumpExternalId": "pump42"}
    assert set(query.select) == {"pumps", "valves"}


def test_pump_filter_value_is_a_parameter_reference(load_example: LoadExample) -> None:
    query = Query.model_validate(load_example("pump_flows_to_valves"))

    pumps = query.with_["pumps"]
    assert isinstance(pumps, NodeResultSet)
    assert isinstance(pumps.nodes.filter, EqualsFilter)
    assert pumps.nodes.filter.equals.value == ParameterReference(parameter="pumpExternalId")


def test_edge_type_filter_value_stays_a_raw_object(load_example: LoadExample) -> None:
    query = Query.model_validate(load_example("pump_flows_to_valves"))

    flows = query.with_["pump_flows_to_valves"]
    assert isinstance(flows, EdgeResultSet)
    assert isinstance(flows.edges.filter, EqualsFilter)
    assert flows.edges.filter.equals.value == {"space": "types", "externalId": "flows-to"}


def test_site_example_follows_direct_relation_through_view_property(
    load_example: LoadExample,
) -> None:
    query = Query.model_validate(load_example("site_locations"))

    locations = query.with_["locations"]
    assert isinstance(locations, NodeResultSet)
    through = locations.nodes.through
    assert through is not None
    assert through.source == ViewReference(
        type="view", space="sites", external_id="Site", version="v1"
    )
    assert through.identifier == "location"
    assert locations.nodes.from_ == "sites"
    assert locations.nodes.direction == "outwards"


def test_site_example_combines_has_data_and_in_filters(load_example: LoadExample) -> None:
    query = Query.model_validate(load_example("site_locations"))

    sites = query.with_["sites"]
    assert isinstance(sites, NodeResultSet)
    site_filter = sites.nodes.filter
    assert isinstance(site_filter, AndFilter)
    has_data, external_ids = site_filter.and_
    assert isinstance(has_data, HasDataFilter)
    assert has_data.has_data == [
        ContainerReference(type="container", space="sites", external_id="Site")
    ]
    assert isinstance(external_ids, InFilter)
    assert external_ids.in_.values == ["site1", "site2", "site3"]


def test_site_example_selects_all_properties_of_a_view(load_example: LoadExample) -> None:
    query = Query.model_validate(load_example("site_locations"))

    sources = query.select["locations"].sources
    assert sources is not None
    assert sources[0].source.external_id == "Location"
    assert sources[0].properties == ["*"]


@pytest.mark.parametrize("name", ["pump_flows_to_valves", "site_locations"])
def test_documentation_examples_round_trip_unchanged(load_example: LoadExample, name: str) -> None:
    body = load_example(name)

    assert Query.model_validate(body).to_dict() == body


def test_unset_optional_fields_stay_unset() -> None:
    query = Query.model_validate({"with": {"all": {"nodes": {}}}, "select": {"all": {}}})

    all_nodes = query.with_["all"]
    assert isinstance(all_nodes, NodeResultSet)
    assert all_nodes.limit is None
    assert all_nodes.nodes.direction is None
    assert query.to_dict() == {"with": {"all": {"nodes": {}}}, "select": {"all": {}}}


def test_edge_result_set_accepts_every_traversal_option() -> None:
    body = {
        "with": {
            "start": {"nodes": {}},
            "hops": {
                "edges": {
                    "from": "start",
                    "direction": "inwards",
                    "maxDistance": 3,
                    "limitEach": 10,
                    "chainTo": "source",
                    "filter": {"equals": {"property": ["edge", "type"], "value": "x"}},
                    "nodeFilter": {"exists": {"property": ["node", "type"]}},
                    "terminationFilter": {
                        "prefix": {"property": ["node", "externalId"], "value": "v"}
                    },
                },
                "sort": [{"property": ["edge", "externalId"]}],
                "postSort": [
                    {"property": ["edge", "space"], "direction": "descending", "nullsFirst": True}
                ],
                "limit": 50,
            },
        },
        "select": {"hops": {}},
    }

    query = Query.model_validate(body)

    hops = query.with_["hops"]
    assert isinstance(hops, EdgeResultSet)
    assert hops.edges.limit_each == 10
    assert hops.edges.chain_to == "source"
    assert hops.post_sort is not None
    assert hops.post_sort[0].nulls_first is True
    assert query.to_dict() == body


def test_cursors_and_include_typing_are_parsed() -> None:
    query = Query.model_validate(
        {
            "with": {"pumps": {"nodes": {}}},
            "select": {"pumps": {"limit": 5, "sort": [{"property": ["node", "externalId"]}]}},
            "cursors": {"pumps": "abc123"},
            "includeTyping": True,
        }
    )

    assert query.cursors == {"pumps": "abc123"}
    assert query.include_typing is True
    assert query.select["pumps"].limit == 5


def test_result_set_without_nodes_or_edges_is_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly one of 'nodes' or 'edges'"):
        Query.model_validate({"with": {"broken": {"limit": 10}}, "select": {}})


def test_result_set_with_both_nodes_and_edges_is_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly one of 'nodes' or 'edges'"):
        Query.model_validate({"with": {"broken": {"nodes": {}, "edges": {}}}, "select": {}})


def test_misspelled_field_is_rejected() -> None:
    with pytest.raises(ValidationError, match="maxdistance"):
        Query.model_validate(
            {"with": {"hops": {"edges": {"maxdistance": 1}}}, "select": {"hops": {}}}
        )


def test_unknown_direction_is_rejected() -> None:
    with pytest.raises(ValidationError, match="direction"):
        Query.model_validate(
            {"with": {"hops": {"edges": {"direction": "upwards"}}}, "select": {"hops": {}}}
        )


def test_with_and_select_are_required() -> None:
    with pytest.raises(ValidationError) as error:
        Query.model_validate({})

    missing = {tuple(item["loc"]) for item in error.value.errors()}
    assert missing == {("with",), ("select",)}

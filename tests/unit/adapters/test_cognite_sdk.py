from collections.abc import Callable
from typing import Any

import pytest
from cognite.client.credentials import OAuthClientCredentials
from cognite.client.data_classes.data_modeling import EdgeListWithCursor, NodeListWithCursor
from cognite.client.data_classes.data_modeling.query import NodeResultSetExpression
from cognite.client.data_classes.data_modeling.query import Query as SdkQuery
from cognite.client.data_classes.data_modeling.query import QueryResult as SdkQueryResult
from pydantic import TypeAdapter

from cognite_query_lab.adapters.cognite_sdk import (
    CogniteSdkInstanceQuery,
    MissingSettingsError,
    client_from_env,
    from_sdk_result,
    to_sdk_filter,
    to_sdk_query,
)
from cognite_query_lab.domain.filters import Filter
from cognite_query_lab.domain.ports import InstanceQueryPort
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.results import EdgeInstance, NodeInstance

LoadExample = Callable[[str], dict[str, Any]]

filter_adapter: TypeAdapter[Filter] = TypeAdapter(Filter)

SITE_VIEW = {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"}
PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}
EQUALS_EXTERNAL_ID = {"equals": {"property": ["node", "externalId"], "value": "pump42"}}
EXISTS_TYPE = {"exists": {"property": ["node", "type"]}}

ENV = {
    "COGNITE_PROJECT": "lab",
    "COGNITE_BASE_URL": "https://example.cognitedata.com",
    "COGNITE_TOKEN_URL": "https://login.example.com/token",
    "COGNITE_CLIENT_ID": "client-id",
    "COGNITE_CLIENT_SECRET": "client-secret",
    "COGNITE_SCOPES": "https://example.cognitedata.com/.default",
}


def raw_node(external_id: str, **properties: Any) -> dict[str, Any]:
    node: dict[str, Any] = {
        "instanceType": "node",
        "space": "equipment",
        "externalId": external_id,
        "version": 2,
        "createdTime": 1_700_000_000_000,
        "lastUpdatedTime": 1_700_000_000_500,
    }
    if properties:
        node["properties"] = {"equipment": {"Pump/v1": properties}}
    return node


def test_translates_documentation_pump_example(load_example: LoadExample) -> None:
    dumped = to_sdk_query(Query.model_validate(load_example("pump_flows_to_valves"))).dump()

    assert dumped["with"] == {
        "pumps": {
            "nodes": {
                "filter": {
                    "equals": {
                        "property": ["node", "externalId"],
                        "value": {"parameter": "pumpExternalId"},
                    }
                },
                "chainTo": "destination",
                "direction": "inwards",
            },
            "limit": 1,
        },
        "pump_flows_to_valves": {
            "edges": {
                "from": "pumps",
                "maxDistance": 1,
                "direction": "outwards",
                "chainTo": "destination",
                "filter": {
                    "equals": {
                        "property": ["edge", "type"],
                        "value": {"space": "types", "externalId": "flows-to"},
                    }
                },
            }
        },
        "valves": {
            "nodes": {
                "from": "pump_flows_to_valves",
                "chainTo": "destination",
                "direction": "inwards",
            }
        },
    }
    assert dumped["select"] == {"pumps": {}, "valves": {}}
    assert dumped["parameters"] == {"pumpExternalId": "pump42"}


def test_translation_matches_sdk_loader_for_documentation_examples(
    load_example: LoadExample,
) -> None:
    for name in ("pump_flows_to_valves", "site_locations"):
        body = load_example(name)
        translated = to_sdk_query(Query.model_validate(body)).dump()
        loaded = SdkQuery.load(body).dump()

        assert translated["select"] == loaded["select"]
        for result_set, expression in loaded["with"].items():
            kind = "nodes" if "nodes" in expression else "edges"
            for key, value in expression[kind].items():
                assert translated["with"][result_set][kind][key] == value


def test_keeps_api_default_direction_that_the_sdk_constructor_would_flip() -> None:
    query = Query.model_validate(
        {
            "with": {
                "sites": {"nodes": {}},
                "locations": {
                    "nodes": {
                        "from": "sites",
                        "through": {"source": SITE_VIEW, "identifier": "location"},
                    }
                },
            },
            "select": {"locations": {}},
        }
    )
    naive = NodeResultSetExpression(from_="sites", through=("sites", "Site/v1", "location"))

    translated = to_sdk_query(query).dump()["with"]["locations"]["nodes"]

    assert naive.dump()["nodes"]["direction"] == "outwards"
    assert translated["direction"] == "inwards"
    assert translated["through"] == {
        "source": {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"},
        "identifier": "location",
    }


@pytest.mark.parametrize(
    "body",
    [
        EQUALS_EXTERNAL_ID,
        {"equals": {"property": ["node", "space"], "value": {"parameter": "space"}}},
        {"in": {"property": ["node", "externalId"], "values": ["pump42", "pump43"]}},
        {"range": {"property": ["equipment", "Pump/v1", "ratedFlow"], "gte": 10, "lt": 200}},
        {
            "overlaps": {
                "startProperty": ["sched", "Shift/v1", "start"],
                "endProperty": ["sched", "Shift/v1", "end"],
                "gt": 0,
            }
        },
        {"prefix": {"property": ["node", "externalId"], "value": "pump"}},
        EXISTS_TYPE,
        {"containsAny": {"property": ["sp", "Tagged/v1", "tags"], "values": ["a", "b"]}},
        {"containsAll": {"property": ["sp", "Tagged/v1", "tags"], "values": {"parameter": "tags"}}},
        {"hasData": [PUMP_VIEW]},
        {"hasData": [{"type": "container", "space": "equipment", "externalId": "Pump"}]},
        {
            "nested": {
                "scope": ["equipment", "Pump/v1", "site"],
                "filter": {"equals": {"property": ["node", "externalId"], "value": "site1"}},
            }
        },
        {"instanceReferences": [{"space": "equipment", "externalId": "pump42"}]},
        {"matchAll": {}},
        {"and": [EQUALS_EXTERNAL_ID, EXISTS_TYPE]},
        {"or": [EQUALS_EXTERNAL_ID, EXISTS_TYPE]},
        {"not": EQUALS_EXTERNAL_ID},
    ],
    ids=lambda body: next(iter(body)),
)
def test_translates_every_filter_operator(body: dict[str, Any]) -> None:
    assert to_sdk_filter(filter_adapter.validate_python(body)).dump() == body


def test_sdk_sends_null_cursors_for_selected_result_sets_when_none_are_given() -> None:
    body = {
        "with": {"pumps": {"nodes": {}}, "valves": {"nodes": {}}},
        "select": {"pumps": {}},
    }

    first_page = to_sdk_query(Query.model_validate(body)).dump()
    next_page = to_sdk_query(Query.model_validate({**body, "cursors": {"pumps": "p2"}})).dump()

    assert first_page["cursors"] == {"pumps": None}
    assert next_page["cursors"] == {"pumps": "p2"}


def test_translates_select_sources_sort_and_limit() -> None:
    select = {
        "sources": [{"source": PUMP_VIEW, "properties": ["manufacturer"]}],
        "sort": [
            {
                "property": ["equipment", "Pump/v1", "ratedFlow"],
                "direction": "descending",
                "nullsFirst": False,
            }
        ],
        "limit": 5,
    }
    query = Query.model_validate({"with": {"pumps": {"nodes": {}}}, "select": {"pumps": select}})

    assert to_sdk_query(query).dump()["select"] == {"pumps": select}


def test_maps_sdk_result_to_query_result() -> None:
    query = Query.model_validate(
        {
            "with": {
                "pumps": {"nodes": {}},
                "flows": {"edges": {"from": "pumps", "maxDistance": 1}},
            },
            "select": {"pumps": {}, "flows": {}},
        }
    )
    edge = {
        "instanceType": "edge",
        "space": "equipment",
        "externalId": "pump42-flows-to-valve1",
        "version": 1,
        "createdTime": 1,
        "lastUpdatedTime": 1,
        "type": {"space": "types", "externalId": "flows-to"},
        "startNode": {"space": "equipment", "externalId": "pump42"},
        "endNode": {"space": "equipment", "externalId": "valve1"},
    }
    sdk_result = SdkQueryResult.load(
        {"pumps": [raw_node("pump42", manufacturer="Acme"), raw_node("pump43")], "flows": [edge]},
        {"pumps": NodeListWithCursor, "flows": EdgeListWithCursor},
        cursors={"pumps": "next-page", "flows": None},
    )

    result = from_sdk_result(sdk_result, query)

    pump42, pump43 = result.items["pumps"]
    (flow,) = result.items["flows"]
    assert isinstance(pump42, NodeInstance)
    assert pump42.version == 2
    assert pump42.properties == {"equipment": {"Pump/v1": {"manufacturer": "Acme"}}}
    assert pump43.properties is None
    assert isinstance(flow, EdgeInstance)
    assert flow.end_node.external_id == "valve1"
    assert result.next_cursor == {"pumps": "next-page"}


def test_adapter_sends_translated_query_and_maps_the_answer() -> None:
    sent: list[tuple[SdkQuery, bool]] = []

    def run(sdk_query: SdkQuery, include_typing: bool) -> SdkQueryResult:
        sent.append((sdk_query, include_typing))
        return SdkQueryResult.load(
            {"pumps": [raw_node("pump42")]}, {"pumps": NodeListWithCursor}, cursors={}
        )

    adapter = CogniteSdkInstanceQuery(run)
    port: InstanceQueryPort = adapter
    query = Query.model_validate({"with": {"pumps": {"nodes": {}}}, "select": {"pumps": {}}})

    result = port.query(query)

    assert [instance.external_id for instance in result.items["pumps"]] == ["pump42"]
    assert len(sent) == 1
    assert sent[0][0].dump()["with"] == to_sdk_query(query).dump()["with"]
    assert sent[0][1] is False


def test_builds_client_from_environment() -> None:
    client = client_from_env(ENV)

    assert client.config.project == "lab"
    assert client.config.base_url == "https://example.cognitedata.com"
    assert isinstance(client.config.credentials, OAuthClientCredentials)


def test_reports_every_missing_setting() -> None:
    incomplete = {key: value for key, value in ENV.items() if key != "COGNITE_CLIENT_SECRET"}
    incomplete["COGNITE_PROJECT"] = ""

    with pytest.raises(MissingSettingsError) as error:
        client_from_env(incomplete)

    assert error.value.names == ["COGNITE_PROJECT", "COGNITE_CLIENT_SECRET"]

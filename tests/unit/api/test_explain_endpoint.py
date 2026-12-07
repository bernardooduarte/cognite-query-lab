from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cognite_query_lab.api.app import create_app
from cognite_query_lab.api.examples import EXPLAIN_EXAMPLES
from cognite_query_lab.composition import build_code_renderer

LoadExample = Callable[[str], dict[str, Any]]

PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(build_code_renderer()))


def test_explains_a_query_the_library_can_express(client: TestClient) -> None:
    body = {
        "with": {
            "pumps": {
                "nodes": {
                    "filter": {
                        "and": [
                            {"hasData": [PUMP_VIEW]},
                            {
                                "equals": {
                                    "property": ["equipment", "Pump/v1", "manufacturer"],
                                    "value": "Acme",
                                }
                            },
                        ]
                    }
                }
            }
        },
        "select": {"pumps": {}},
    }

    response = client.post("/explain", json=body)

    assert response.status_code == 200
    payload = response.json()
    assert payload["valid"] is True
    assert payload["issues"] == []
    assert "col(Pump.manufacturer) == 'Acme'" in payload["industrialModel"]["code"]
    assert payload["industrialModel"]["unsupported"] == []
    assert payload["blocks"][0] == {
        "path": ["with", "pumps"],
        "explanation": "Node result set over all nodes. Keeps nodes where has data in view "
        'equipment:Pump/v1 and equipment:Pump/v1.manufacturer = "Acme". '
        "Returns at most 100 nodes (API default).",
    }


def test_reports_issues_and_unsupported_parts(
    client: TestClient, load_example: LoadExample
) -> None:
    body = load_example("pump_flows_to_valves")
    body["with"]["pumps"]["limit"] = 20000

    payload = client.post("/explain", json=body).json()

    assert payload["valid"] is False
    assert payload["issues"] == [
        {
            "severity": "error",
            "rule": "limit-out-of-range",
            "path": ["with", "pumps", "limit"],
            "message": "limit must be between 1 and 10000, got 20000",
        }
    ]
    assert payload["industrialModel"]["code"] is None
    assert ["with", "pump_flows_to_valves"] in payload["industrialModel"]["unsupported"]


def test_rejects_a_body_that_is_not_a_query(client: TestClient) -> None:
    response = client.post(
        "/explain", json={"with": {"a": {"nodes": {"filter": {"bogus": {}}}}}, "select": {}}
    )

    assert response.status_code == 422
    messages = [error["msg"] for error in response.json()["detail"]]
    assert "Filter must be an object with exactly one known operator key" in messages


def test_openapi_examples_behave_as_described(client: TestClient) -> None:
    results = {
        name: client.post("/explain", json=example["value"]).json()
        for name, example in EXPLAIN_EXAMPLES.items()
    }

    assert results["single-view"]["valid"] is True
    assert results["single-view"]["industrialModel"]["code"] is not None
    assert results["graph-traversal"]["issues"] == []
    assert results["graph-traversal"]["industrialModel"]["unsupported"] != []
    assert [issue["rule"] for issue in results["with-issues"]["issues"]] == [
        "limit-out-of-range",
        "unknown-parameter",
        "unused-result-set",
    ]


def test_documents_the_endpoint_in_openapi(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/explain"]["post"]

    assert operation["summary"] == "Explain a query"
    assert operation["tags"] == ["explain"]
    examples = operation["requestBody"]["content"]["application/json"]["examples"]
    assert set(examples) == {"single-view", "graph-traversal", "with-issues"}
    assert set(operation["responses"]) == {"200", "422"}
    response_schema = schema["components"]["schemas"]["ExplainResponse"]
    assert all("description" in field for field in response_schema["properties"].values())

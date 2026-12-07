from typing import Any

import pytest

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query

PARAMETER_RULES = {Rule.UNKNOWN_PARAMETER, Rule.PARAMETER_TYPE_MISMATCH}
EXTERNAL_ID = ["node", "externalId"]
START = ["equipment", "Pump/v1", "commissionedAt"]


def parameter_issues(node_filter: dict[str, Any], parameters: dict[str, Any]) -> list[Issue]:
    body = {
        "with": {"pumps": {"nodes": {"filter": node_filter}}},
        "select": {"pumps": {}},
        "parameters": parameters,
    }
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule in PARAMETER_RULES]


def test_reports_reference_to_missing_parameter() -> None:
    node_filter = {"equals": {"property": EXTERNAL_ID, "value": {"parameter": "pumpId"}}}

    assert parameter_issues(node_filter, {}) == [
        Issue(
            severity=Severity.ERROR,
            path=("with", "pumps", "nodes", "filter", "equals", "value"),
            rule=Rule.UNKNOWN_PARAMETER,
            message="parameter 'pumpId' is not defined in 'parameters'",
        )
    ]


def test_finds_parameter_references_inside_boolean_and_nested_filters() -> None:
    node_filter = {
        "or": [
            {"not": {"prefix": {"property": EXTERNAL_ID, "value": {"parameter": "a"}}}},
            {
                "nested": {
                    "scope": ["equipment", "Pump/v1", "site"],
                    "filter": {"in": {"property": EXTERNAL_ID, "values": {"parameter": "b"}}},
                }
            },
        ]
    }

    issues = parameter_issues(node_filter, {})

    assert [issue.path for issue in issues] == [
        ("with", "pumps", "nodes", "filter", "or", 0, "not", "prefix", "value"),
        ("with", "pumps", "nodes", "filter", "or", 1, "nested", "filter", "in", "values"),
    ]


def test_finds_parameter_references_in_edge_filters() -> None:
    body = {
        "with": {
            "pumps": {"nodes": {}},
            "flows": {
                "edges": {
                    "from": "pumps",
                    "nodeFilter": {"exists": {"property": EXTERNAL_ID}},
                    "terminationFilter": {
                        "equals": {"property": EXTERNAL_ID, "value": {"parameter": "stop"}}
                    },
                }
            },
        },
        "select": {"flows": {}},
    }

    issues = validate_query(Query.model_validate(body))

    assert [issue.path for issue in issues if issue.rule is Rule.UNKNOWN_PARAMETER] == [
        ("with", "flows", "edges", "terminationFilter", "equals", "value")
    ]


@pytest.mark.parametrize(
    ("node_filter", "value", "expected"),
    [
        (
            {"in": {"property": EXTERNAL_ID, "values": {"parameter": "p"}}},
            "pump42",
            "parameter 'p' is used by 'in' and must be a list, got str",
        ),
        (
            {"containsAll": {"property": START, "values": {"parameter": "p"}}},
            {"a": 1},
            "parameter 'p' is used by 'containsAll' and must be a list, got dict",
        ),
        (
            {"range": {"property": START, "gte": {"parameter": "p"}}},
            [1, 2],
            "parameter 'p' is used by 'range' and must be a string or a number, got list",
        ),
        (
            {"range": {"property": START, "lt": {"parameter": "p"}}},
            True,
            "parameter 'p' is used by 'range' and must be a string or a number, got bool",
        ),
    ],
    ids=["in-scalar", "contains-all-object", "range-list", "range-bool"],
)
def test_reports_parameter_with_type_incompatible_with_operator(
    node_filter: dict[str, Any], value: Any, expected: str
) -> None:
    issues = parameter_issues(node_filter, {"p": value})

    assert [(issue.severity, issue.rule, issue.message) for issue in issues] == [
        (Severity.ERROR, Rule.PARAMETER_TYPE_MISMATCH, expected)
    ]


@pytest.mark.parametrize(
    ("node_filter", "value"),
    [
        ({"equals": {"property": EXTERNAL_ID, "value": {"parameter": "p"}}}, "pump42"),
        ({"equals": {"property": EXTERNAL_ID, "value": {"parameter": "p"}}}, ["a", "b"]),
        ({"prefix": {"property": EXTERNAL_ID, "value": {"parameter": "p"}}}, "pump"),
        ({"in": {"property": EXTERNAL_ID, "values": {"parameter": "p"}}}, ["p1", "p2"]),
        ({"containsAny": {"property": START, "values": {"parameter": "p"}}}, [1]),
        ({"range": {"property": START, "gte": {"parameter": "p"}}}, "2024-01-01T00:00:00Z"),
        ({"range": {"property": START, "lte": {"parameter": "p"}}}, 3.5),
        (
            {
                "overlaps": {
                    "startProperty": START,
                    "endProperty": START,
                    "gt": {"parameter": "p"},
                }
            },
            10,
        ),
    ],
)
def test_accepts_defined_parameter_with_compatible_type(
    node_filter: dict[str, Any], value: Any
) -> None:
    assert parameter_issues(node_filter, {"p": value}) == []

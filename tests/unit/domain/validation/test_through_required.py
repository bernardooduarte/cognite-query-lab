from typing import Any

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query

SITE_VIEW = {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"}


def through_issues(body: dict[str, Any]) -> list[Issue]:
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule is Rule.THROUGH_REQUIRED]


def test_reports_node_set_chained_from_node_set_without_through() -> None:
    body = {
        "with": {"sites": {"nodes": {}}, "locations": {"nodes": {"from": "sites"}}},
        "select": {"locations": {}},
    }

    assert through_issues(body) == [
        Issue(
            severity=Severity.ERROR,
            path=("with", "locations", "nodes", "through"),
            rule=Rule.THROUGH_REQUIRED,
            message="through is required when 'from' refers to the node result set 'sites'",
        )
    ]


def test_accepts_node_set_chained_from_node_set_with_through() -> None:
    body = {
        "with": {
            "sites": {"nodes": {}},
            "locations": {
                "nodes": {
                    "from": "sites",
                    "direction": "outwards",
                    "through": {"source": SITE_VIEW, "identifier": "location"},
                }
            },
        },
        "select": {"locations": {}},
    }

    assert through_issues(body) == []


def test_accepts_node_set_chained_from_edge_set_without_through() -> None:
    body = {
        "with": {
            "pumps": {"nodes": {}},
            "flows": {"edges": {"from": "pumps", "maxDistance": 1}},
            "valves": {"nodes": {"from": "flows"}},
        },
        "select": {"valves": {}},
    }

    assert through_issues(body) == []

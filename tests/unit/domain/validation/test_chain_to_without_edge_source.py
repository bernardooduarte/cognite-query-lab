from typing import Any

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query

SITE_VIEW = {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"}


def chain_to_issues(body: dict[str, Any]) -> list[Issue]:
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule is Rule.CHAIN_TO_WITHOUT_EDGE_SOURCE]


def test_reports_chain_to_on_node_set_chained_from_node_set() -> None:
    body = {
        "with": {
            "sites": {"nodes": {}},
            "locations": {
                "nodes": {
                    "from": "sites",
                    "through": {"source": SITE_VIEW, "identifier": "location"},
                    "chainTo": "source",
                }
            },
        },
        "select": {"locations": {}},
    }

    assert chain_to_issues(body) == [
        Issue(
            severity=Severity.WARNING,
            path=("with", "locations", "nodes", "chainTo"),
            rule=Rule.CHAIN_TO_WITHOUT_EDGE_SOURCE,
            message="chainTo has no effect unless 'from' refers to an edge result set",
        )
    ]


def test_reports_chain_to_on_edge_set_without_from() -> None:
    body = {"with": {"hops": {"edges": {"chainTo": "destination"}}}, "select": {"hops": {}}}

    issues = chain_to_issues(body)

    assert [issue.path for issue in issues] == [("with", "hops", "edges", "chainTo")]


def test_accepts_chain_to_when_from_is_an_edge_set() -> None:
    body = {
        "with": {
            "pumps": {"nodes": {}},
            "flows": {"edges": {"from": "pumps", "maxDistance": 1}},
            "sources": {"nodes": {"from": "flows", "chainTo": "source"}},
            "next_hop": {"edges": {"from": "flows", "chainTo": "destination", "maxDistance": 1}},
        },
        "select": {"sources": {}, "next_hop": {}},
    }

    assert chain_to_issues(body) == []

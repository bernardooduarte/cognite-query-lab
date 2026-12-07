from typing import Any

import pytest

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import NodeResultSet, Query
from cognite_query_lab.domain.validation import validate_query

THROUGH_SITE_LOCATION = {
    "source": {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"},
    "identifier": "location",
}


def build_query(direction: str | None) -> Query:
    nodes: dict[str, Any] = {"from": "locations", "through": THROUGH_SITE_LOCATION}
    if direction is not None:
        nodes["direction"] = direction
    body = {
        "with": {"locations": {"nodes": {}}, "sites": {"nodes": nodes}},
        "select": {"sites": {}},
    }
    return Query.model_validate(body)


def inwards_issues(direction: str | None) -> list[Issue]:
    issues = validate_query(build_query(direction))
    return [issue for issue in issues if issue.rule is Rule.INWARDS_DIRECT_RELATION]


@pytest.mark.parametrize("direction", ["inwards", None], ids=["explicit", "default"])
def test_reports_inwards_traversal_of_direct_relation(direction: str | None) -> None:
    assert inwards_issues(direction) == [
        Issue(
            severity=Severity.WARNING,
            path=("with", "sites", "nodes", "through"),
            rule=Rule.INWARDS_DIRECT_RELATION,
            message="inwards traversal of 'location' cannot run on /query if the direct "
            "relation is a list (targetsList=true); use /search for that case",
        )
    ]


def test_accepts_outwards_traversal_of_direct_relation() -> None:
    assert inwards_issues("outwards") == []


def test_node_direction_defaults_to_inwards() -> None:
    sites = build_query(None).with_["sites"]

    assert isinstance(sites, NodeResultSet)
    assert sites.nodes.direction is None
    assert sites.nodes.effective_direction == "inwards"

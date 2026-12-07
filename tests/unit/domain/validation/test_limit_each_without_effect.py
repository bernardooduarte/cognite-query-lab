from typing import Any

import pytest

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query


def limit_each_issues(edges: dict[str, Any]) -> list[Issue]:
    body = {
        "with": {"pumps": {"nodes": {}}, "flows": {"edges": edges}},
        "select": {"flows": {}},
    }
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule is Rule.LIMIT_EACH_WITHOUT_EFFECT]


@pytest.mark.parametrize(
    "edges",
    [
        {"from": "pumps", "limitEach": 5},
        {"from": "pumps", "maxDistance": 2, "limitEach": 5},
        {"maxDistance": 1, "limitEach": 5},
    ],
    ids=["unbounded-distance", "distance-two", "without-from"],
)
def test_reports_limit_each_outside_single_hop_from_traversal(edges: dict[str, Any]) -> None:
    assert limit_each_issues(edges) == [
        Issue(
            severity=Severity.WARNING,
            path=("with", "flows", "edges", "limitEach"),
            rule=Rule.LIMIT_EACH_WITHOUT_EFFECT,
            message="limitEach only has an effect together with 'from' and maxDistance=1",
        )
    ]


def test_accepts_limit_each_on_single_hop_from_traversal() -> None:
    assert limit_each_issues({"from": "pumps", "maxDistance": 1, "limitEach": 5}) == []

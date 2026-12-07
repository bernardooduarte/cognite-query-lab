from typing import Any

import pytest

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query

SORT_BY_EXTERNAL_ID = [{"property": ["edge", "externalId"]}]


def recursive_sort_issues(flows: dict[str, Any]) -> list[Issue]:
    body = {"with": {"pumps": {"nodes": {}}, "flows": flows}, "select": {"flows": {}}}
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule is Rule.SORT_ON_RECURSIVE_TRAVERSAL]


@pytest.mark.parametrize("max_distance", [None, 3])
def test_reports_sort_on_recursive_edge_traversal(max_distance: int | None) -> None:
    edges: dict[str, Any] = {"from": "pumps"}
    if max_distance is not None:
        edges["maxDistance"] = max_distance

    assert recursive_sort_issues({"edges": edges, "sort": SORT_BY_EXTERNAL_ID}) == [
        Issue(
            severity=Severity.WARNING,
            path=("with", "flows", "sort"),
            rule=Rule.SORT_ON_RECURSIVE_TRAVERSAL,
            message="use postSort to sort a recursive edge traversal; "
            "sort only applies as expected with maxDistance=1",
        )
    ]


def test_accepts_sort_on_single_hop_traversal() -> None:
    flows = {"edges": {"from": "pumps", "maxDistance": 1}, "sort": SORT_BY_EXTERNAL_ID}

    assert recursive_sort_issues(flows) == []


def test_accepts_post_sort_on_recursive_traversal() -> None:
    flows = {"edges": {"from": "pumps"}, "postSort": SORT_BY_EXTERNAL_ID}

    assert recursive_sort_issues(flows) == []

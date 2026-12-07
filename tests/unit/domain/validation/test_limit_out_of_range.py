from typing import Any

import pytest

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import DEFAULT_LIMIT, MAX_LIMIT, Query
from cognite_query_lab.domain.validation import validate_query


def build_query(limit: int | None) -> Query:
    pumps: dict[str, Any] = {"nodes": {}}
    if limit is not None:
        pumps["limit"] = limit
    return Query.model_validate({"with": {"pumps": pumps}, "select": {"pumps": {}}})


def limit_issues(limit: int | None) -> list[Issue]:
    issues = validate_query(build_query(limit))
    return [issue for issue in issues if issue.rule is Rule.LIMIT_OUT_OF_RANGE]


@pytest.mark.parametrize("limit", [0, MAX_LIMIT + 1])
def test_reports_limit_outside_allowed_range(limit: int) -> None:
    assert limit_issues(limit) == [
        Issue(
            severity=Severity.ERROR,
            path=("with", "pumps", "limit"),
            rule=Rule.LIMIT_OUT_OF_RANGE,
            message=f"limit must be between 1 and 10000, got {limit}",
        )
    ]


@pytest.mark.parametrize("limit", [None, 1, MAX_LIMIT])
def test_accepts_limit_within_allowed_range(limit: int | None) -> None:
    assert limit_issues(limit) == []


def test_reports_limit_on_edge_result_set() -> None:
    body = {
        "with": {"pumps": {"nodes": {}}, "flows": {"edges": {"from": "pumps"}, "limit": 20_000}},
        "select": {"flows": {}},
    }

    issues = validate_query(Query.model_validate(body))

    assert [issue.path for issue in issues if issue.rule is Rule.LIMIT_OUT_OF_RANGE] == [
        ("with", "flows", "limit")
    ]


def test_effective_limit_falls_back_to_documented_default() -> None:
    assert build_query(None).with_["pumps"].effective_limit == DEFAULT_LIMIT == 100
    assert build_query(250).with_["pumps"].effective_limit == 250

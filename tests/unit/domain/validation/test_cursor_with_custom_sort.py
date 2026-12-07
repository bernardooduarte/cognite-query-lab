from typing import Any

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query

SORT_BY_EXTERNAL_ID = [{"property": ["node", "externalId"], "direction": "descending"}]


def cursor_sort_issues(pumps: dict[str, Any], cursors: dict[str, str] | None) -> list[Issue]:
    body: dict[str, Any] = {"with": {"pumps": pumps}, "select": {"pumps": {}}}
    if cursors is not None:
        body["cursors"] = cursors
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule is Rule.CURSOR_WITH_CUSTOM_SORT]


def test_reports_cursor_on_result_set_with_custom_sort() -> None:
    pumps = {"nodes": {}, "sort": SORT_BY_EXTERNAL_ID}

    assert cursor_sort_issues(pumps, {"pumps": "cursor-1"}) == [
        Issue(
            severity=Severity.WARNING,
            path=("cursors", "pumps"),
            rule=Rule.CURSOR_WITH_CUSTOM_SORT,
            message="cursor on 'pumps' combined with a custom sort only works if the sort "
            "is backed by a cursorable index",
        )
    ]


def test_accepts_cursor_without_custom_sort() -> None:
    assert cursor_sort_issues({"nodes": {}}, {"pumps": "cursor-1"}) == []


def test_accepts_custom_sort_without_cursor() -> None:
    assert cursor_sort_issues({"nodes": {}, "sort": SORT_BY_EXTERNAL_ID}, None) == []

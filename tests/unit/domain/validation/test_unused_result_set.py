from typing import Any

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query


def unused_issues(body: dict[str, Any]) -> list[Issue]:
    issues = validate_query(Query.model_validate(body))
    return [issue for issue in issues if issue.rule is Rule.UNUSED_RESULT_SET]


def test_reports_result_set_neither_chained_nor_selected() -> None:
    body = {
        "with": {"pumps": {"nodes": {}}, "valves": {"nodes": {}}},
        "select": {"pumps": {}},
    }

    assert unused_issues(body) == [
        Issue(
            severity=Severity.WARNING,
            path=("with", "valves"),
            rule=Rule.UNUSED_RESULT_SET,
            message="result set 'valves' is neither selected nor used as 'from'; "
            "it is not run but still adds query processing overhead",
        )
    ]


def test_accepts_result_set_used_only_for_chaining() -> None:
    body = {
        "with": {
            "pumps": {"nodes": {}},
            "flows": {"edges": {"from": "pumps", "maxDistance": 1}},
            "valves": {"nodes": {"from": "flows"}},
        },
        "select": {"valves": {}},
    }

    assert unused_issues(body) == []

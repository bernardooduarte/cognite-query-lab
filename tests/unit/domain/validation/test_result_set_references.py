from typing import Any

from cognite_query_lab.domain.issues import Issue, Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query


def issues_for(body: dict[str, Any], rule: Rule) -> list[Issue]:
    return [issue for issue in validate_query(Query.model_validate(body)) if issue.rule is rule]


def test_reports_from_referring_to_unknown_result_set() -> None:
    body = {"with": {"valves": {"nodes": {"from": "pumps"}}}, "select": {"valves": {}}}

    assert issues_for(body, Rule.UNKNOWN_RESULT_SET) == [
        Issue(
            severity=Severity.ERROR,
            path=("with", "valves", "nodes", "from"),
            rule=Rule.UNKNOWN_RESULT_SET,
            message="'from' refers to 'pumps', which is not defined in 'with'",
        )
    ]


def test_reports_cursor_for_unknown_result_set() -> None:
    body = {
        "with": {"pumps": {"nodes": {}}},
        "select": {"pumps": {}},
        "cursors": {"valves": "cursor-1"},
    }

    assert issues_for(body, Rule.UNKNOWN_RESULT_SET) == [
        Issue(
            severity=Severity.ERROR,
            path=("cursors", "valves"),
            rule=Rule.UNKNOWN_RESULT_SET,
            message="cursor refers to 'valves', which is not defined in 'with'",
        )
    ]


def test_accepts_references_to_defined_result_sets() -> None:
    body = {
        "with": {"pumps": {"nodes": {}}, "flows": {"edges": {"from": "pumps"}}},
        "select": {"flows": {}},
        "cursors": {"flows": "cursor-1"},
    }

    assert issues_for(body, Rule.UNKNOWN_RESULT_SET) == []


def test_reports_every_result_set_in_a_cycle() -> None:
    body = {
        "with": {"a": {"edges": {"from": "b"}}, "b": {"nodes": {"from": "a"}}},
        "select": {"a": {}},
    }

    assert issues_for(body, Rule.CIRCULAR_REFERENCE) == [
        Issue(
            severity=Severity.ERROR,
            path=("with", "a", "edges", "from"),
            rule=Rule.CIRCULAR_REFERENCE,
            message="result set 'a' depends on itself: a -> b -> a",
        ),
        Issue(
            severity=Severity.ERROR,
            path=("with", "b", "nodes", "from"),
            rule=Rule.CIRCULAR_REFERENCE,
            message="result set 'b' depends on itself: b -> a -> b",
        ),
    ]


def test_reports_result_set_chained_from_itself() -> None:
    body = {"with": {"a": {"edges": {"from": "a"}}}, "select": {"a": {}}}

    issues = issues_for(body, Rule.CIRCULAR_REFERENCE)

    assert [issue.message for issue in issues] == ["result set 'a' depends on itself: a -> a"]


def test_does_not_report_result_set_that_only_leads_into_a_cycle() -> None:
    body = {
        "with": {
            "a": {"edges": {"from": "b"}},
            "b": {"edges": {"from": "a"}},
            "tail": {"nodes": {"from": "a"}},
        },
        "select": {"tail": {}},
    }

    issues = issues_for(body, Rule.CIRCULAR_REFERENCE)

    assert [issue.path[1] for issue in issues] == ["a", "b"]


def test_accepts_linear_chain() -> None:
    body = {
        "with": {
            "pumps": {"nodes": {}},
            "flows": {"edges": {"from": "pumps"}},
            "valves": {"nodes": {"from": "flows"}},
        },
        "select": {"valves": {}},
    }

    assert issues_for(body, Rule.CIRCULAR_REFERENCE) == []

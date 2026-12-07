from cognite_query_lab.application.execute_query import execute_query
from cognite_query_lab.domain.issues import Rule, Severity
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.results import QueryResult


class RecordingPort:
    def __init__(self) -> None:
        self.received: list[Query] = []

    def query(self, query: Query) -> QueryResult:
        self.received.append(query)
        return QueryResult(items={}, next_cursor={})


def test_does_not_call_the_port_when_validation_finds_errors() -> None:
    port = RecordingPort()
    query = Query.model_validate(
        {"with": {"pumps": {"nodes": {}, "limit": 0}}, "select": {"pumps": {}}}
    )

    execution = execute_query(query, port)

    assert execution.result is None
    assert [issue.rule for issue in execution.issues] == [Rule.LIMIT_OUT_OF_RANGE]
    assert port.received == []


def test_runs_the_query_and_keeps_warnings() -> None:
    port = RecordingPort()
    query = Query.model_validate(
        {"with": {"pumps": {"nodes": {}}, "unused": {"nodes": {}}}, "select": {"pumps": {}}}
    )

    execution = execute_query(query, port)

    assert execution.result == QueryResult(items={}, next_cursor={})
    assert [issue.severity for issue in execution.issues] == [Severity.WARNING]
    assert port.received == [query]

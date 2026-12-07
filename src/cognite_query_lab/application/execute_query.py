from dataclasses import dataclass

from cognite_query_lab.domain.issues import Issue, Severity
from cognite_query_lab.domain.ports import InstanceQueryPort
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.results import QueryResult
from cognite_query_lab.domain.validation import validate_query


@dataclass(frozen=True)
class Execution:
    issues: list[Issue]
    result: QueryResult | None


def execute_query(query: Query, port: InstanceQueryPort) -> Execution:
    issues = validate_query(query)
    if any(issue.severity is Severity.ERROR for issue in issues):
        return Execution(issues=issues, result=None)
    return Execution(issues=issues, result=port.query(query))

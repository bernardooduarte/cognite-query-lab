from dataclasses import dataclass

from cognite_query_lab.domain.explanation import Block, RenderedCode, describe_query
from cognite_query_lab.domain.issues import Issue, Severity
from cognite_query_lab.domain.ports import QueryCodeRenderer
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query


@dataclass(frozen=True)
class Explanation:
    issues: list[Issue]
    industrial_model: RenderedCode
    blocks: list[Block]

    @property
    def valid(self) -> bool:
        return all(issue.severity is not Severity.ERROR for issue in self.issues)


def explain_query(query: Query, renderer: QueryCodeRenderer) -> Explanation:
    return Explanation(
        issues=validate_query(query),
        industrial_model=renderer.render(query),
        blocks=describe_query(query),
    )

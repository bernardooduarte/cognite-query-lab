from typing import Protocol

from cognite_query_lab.domain.explanation import RenderedCode
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.results import QueryResult


class InstanceQueryPort(Protocol):
    def query(self, query: Query) -> QueryResult: ...


class QueryCodeRenderer(Protocol):
    def render(self, query: Query) -> RenderedCode: ...

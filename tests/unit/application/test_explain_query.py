from cognite_query_lab.application.explain_query import explain_query
from cognite_query_lab.domain.explanation import RenderedCode
from cognite_query_lab.domain.issues import Rule
from cognite_query_lab.domain.query import Query


class FixedRenderer:
    def __init__(self, rendered: RenderedCode) -> None:
        self.rendered = rendered
        self.received: list[Query] = []

    def render(self, query: Query) -> RenderedCode:
        self.received.append(query)
        return self.rendered


def test_combines_issues_code_and_blocks() -> None:
    query = Query.model_validate(
        {"with": {"pumps": {"nodes": {}, "limit": 20000}}, "select": {"pumps": {}}}
    )
    renderer = FixedRenderer(RenderedCode(code="statement = ...\n", unsupported=[], notes=[]))

    explanation = explain_query(query, renderer)

    assert [issue.rule for issue in explanation.issues] == [Rule.LIMIT_OUT_OF_RANGE]
    assert explanation.industrial_model.code == "statement = ...\n"
    assert renderer.received == [query]
    assert [block.path for block in explanation.blocks] == [("with", "pumps"), ("select", "pumps")]
    assert not explanation.valid


def test_a_query_without_errors_is_valid() -> None:
    query = Query.model_validate({"with": {"pumps": {"nodes": {}}}, "select": {"pumps": {}}})

    explanation = explain_query(query, FixedRenderer(RenderedCode(None, [("with",)], [])))

    assert explanation.valid

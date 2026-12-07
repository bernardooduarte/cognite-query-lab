from typing import Annotated

from fastapi import Body, FastAPI

from cognite_query_lab import __version__
from cognite_query_lab.api.examples import EXPLAIN_EXAMPLES
from cognite_query_lab.api.schemas import ExplainResponse
from cognite_query_lab.application.explain_query import explain_query
from cognite_query_lab.composition import build_code_renderer
from cognite_query_lab.domain.ports import QueryCodeRenderer
from cognite_query_lab.domain.query import Query

DESCRIPTION = """
Explains a body for the Cognite Data Modeling query endpoint
(`POST /models/instances/query`) without calling CDF.

For each query it returns:

- the validation issues found by the local rules
- the equivalent `industrial-model` code, or the parts the library cannot express
- a plain-English description of every block

Reference: [Querying in Data Modeling](https://docs.cognite.com/cdf/dm/dm_concepts/dm_querying)
and the [query API](https://docs.cognite.com/20230101/instances/query-nodesedges).
"""

EXPLAIN_DESCRIPTION = """
Send the same JSON body you would send to `POST /models/instances/query`.

A body that is not a query at all (unknown filter operator, a result set with both `nodes`
and `edges`, a wrong type) is rejected with 422. A well-formed query is always explained,
even when it has issues; check `valid` and `issues`.
"""


def create_app(renderer: QueryCodeRenderer) -> FastAPI:
    app = FastAPI(
        title="cognite-query-lab",
        summary="Validate and explain Cognite Data Modeling queries offline.",
        description=DESCRIPTION,
        version=__version__,
        openapi_tags=[
            {"name": "explain", "description": "Validation, translation and explanation."}
        ],
    )

    @app.post(
        "/explain",
        tags=["explain"],
        summary="Explain a query",
        description=EXPLAIN_DESCRIPTION,
        response_model=ExplainResponse,
        response_description="Issues, industrial-model code and a description of every block.",
        responses={422: {"description": "The body is not a well-formed query."}},
    )
    def explain(
        query: Annotated[
            Query,
            Body(
                description="A request body for `POST /models/instances/query`.",
                openapi_examples=EXPLAIN_EXAMPLES,
            ),
        ],
    ) -> ExplainResponse:
        return ExplainResponse.from_explanation(explain_query(query, renderer))

    return app


app = create_app(build_code_renderer())

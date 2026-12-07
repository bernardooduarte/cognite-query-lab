# cognite-query-lab

A study lab for the Cognite Data Modeling query endpoint (`POST /models/instances/query`).
I use it to learn how a query is structured and which validation rules apply, without needing a CDF project.

The same query is followed through three layers:

1. The raw REST body
2. `cognite-sdk` (`client.data_modeling.instances.query`)
3. `industrial-model`

## Status

The query model, the validator, an in-memory adapter, adapters for `cognite-sdk` and
`industrial-model`, contract tests across them, and an HTTP API that explains a query are in place.

## Layout

```
src/cognite_query_lab/
  domain/        query models and validation rules, no I/O
  application/   use cases
  adapters/      in-memory, cognite-sdk and industrial-model implementations
  api/           FastAPI app with POST /explain
tests/
  unit/          one module at a time
  contract/      the same cases against every adapter
  fixtures/      documentation examples and contract cases
```

`domain` must not import from `adapters` or `api`. Outside systems are reached through a port.

## Setup

Requires [uv](https://docs.astral.sh/uv/). Python 3.12 is pinned in `.python-version`; the package supports 3.11+.

```powershell
uv sync
```

## Checks

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## In-memory adapter

`adapters/in_memory.py` runs queries against a small graph in `adapters/sample_graph.py`:

```
pump42 --flows-to--> valve1 --flows-to--> valve3
pump42 --flows-to--> valve2
pump43 --flows-to--> valve4
pump44
```

Property data is stored per container (`equipment/Pump`, `equipment/Valve`), and the views
`Pump/v1` and `Valve/v1` map onto them, so `hasData` works with both views and containers.

Simulated:

- node result sets with `from` an edge set, `chainTo` and `filter`
- edge result sets with `from`, `direction`, `maxDistance` (unbounded when unset), `chainTo` and `filter`
- filters `equals`, `in`, `prefix`, `hasData`, `and`, `or`, `not`, with parameter references
- `limit` per result set, applied before chaining
- `select` with `sources` and `properties` (including `*`)
- `cursors` and `nextCursor` per selected result set

Anything else is rejected with `UnsupportedQueryError`, listing the JSON path of each part that is
not simulated: `through`, `sort`, `postSort`, `nodeFilter`, `terminationFilter`, `limitEach`, the
remaining filter operators, `select.sort`, `select.limit` and `includeTyping`.

Not modelled at all:

- the 408 Request Timeout returned by long-running queries
- traversal cost and the nested-loop execution of graph queries
- indexes: b-tree indexes for direct relations and cursorable indexes for sorted pagination
- result order; the fake sorts by space and external id, the API gives no order without `sort`
- how `limit` limits when to start a recursive traversal
- instance versions and timestamps; every instance reports version 1 and a fixed time

The API reference does not state the key format of the second level of `properties`. `cognite-sdk`
parses `"Pump/v1"` into `ViewId("equipment", "Pump", "v1")`, which is the format used here. Whether
`nextCursor` covers result sets that are not selected is still unconfirmed.

## cognite-sdk adapter

`adapters/cognite_sdk.py` builds `Query`, `NodeResultSetExpression`, `EdgeResultSetExpression`,
`Select`, `SourceSelector`, `InstanceSort` and the classes in `cognite.client.data_classes.filters`
explicitly, then calls `client.data_modeling.instances.query`. `Query.load` exists and is used in
the tests as a reference for the translation.

Node result sets always get an explicit `direction`. The SDK constructor defaults to `outwards` and
always sends it, while the API defaults to `inwards` when the field is missing, so leaving it to the
SDK would reverse direct relation traversals that do not set a direction.

Node and edge payloads are mapped back with `dump(camel_case=True)`. The SDK reports an instance
without selected properties as `"properties": {}`; the adapter drops the empty object.

## industrial-model adapter

`adapters/industrial_model.py` translates a narrower subset into `select(Model).where(...)` and runs
it with `Engine.query` or `Engine.query_all_pages`. Read from the installed package (2.0.2):

- a statement targets one view; the result set is named after the view external id and its filter
  always starts with `hasData` on that view
- there are no query parameters, so parameter references are resolved to literal values
- the default limit is 1000, not the API default of 100; the adapter always sets the limit
- `.desc()` sends `nullsFirst: true` and `.asc()` sends `nullsFirst: false`; an explicit
  `nullsFirst` in the query is rejected
- relations declared on the model become extra result sets: `through` for direct relations,
  `through` with `inwards` for reverse ones, and a single-hop edge set for edge properties
- `validation_mode` applies to the response, not the query: each item is validated into the model;
  `raiseOnError` raises on the first item that does not fit and `ignoreOnError` drops it
- `edge_id_factory` is only used by `upsert`, to build the id of each edge written for a relation
- instance metadata (version, timestamps) is not kept on the models, so the adapter cannot return it

Supported: a single node result set with a root `hasData` on one view that has a registered model,
filters `equals`, `in`, `prefix`, `exists`, `range`, `containsAny`, `containsAll`, `and`, `or`,
`not` on the root view or on `externalId` and `space`, `sort` without `nullsFirst`, `limit` and
`cursors`. Anything else raises `UnsupportedQueryError`.

The tests run the real `Engine` offline: a stub client answers `instances.query` and a
`ViewMapperCache` supplies the view schema, so nothing reaches CDF.

## Contract tests

`tests/fixtures/contract_cases.json` holds queries over the sample graph and the external ids each
selected result set must return. `tests/contract` runs every case against every adapter. An adapter
must either return exactly the expected instances or raise `UnsupportedQueryError` for the cases it
is declared to refuse; a wrong answer and an unexpected refusal both fail.

| Adapter | Backend | Refuses |
|---|---|---|
| `in-memory` | the sample graph | nothing |
| `cognite-sdk` | a fake endpoint over the sample graph | nothing |
| `industrial-model` | a fake endpoint over the sample graph | multiple result sets, edge result sets |
| `cdf-cognite-sdk` | a real CDF project | nothing |
| `cdf-industrial-model` | a real CDF project | multiple result sets, edge result sets |

The fake endpoint receives what the library would put on the wire: `query.dump(camel_case=True)`,
passed through JSON, the same body `instances.query` posts. It answers with `items` and
`nextCursor`, which are loaded with `QueryResult.load` the way the SDK loads a real response. So the
offline runs cover the full translation in both directions, not only the in-memory engine.

The API reference types each value of `cursors` as a string and does not mention `null`. The SDK
still sends `null` for every selected result set when no cursor is given (`dict.fromkeys(select)`
in `Query`). The query model follows the reference, so the fake endpoint drops null cursors before
parsing the body.

The `cdf` tests are skipped unless `USE_REAL_CDF` is enabled. They expect the sample graph to exist
in the project: the `Pump` and `Valve` containers and `v1` views in the `equipment` space, the nodes
and `types/flows-to` edges from `adapters/sample_graph.py`, and no other instances with data in
those containers.
Nothing here writes to CDF; loading that data is a separate step.

```powershell
uv run pytest -m "not cdf"
uv run --env-file .env pytest -m cdf
```

## Explain API

`POST /explain` takes the same JSON body as `POST /models/instances/query` and returns, without
calling CDF:

- `valid` and `issues`: the result of the local validation rules
- `industrialModel`: Python code that builds the same query with `industrial-model`, the notes on
  what differs from the raw query (renamed result set, inlined parameters, the added `hasData`),
  or the JSON paths the library cannot express
- `blocks`: a plain-English description of every result set, selection, parameter and cursor

A body that does not parse as a query is rejected with 422.

```powershell
uv run uvicorn cognite_query_lab.api.app:app --reload
```

Swagger UI is served at `http://127.0.0.1:8000/docs`, with three request examples: a single-view
query, the pump and valve traversal from the documentation, and a query with issues.

The generated code is not a template. It is written from the `Statement` that the
`industrial-model` adapter builds, and a test runs it and compares the resulting statement with
the adapter's.

The descriptions only say what the documentation states. The direction of a direct relation
traversal is reported as `inwards` or `outwards`, because the documentation explains it with images
only.

## Configuration

Everything runs against the in-memory adapter by default. `composition.build_query_port` switches
to the `cognite-sdk` adapter when `USE_REAL_CDF` is `true`, `1` or `yes`, and fails fast when a
setting is missing.

| Variable | Used for |
|---|---|
| `COGNITE_PROJECT`, `COGNITE_BASE_URL` | `ClientConfig` |
| `COGNITE_TOKEN_URL`, `COGNITE_CLIENT_ID`, `COGNITE_CLIENT_SECRET` | `OAuthClientCredentials` |
| `COGNITE_SCOPES` | comma-separated scopes |
| `COGNITE_DATA_MODEL_SPACE`, `_EXTERNAL_ID`, `_VERSION` | the `industrial-model` engine |

Copy `.env.example` to `.env` and pass it explicitly; `.env` is never committed:

```powershell
uv run --env-file .env pytest
```

## References

- [Querying in Data Modeling](https://docs.cognite.com/cdf/dm/dm_concepts/dm_querying)
- [Query nodes/edges API](https://docs.cognite.com/20230101/instances/query-nodesedges)
- [cognite-sdk `instances.query`](https://cognite-sdk-python.readthedocs-hosted.com/en/stable/generated/cognite.client.AsyncCogniteClient.data_modeling.instances.query.html)
- [industrial-model on PyPI](https://pypi.org/project/industrial-model/)

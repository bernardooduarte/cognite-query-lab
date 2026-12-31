# cognite-query-lab

A study lab for the Cognite Data Modeling query endpoint (`POST /models/instances/query`).
I use it to learn how a query is structured and which rules apply, without needing a CDF project.
It is a personal study project; the sample data is made up.

The same query is followed through three layers:

1. the raw REST body
2. `cognite-sdk` (`client.data_modeling.instances.query`)
3. `industrial-model`

It contains a typed model of the query body, a validator, three adapters that run queries
(in memory, through `cognite-sdk`, through `industrial-model`), contract tests that hold them to the
same answers, and an HTTP API that explains a query.

## Quick start

Requires [uv](https://docs.astral.sh/uv/). Python 3.12 is pinned in `.python-version`; the package
supports 3.11+.

```powershell
uv sync
uv run pytest
uv run uvicorn cognite_query_lab.api.app:app --reload
```

Then open `http://127.0.0.1:8000/docs` and try the examples of `POST /explain`.

## Study trail

[`docs/`](docs/README.md) walks through the layers in order:

1. [The REST body](docs/01-rest-query.md)
2. [cognite-sdk](docs/02-cognite-sdk.md)
3. [industrial-model](docs/03-industrial-model.md)
4. [Checklist](docs/04-checklist.md)

## Layout

```
src/cognite_query_lab/
  domain/        query model, validation rules, explanations, ports; no I/O
  application/   use cases: execute a query, explain a query
  adapters/      in-memory, cognite-sdk and industrial-model implementations
  api/           FastAPI app with POST /explain
  composition.py picks the adapters from the environment
tests/
  unit/          one module at a time
  contract/      the same cases against every adapter
  fixtures/      documentation examples and contract cases
docs/            the study trail
```

`domain` does not import from `adapters` or `api`. Outside systems are reached through two ports:
`InstanceQueryPort` runs a query and `QueryCodeRenderer` prints equivalent code.

## Explain API

`POST /explain` takes the same JSON body as `POST /models/instances/query` and returns, without
calling CDF:

- `valid` and `issues`: the result of the validation rules, each with a JSON path
- `industrialModel`: Python code that builds the same query with `industrial-model`, notes on what
  differs from the raw query (renamed result set, inlined parameters, the added `hasData`), or the
  JSON paths the library cannot express
- `blocks`: a plain-English description of every result set, selection, parameter and cursor

For example, this request asks for the manufacturer of up to 10 pumps:

```json
{
  "with": {
    "pumps": {
      "nodes": {"filter": {"hasData": [{"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}]}},
      "limit": 10
    }
  },
  "select": {
    "pumps": {
      "sources": [{
        "source": {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"},
        "properties": ["manufacturer"]
      }]
    }
  }
}
```

The response is valid, has no issues, and includes the equivalent `industrial-model` code:

```python
statement = (
    select(Pump)
    .limit(10)
)
result = engine.query(statement)
```

and a description of each block:

> Node result set over all nodes. Keeps nodes where has data in view equipment:Pump/v1. Returns at most 10 nodes.

With `"limit": 20000`, the query is reported as invalid:

```json
{
  "severity": "error",
  "rule": "limit-out-of-range",
  "path": ["with", "pumps", "limit"],
  "message": "limit must be between 1 and 10000, got 20000"
}
```

A body that does not parse as a query is rejected with 422. Swagger UI has three request examples:
a single-view query, the pump and valve traversal from the documentation, and a query with issues.
A test checks that each example behaves as its description says.

The generated code is not a template. It is written from the `Statement` that the
`industrial-model` adapter builds, and a test runs it and compares the resulting statement with the
adapter's.

## Adapters

### In memory

`adapters/in_memory.py` runs queries against the graph in `adapters/sample_graph.py`:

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
- edge result sets with `from`, `direction`, `maxDistance` (unlimited when unset), `chainTo` and
  `filter`
- filters `equals`, `in`, `prefix`, `hasData`, `and`, `or`, `not`, with parameter references
- `limit` per result set, applied before chaining
- `select` with `sources` and `properties` (including `*`)
- `cursors` and `nextCursor` per selected result set

Anything else raises `UnsupportedQueryError` with the JSON path of each part that is not simulated:
`through`, `sort`, `postSort`, `nodeFilter`, `terminationFilter`, `limitEach`, the remaining filter
operators, `select.sort`, `select.limit` and `includeTyping`.

Not modelled at all:

- the 408 Request Timeout returned by long-running queries
- traversal cost and the nested-loop execution of graph queries
- indexes: b-tree indexes for direct relations and cursorable indexes for sorted pagination
- result order; the fake sorts by space and external id, the API gives no order without `sort`
- how `limit` limits when to start a recursive traversal
- instance versions and timestamps; every instance reports version 1 and a fixed time

### cognite-sdk

`adapters/cognite_sdk.py` builds the SDK objects explicitly and calls
`client.data_modeling.instances.query`. Node result sets always get an explicit `direction`, because
the SDK constructor defaults to `outwards` while the API defaults to `inwards`. Details in
[docs/02-cognite-sdk.md](docs/02-cognite-sdk.md).

### industrial-model

`adapters/industrial_model.py` translates a single-view subset into `select(Model).where(...)` and
runs it with `Engine.query` or `Engine.query_all_pages`. Supported: one node result set with a root
`hasData` on a view that has a model in `adapters/equipment_models.py`; filters `equals`, `in`,
`prefix`, `exists`, `range`, `containsAny`, `containsAll`, `and`, `or`, `not`; `sort` without
`nullsFirst`; `limit`; `cursors`. Anything else raises `UnsupportedQueryError`. Details in
[docs/03-industrial-model.md](docs/03-industrial-model.md).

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

The fake endpoint receives what the SDK puts on the wire, `query.dump(camel_case=True)` passed
through JSON, and its answer is loaded with `QueryResult.load`, so the offline runs cover the
translation in both directions. It drops the null cursors the SDK sends on a first page, which the
API reference does not mention.

The `cdf` tests are skipped unless `USE_REAL_CDF` is enabled. They expect the sample graph to exist
in the project: the `Pump` and `Valve` containers and `v1` views in the `equipment` space, the nodes
and `types/flows-to` edges from `adapters/sample_graph.py`, and no other instances with data in
those containers. Nothing here writes to CDF; loading that data is a separate step.

## Configuration

Everything runs offline by default. `composition.build_query_port` switches to the `cognite-sdk`
adapter when `USE_REAL_CDF` is `true`, `1` or `yes`, and fails fast when a setting is missing.

| Variable | Used for |
|---|---|
| `COGNITE_PROJECT`, `COGNITE_BASE_URL` | `ClientConfig` |
| `COGNITE_TOKEN_URL`, `COGNITE_CLIENT_ID`, `COGNITE_CLIENT_SECRET` | `OAuthClientCredentials` |
| `COGNITE_SCOPES` | comma-separated scopes |
| `COGNITE_DATA_MODEL_SPACE`, `_EXTERNAL_ID`, `_VERSION` | the `industrial-model` engine |

Copy `.env.example` to `.env` and pass it explicitly; `.env` is never committed:

```powershell
uv run --env-file .env pytest -m cdf
```

## Checks

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -m "not cdf"
```

`.github/workflows/ci.yml` runs the same steps on every push to `main` and every pull request,
after `uv sync --locked`. Actions are pinned by commit SHA.

## Known gaps

- The API reference does not state the key format of the second level of `properties`;
  `cognite-sdk` parses `"Pump/v1"`, which is the format used here.
- Whether `nextCursor` covers result sets that are not selected is not stated.
- The meaning of `inwards` and `outwards` for direct relations is only shown with images in the
  documentation, so explanations name the direction without interpreting it.
- `circular-reference` is inferred, not a documented rule.
- Not validated yet: the `limitEach` range, at most 5 sort items, at most 50 entries in `with` and
  `select`.

## References

- [Querying in Data Modeling](https://docs.cognite.com/cdf/dm/dm_concepts/dm_querying)
- [Query nodes/edges API](https://docs.cognite.com/20230101/instances/query-nodesedges)
- [cognite-sdk `instances.query`](https://cognite-sdk-python.readthedocs-hosted.com/en/stable/generated/cognite.client.AsyncCogniteClient.data_modeling.instances.query.html)
- [industrial-model on PyPI](https://pypi.org/project/industrial-model/)

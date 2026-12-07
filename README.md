# cognite-query-lab

A study lab for the Cognite Data Modeling query endpoint (`POST /models/instances/query`).
I use it to learn how a query is structured and which validation rules apply, without needing a CDF project.

The same query is followed through three layers:

1. The raw REST body
2. `cognite-sdk` (`client.data_modeling.instances.query`)
3. `industrial-model`

## Status

The query model, the validator and an in-memory adapter are in place. Adapters for `cognite-sdk`
and `industrial-model` come next.

## Layout

```
src/cognite_query_lab/
  domain/        query models and validation rules, no I/O
  application/   use cases
  adapters/      in-memory, cognite-sdk and industrial-model implementations
  api/           HTTP interface
tests/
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

Two details of the response are not confirmed by the API reference and should be checked against
a real project: the key format of the second level of `properties` (`"Pump/v1"` here) and whether
`nextCursor` covers result sets that are not selected.

## Configuration

Everything runs against an in-memory fake by default. Copy `.env.example` to `.env` only when
pointing the real adapters at a CDF project. `.env` is never committed.

## References

- [Querying in Data Modeling](https://docs.cognite.com/cdf/dm/dm_concepts/dm_querying)
- [Query nodes/edges API](https://docs.cognite.com/20230101/instances/query-nodesedges)
- [cognite-sdk `instances.query`](https://cognite-sdk-python.readthedocs-hosted.com/en/stable/generated/cognite.client.AsyncCogniteClient.data_modeling.instances.query.html)
- [industrial-model on PyPI](https://pypi.org/project/industrial-model/)

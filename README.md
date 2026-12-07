# cognite-query-lab

A study lab for the Cognite Data Modeling query endpoint (`POST /models/instances/query`).
I use it to learn how a query is structured and which validation rules apply, without needing a CDF project.

The same query is followed through three layers:

1. The raw REST body
2. `cognite-sdk` (`client.data_modeling.instances.query`)
3. `industrial-model`

## Status

Early setup. The package skeleton and tooling are in place; the query model and validator come next.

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

## Configuration

Everything runs against an in-memory fake by default. Copy `.env.example` to `.env` only when
pointing the real adapters at a CDF project. `.env` is never committed.

## References

- [Querying in Data Modeling](https://docs.cognite.com/cdf/dm/dm_concepts/dm_querying)
- [Query nodes/edges API](https://docs.cognite.com/20230101/instances/query-nodesedges)
- [cognite-sdk `instances.query`](https://cognite-sdk-python.readthedocs-hosted.com/en/stable/generated/cognite.client.AsyncCogniteClient.data_modeling.instances.query.html)
- [industrial-model on PyPI](https://pypi.org/project/industrial-model/)

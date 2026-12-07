# 3. industrial-model

`industrial-model` puts typed models on top of `cognite-sdk`. A model is a pydantic class named
after a view; a statement is built with `select`, `where`, `sort` and `limit`; the `Engine` turns
it into an SDK `Query`. `adapters/industrial_model.py` translates the domain model into a
statement, and `adapters/industrial_model_code.py` prints the equivalent Python code for
`POST /explain`.

## The same query

```python
class Pump(ViewInstance):
    manufacturer: str | None = None
    rated_flow: float | None = None


statement = (
    select(Pump)
    .where(col(Pump.manufacturer) == "Acme", col(Pump.rated_flow) >= 100)
    .desc(Pump.rated_flow)
    .limit(10)
)
page = engine.query(statement)
everything = engine.query_all_pages(select(Pump))
```

`Pump.rated_flow` is not a value: the model's metaclass turns a field name into a `Column` that
holds the property alias (`ratedFlow`). `col(...)` wraps it, and the operators build expressions.

| JSON | industrial-model |
|---|---|
| `equals` | `col(x) == v` or `.equals_(v)` |
| `in` | `.in_([...])` |
| `prefix` | `.prefix(v)` |
| `exists` | `.exists_()`; `col(x) == None` becomes "not exists" |
| `range` | `<`, `<=`, `>`, `>=`, one comparison per bound |
| `containsAny` / `containsAll` | `.contains_any_([...])` / `.contains_all_([...])` |
| `nested` | `.nested_(expression)` |
| `and` / `or` / `not` | `and_`, `or_`, `not_`, or `&` and `\|` |
| `hasData` | added automatically for the model's view |
| `{"parameter": ...}` | not available; the value is inlined |
| `instanceReferences`, `matchAll`, `overlaps` | not available |

## What it decides for you

Read from the installed source of version 2.0.2:

- One statement targets one view. The result set is named after the view external id (`Pump`, not
  `pumps`), and its filter always starts with `hasData` on that view.
- There are no query parameters.
- The default limit is 1000, not the API default of 100. The adapter always sets the limit, so the
  same query gives the same page size in every layer.
- `.desc()` sends `nullsFirst: true` and `.asc()` sends `nullsFirst: false`.
- Relations declared on the model add result sets: `through` for direct relations, `through` with
  `inwards` for reverse ones, and a single-hop edge set plus a node set for edge properties.
- The node result set is built with the SDK constructor, so it carries `direction: "outwards"` even
  without `through`.
- The `Query` object is reused and changed between pages by `query_all_pages`, which loops until a
  page is shorter than the limit or there is no cursor.

## `validation_mode`

It applies to the response, not to the query. After each page arrives, every item is validated
into the model:

- `raiseOnError`, the default, raises the pydantic error on the first item that does not fit;
- `ignoreOnError` drops that item silently.

With `ignoreOnError`, a pump whose `ratedFlow` is `"fast"` simply disappears from the result. The
count is wrong and nothing says so, which is why I keep the default.

## `edge_id_factory`

A method required on `WritableViewInstance`. It is only called by `upsert`: when a model writes an
edge relation, the library asks it for the id of each new edge. It plays no part in queries.

## Offline engine

`Engine(cognite_client, data_model_id, view_mapper_cache)` normally reads the view schemas from
CDF. A `ViewMapperCache` built from `ViewSchema` and `ViewProperty` supplies them instead, and a
stub client answers `instances.query`. The sync `Engine` methods call `asyncio.run`, so they cannot
run inside an event loop; `/explain` only builds statements and never runs them.

## What the adapter supports

A single node result set with a root `hasData` on one view that has a registered model; filters
`equals`, `in`, `prefix`, `exists`, `range`, `containsAny`, `containsAll`, `and`, `or`, `not` on
that view or on `externalId` and `space`; `sort` without `nullsFirst`; `limit`; `cursors`.
Everything else raises `UnsupportedQueryError` with the JSON path of each part, and `/explain`
reports those paths instead of code.

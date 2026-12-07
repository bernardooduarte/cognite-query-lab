# 2. cognite-sdk

`client.data_modeling.instances.query(query, include_typing=False)` takes a `Query` object and
returns a `QueryResult`. `adapters/cognite_sdk.py` builds that object explicitly from the domain
model, and `tests/unit/adapters/test_cognite_sdk.py` checks the translation against the SDK's own
`Query.load`.

## The classes

| REST | cognite-sdk |
|---|---|
| the body | `Query(with_=..., select=..., parameters=..., cursors=...)` |
| `{"nodes": ...}` | `NodeResultSetExpression(from_, filter, through, direction, chain_to, sort, limit)` |
| `{"edges": ...}` | `EdgeResultSetExpression(from_, filter, node_filter, termination_filter, max_distance, direction, limit_each, chain_to, sort, post_sort, limit)` |
| an entry of `select` | `Select(sources=[SourceSelector(view_id, properties)], sort, limit)` |
| a sort item | `InstanceSort(property, direction, nulls_first)` |
| `through` | `PropertyId(ViewId(...) or ContainerId(...), identifier)` |
| `{"parameter": "x"}` | `filters.ParameterValue("x")` |

Filters live in `cognite.client.data_classes.filters` with the same names as the JSON keys:
`Equals`, `In`, `Range`, `Overlaps`, `Prefix`, `Exists`, `ContainsAny`, `ContainsAll`, `HasData`,
`Nested`, `InstanceReferences`, `MatchAll`, `And`, `Or`, `Not`. `And`, `Or` and `Not` can also be
written with `&`, `|` and `~`.

`HasData` takes views and containers in separate lists and always serializes views first. The
original order is lost; the meaning is not.

## What the SDK puts on the wire

The request body is `query.dump(camel_case=True)`, plus `includeTyping` when it is requested
(`_query_or_sync` in `cognite/client/_api/data_modeling/instances.py`). Two details of that dump
matter.

**Node direction.** The `NodeResultSetExpression` constructor defaults `direction` to `outwards`
and always sends it. The API defaults to `inwards` when the field is missing. A raw body without
`direction` and an SDK object without `direction` therefore traverse a direct relation in opposite
directions. The adapter always passes the effective direction explicitly;
`test_keeps_api_default_direction_that_the_sdk_constructor_would_flip` pins this down.

**Null cursors.** When no cursor is given, `Query` sets `cursors = dict.fromkeys(select)`, so the
first page is sent with `"cursors": {"pumps": null}` for every selected result set. The API
reference types cursor values as strings and does not mention `null`. The domain model follows the
reference; the fake endpoint in the contract tests drops null cursors before parsing.

## The response

The SDK loads the response with
`QueryResult.load(items, query.instance_type_by_result_expression(), cursors=nextCursor)`.

- `QueryResult` behaves like a dict: `result["pumps"]` is a `NodeListWithCursor` or an
  `EdgeListWithCursor`. An empty list cannot say whether it holds nodes or edges, which is why the
  loader needs the type per result set from the query.
- `result.cursors` holds the next cursors.
- `Node.dump()` reports an instance without selected properties as `"properties": {}`. The adapter
  drops the empty object so it matches the REST response.

## The client

```python
credentials = OAuthClientCredentials(token_url=..., client_id=..., client_secret=..., scopes=[...])
config = ClientConfig(client_name=..., project=..., credentials=credentials, base_url=...)
client = CogniteClient(config)
```

`adapters/cognite_sdk.py` reads those values from the `COGNITE_*` environment variables and lists
every missing one at once. Nothing calls CDF unless `USE_REAL_CDF` is enabled.

## Offline, but on the real code path

The contract tests do not mock the SDK adapter's translation. They hand it a `run` function that
does what `_query_or_sync` does: dump the query to JSON, post it to a fake endpoint backed by the
in-memory graph, and load the answer with `QueryResult.load`. Breaking the edge direction in the
adapter makes the contract fail, which is how I checked that the test can catch it.

# 1. The REST body

`POST /models/instances/query` takes one JSON object. The model in
`src/cognite_query_lab/domain/query.py` mirrors it field by field.

```json
{
  "with": {
    "pumps": {"nodes": {"filter": {"equals": {"property": ["node", "externalId"],
                                              "value": {"parameter": "pumpExternalId"}}}},
              "limit": 1},
    "pump_flows_to_valves": {"edges": {"from": "pumps", "maxDistance": 1, "direction": "outwards",
                                       "filter": {"equals": {"property": ["edge", "type"],
                                                             "value": {"space": "types",
                                                                       "externalId": "flows-to"}}}}},
    "valves": {"nodes": {"from": "pump_flows_to_valves"}}
  },
  "parameters": {"pumpExternalId": "pump42"},
  "select": {"pumps": {}, "valves": {}}
}
```

This is the pump and valve example from the documentation, kept in
`tests/fixtures/doc_examples/pump_flows_to_valves.json`.

## The parts

| Key | What it holds |
|---|---|
| `with` | Named result set expressions. Each is either `nodes` or `edges`, never both. |
| `select` | Which result sets come back, and which properties from which views. |
| `parameters` | Values that filters refer to as `{"parameter": "name"}`. |
| `cursors` | One cursor per result set, from a previous response's `nextCursor`. |
| `includeTyping` | Asks for property type information in the response. |

A result set that is in `with` but not in `select` is not returned. It can still feed another
result set through `from`.

### Node result sets

- `from` chains from another result set. Without `from`, the filter runs over all nodes.
- `through` names a direct relation property (view or container, plus `identifier`). It is
  required when `from` is a node result set.
- `direction` applies only with `through`. Default `inwards`. The documentation shows the meaning of
  `inwards` and `outwards` for direct relations with images only, so I keep to the names.
- `chainTo` applies when `from` is an edge result set. Default `destination`. With edges followed
  `outwards`, `destination` picks `endNode` and `source` picks `startNode`. With edges followed
  `inwards`, it is the other way round.

### Edge result sets

- `from` is the start set; `direction` defaults to `outwards`.
- `maxDistance` is the number of hops. When unset the traversal is unlimited, but the result set
  still respects its `limit`.
- `filter` applies to the edges, `nodeFilter` to the node on the other side, and
  `terminationFilter` stops the traversal at matching nodes.
- `limitEach` (1 to 2000) limits edges per source node and only has meaning with `maxDistance=1`
  and `from`.
- `sort` works as expected only with `maxDistance=1`; a recursive traversal needs `postSort`.

### Common fields

- `limit`: default 100, minimum 1, maximum 10000. For a traversal it limits how many edges are
  discovered, so the full graph is not walked to find "the 100 newest".
- `sort` and `postSort`: at most 5 items each.
- `with` and `select`: 1 to 50 entries.

## Filters

`equals`, `in`, `range`, `overlaps`, `prefix`, `exists`, `containsAny`, `containsAll`, `hasData`,
`nested`, `instanceReferences`, `matchAll`, and the combinators `and`, `or`, `not`. Each filter is
an object with exactly one key; `domain/filters.py` uses that key as the discriminator, so an
unknown key fails with one clear message instead of a dozen union errors.

A property is a path:

- `["node", "externalId"]` or `["edge", "type"]` for instance attributes;
- `["space", "View/version", "property"]` for view properties;
- `["space", "Container", "property"]` for container properties.

## The response

`items` holds one list per selected result set. `nextCursor` holds a cursor per result set when
more data is available. Instance properties are nested by space, then by view or container, then by
property. The API reference does not state the key format of the second level; the SDK parses
`"Pump/v1"`, so that is what I use.

The reference does not say whether `nextCursor` covers result sets that are not selected.

## Validation rules

`domain/validation.py` runs one check per rule and returns every issue it finds, with a JSON path.

| Rule | Severity | Why |
|---|---|---|
| `unknown-result-set` | error | `from` or `cursors` names a result set that is not in `with`. |
| `circular-reference` | error | Result sets depend on each other in a loop. The documentation does not state this rule; I infer it because a chain needs a start. |
| `through-required` | error | `from` is a node result set and `through` is missing. |
| `chain-to-without-edge-source` | warning | `chainTo` only applies when `from` is an edge result set. |
| `limit-each-without-effect` | warning | `limitEach` needs `from` and `maxDistance=1`. |
| `limit-out-of-range` | error | `limit` outside 1 to 10000. |
| `unknown-parameter` | error | A filter refers to a parameter that is not defined. |
| `parameter-type-mismatch` | error | For example a string given to `in`, which needs a list. |
| `cursor-with-custom-sort` | warning | Paging a custom sort only works with a cursorable index. |
| `sort-on-recursive-traversal` | warning | Use `postSort` when `maxDistance` is not 1. |
| `inwards-direct-relation` | warning | Inwards traversal of a list direct relation cannot run on `/query`; `/search` handles it. |
| `unused-result-set` | warning | Neither selected nor used by `from`: not run, still processed. |

Not checked yet: `limitEach` range, at most 5 sort items, at most 50 entries in `with` and `select`.

## Running it offline

`adapters/in_memory.py` runs these queries over a small graph (three pumps, four valves, four
`flows-to` edges). Its README section lists what it simulates and what it rejects with
`UnsupportedQueryError`. The contract cases in `tests/fixtures/contract_cases.json` are a compact
set of queries with their expected answers, worth reading next to this page.

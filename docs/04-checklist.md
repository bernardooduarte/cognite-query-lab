# 4. Checklist

What I should be able to do after the trail. Each item points to where it is exercised.

## The REST body

- [ ] Write a query with a node set, an edge traversal and the nodes it reaches, and say which
      result sets come back (`select`) and which only feed others (`from`).
      `tests/fixtures/doc_examples/pump_flows_to_valves.json`
- [ ] State the defaults without looking: `limit` 100 (1 to 10000), node `direction` `inwards`,
      edge `direction` `outwards`, `chainTo` `destination`, `maxDistance` unlimited.
      `domain/query.py`
- [ ] Say which end of an edge a node set chains to for every combination of `direction` and
      `chainTo`. The `upstream-chains-to-start-nodes` contract case.
- [ ] Explain why `through` is required when `from` is a node result set, and why `chainTo` does
      nothing there.
- [ ] Explain why a recursive traversal sorts with `postSort` and why `limitEach` needs
      `maxDistance=1`.
- [ ] Use `parameters` and say which filters need a list (`in`, `containsAny`, `containsAll`).
- [ ] Page through a result set with `nextCursor` and `cursors`, and say why a custom sort makes
      cursors depend on an index.
- [ ] Read a response: `items` per selected result set and properties nested by space, then
      `View/version`, then property.

## Validation and design

- [ ] Run the validator on a broken query and map each issue to its rule.
      `POST /explain`, example "Query with issues"
- [ ] Explain why the validator returns every issue with a JSON path instead of raising on the
      first one.
- [ ] Explain why `domain` imports nothing from `adapters` or `api`, and what `InstanceQueryPort`
      and `QueryCodeRenderer` decouple.
- [ ] Explain what a contract test proves that unit tests do not, and why an adapter must either
      answer exactly or refuse explicitly.

## cognite-sdk

- [ ] Build the same query with `Query`, `NodeResultSetExpression`, `EdgeResultSetExpression`,
      `Select`, `SourceSelector` and the `filters` classes. `adapters/cognite_sdk.py`
- [ ] Explain why an SDK node set without `direction` can traverse the opposite way from a raw body
      without `direction`.
- [ ] Explain what `"cursors": {"x": null}` on the first request is and where it comes from.
- [ ] Explain why `QueryResult.load` needs the node or edge type of each result set.
- [ ] Configure a client from environment variables without committing a secret.

## industrial-model

- [ ] Write a model for a view and a statement with `where`, `sort`, `limit` and `cursor`.
- [ ] List what the library decides: result set name, `hasData`, no parameters, limit 1000,
      `nullsFirst` from `.asc()` and `.desc()`.
- [ ] Say which queries it cannot express, and read the unsupported paths from `/explain`.
- [ ] Explain why `ignoreOnError` can silently return fewer instances than exist.
- [ ] Say what `edge_id_factory` is for and why queries never call it.
- [ ] Run an `Engine` offline with a `ViewMapperCache` and a stub client.

## Tooling

- [ ] Set up a project with uv, run ruff, mypy strict and pytest, and keep `.env` out of git.
- [ ] Run the `cdf` tests against a real project with `uv run --env-file .env pytest -m cdf`.

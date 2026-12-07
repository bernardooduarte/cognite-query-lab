# Study trail

The same query, three layers down. Each step builds on the previous one, and each page points to
the code and the tests that back what it says.

1. [The REST body](01-rest-query.md): what `POST /models/instances/query` takes and returns, its
   defaults, and the rules the validator checks.
2. [cognite-sdk](02-cognite-sdk.md): the classes that build the same body, what the SDK adds or
   changes on the wire, and how the response is loaded.
3. [industrial-model](03-industrial-model.md): the typed layer on top of the SDK, what it can
   express and what it decides for you.
4. [Checklist](04-checklist.md): what I should be able to do after the trail.

Every statement here comes from the Cognite documentation, the API reference, or the installed
source of `cognite-sdk` 8.27.0 and `industrial-model` 2.0.2. Where a source is silent, the page says
so instead of filling the gap.

A good way to follow the trail is to keep `POST /explain` open in Swagger UI
(`uv run uvicorn cognite_query_lab.api.app:app --reload`) and paste each example into it.

# Research source interface

Agent 3.0 exposes a provider-neutral source contract in
`youtube_agent.research`. A `ResearchProvider` returns normalised
`ResearchSource` records so later retrieval providers can be added without
coupling editorial or claim-review code to a specific search vendor.

## Current adapter

`OperatorSuppliedSourceProvider` is intentionally limited: it searches only
metadata records supplied by the caller. It does not make network requests,
open URLs, resolve DNS, download pages, or determine whether a claim is true.
Its results are discovery hints, not verified evidence.

Each record carries a stable source ID, HTTP(S) URL, title, optional publisher
and publication/access timestamps, optional SHA-256 content digest, and an
explicit provenance label. URLs with embedded credentials and non-HTTP schemes
are rejected. Timestamps must include timezone offsets.

## MCP access

The `search_operator_sources_local` MCP tool accepts a JSON array of operator-supplied source metadata and a text query. It returns matching metadata and explicitly reports that no network requests or truth assessment occurred. This is a convenience wrapper around the offline catalogue adapter, not automated web research.

## Future retrieval providers

A future network-backed provider must be added behind the same
`ResearchProvider.search` contract and must not be enabled until it has
explicit protections for SSRF, DNS rebinding, redirect revalidation, private
and link-local address blocking, scheme restrictions, response size and time
limits, and content-type validation. It must preserve source provenance and
content hashes. Provider results must never be treated as truth assessments;
claim evidence still requires explicit human review.

## Example

```python
from youtube_agent.research import (
    OperatorSuppliedSourceProvider,
    ResearchSource,
)

provider = OperatorSuppliedSourceProvider([
    ResearchSource(
        source_id="operator-note-1",
        url="https://example.org/report",
        title="Example report on river borders",
        publisher="Example Institute",
    )
])

matches = provider.search("river borders")
```

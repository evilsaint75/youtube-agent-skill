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

## Bounded HTTP retrieval

`SafeHttpSourceFetcher` is a separate library component for fetching a URL
already selected by an operator. It is not a search engine and does not
automatically discover URLs. It:

- permits only HTTP/HTTPS on standard ports, with no embedded credentials;
- resolves every hostname and rejects the whole DNS answer set if any address
  is not globally routable;
- pins the socket to a validated address and, for HTTPS, validates the TLS
  certificate against the original hostname;
- re-resolves and revalidates each redirect (maximum three by default);
- applies connection timeouts, a strict response byte cap, and accepts only
  UTF-8 HTML or plain text;
- extracts visible HTML text without loading scripts, styles, images or other
  external resources; and
- returns the original-byte SHA-256, retrieval timestamp and provenance.

No cookies, caller-supplied headers, proxy settings, or ambient credentials
are used. This is a bounded retrieval primitive, not source authentication,
quality scoring, claim verification, or a guarantee that arbitrary remote
servers are trustworthy. It is not yet exposed as an MCP tool and does not
write claim evidence automatically.

A production deployment should additionally run retrieval in a restricted
network sandbox and maintain security tests against platform-specific DNS,
proxy and TLS behaviour. Automated source discovery and quality scoring remain
future work. Claim evidence still requires explicit human review.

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

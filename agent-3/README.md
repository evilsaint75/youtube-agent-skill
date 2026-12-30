# YouTube Agent 3.0

An open-source, provider-neutral YouTube operations agent for individual creators, teams and agencies.

**Audience:** individual creators and professional teams.  
**Distribution:** open source, self-hostable, provider-neutral.  
**License:** MIT, subject to the repository's existing license and attribution obligations.  
**Operating cost policy:** $0 / £0 incremental spend. Paid services, subscriptions, credit purchases and paid fallbacks are disabled by policy.  
**Status:** substantial local-first production prototype; not yet production-ready. The local single-operator workflow is implemented, while public publishing, full non-production upload recovery validation and release assurance remain open.

## Zero-cost commitment

Agent 3.0 is designed to run using free/open-source software and hardware the operator already owns. Local Python, Ollama, Windows System.Speech or macOS Speech, eSpeak NG, FFmpeg and FFprobe are the preferred production path. A hosted provider may only be used when the exact feature is verified free, its free quota is available, and it cannot trigger a paid trial, subscription, upgrade or charge. Unknown pricing is treated as unavailable. Exhausted quotas stop the job; they never trigger paid fallback.

See [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md) for the binding project rules, [SECURITY_THREAT_MODEL.md](SECURITY_THREAT_MODEL.md) for the initial security baseline, [DATA_RETENTION_AND_DELETION.md](DATA_RETENTION_AND_DELETION.md) for operator retention and deletion guidance, and [DEPLOYMENT.md](DEPLOYMENT.md) for local setup and operations.

## Product principles

1. **Creator-owned:** channel data, credentials and decisions stay under the operator's control.
2. **Autonomous preparation:** drafts, analysis and planning can be automated; research discovery and factual verification still require operator-supplied sources and review.
3. **Gated execution:** public publishing requires a separate exact-scope approval and is not currently enabled.
4. **Zero-cost first:** local/open-source tools and verified free allowances only; no paid APIs, subscriptions, credits or automatic upgrades.
5. **Provider-neutral:** swap local LLM, voice, image and video providers without making any paid provider mandatory.
6. **Evidence-led:** source provenance and claim-level checks are part of the editorial workflow.
7. **Reliable:** persistent state, idempotency, retries, reconciliation and audit logs.
8. **Open distribution:** local/self-hosted operation remains a first-class deployment path.

## Current implementation status

| Capability | Status |
|---|---|
| Zero-cost project policy and paid-generation denial | Implemented |
| MCP server, local SQLite work items and optional PostgreSQL jobs backend | Implemented; PostgreSQL is not a distributed worker queue |
| Local Ollama script drafting | Implemented; local model required and no automatic model download |
| Offline narration | Implemented; Windows System.Speech, macOS Speech and eSpeak NG fallback |
| Faceless-video manifest validation and FFmpeg assembly | Implemented; local end-to-end MP4 smoke test passed on Windows |
| Script-to-scene planning and local visual generation | Implemented; ComfyUI adapter, bounded batch generation, technical image QA and provenance sidecars |
| Human visual and rights review | Implemented; local contact sheet and append-only per-asset ledger bound to asset hashes |
| Narration transcription, subtitles and approximate scene alignment | Implemented; local whisper.cpp, SRT sidecars/burn-in and proportional alignment (not forced alignment) |
| Audio/video technical QA | Implemented; stream/duration, black-frame/silence, clipping/loudness and subtitle timing checks; lexical narration-caption comparison is optional and not semantic verification |
| Designed thumbnail drafts | Implemented; local FFmpeg templates, title/kicker, local fonts and approximate text placement scoring; semantic object collision avoidance remains limited |
| Claim ledger | Implemented; candidate suggestions are incomplete, evidence is operator-supplied and assessments are human-recorded |
| Automated web research and independent claim truth verification | Not implemented |
| Google desktop OAuth and OS-vault credentials | Implemented; PKCE, state-validated loopback callback, verified Google identity and explicit channel selection |
| YouTube channel/video reads and Analytics | Implemented; read-only Data API and opt-in Analytics scope |
| Private/unlisted resumable upload | Implemented; separate upload scope, single-use exact-hash approval, authenticated transfer, OS-vault session recovery and reconciliation |
| Verified private-upload provenance | Implemented; append-only tenant/account/channel/video-bound record tied to the upload audit event; only verified private uploads with a trusted timestamp qualify; scheduling remains disabled |
| Live private upload smoke test | Passed once on an owner-controlled channel; the test video remains private pending operator cleanup |
| Full non-production upload failure/recovery validation | Outstanding; interruption, retry, ambiguous-result and duplicate-prevention scenarios still need live validation |
| Publishing transition safety primitives | Implemented: strict timestamp and status-body validation, complete resource fingerprints, exact-scope approval request/reservation, trusted upload-provenance scheduling gate, single-attempt injected-callback orchestration with mandatory read-back and ambiguity lockout, plus a separate force-SSL-gated fixed-origin status transport; none is connected to the OAuth grant flow or an MCP publishing tool, and no YouTube write is enabled |
| Public publishing and scheduling | Not implemented; a separate exact-scope approval design exists, but no public side-effect tool is enabled |
| Local worker execution, leases, retries and audit events | Implemented for a single host; not a distributed durable queue |
| Local worker session supervision | Implemented with Windows Task Scheduler and Linux systemd user-service installers; host operation remains operator-managed |
| Multi-user authentication and production tenant isolation | Not implemented; supported deployment boundary is local single-operator stdio, not shared hosted access |
| Stable production release | Not yet; full non-production validation and independent security/release assurance remain outstanding |

## Worker queue recovery

Inspect queued/running jobs and leases without mutating the database:

```bash
youtube-agent3 --db ./data/agent3.sqlite3 --json queue
```

Preview eligible orphaned jobs before recovery (the preview opens SQLite read-only and does not create or migrate lease tables):

```bash
youtube-agent3 --db ./data/agent3.sqlite3 --json --min-age-seconds 300 recover --dry-run
```

Apply the recovery explicitly by omitting `--dry-run`. Recovery only requeues old jobs marked running that have no lease record; jobs with active or expired lease records are left to normal worker lease handling. The age threshold reduces startup races but cannot prove an old handler has stopped, so review the preview and local worker state before applying it. Worker leases also use per-claim attempt counts to fence a stale process even if a restarted worker reuses the same configured worker ID.

## Local development

The MCP scaffold requires Python 3.11+.

Windows PowerShell:

```powershell
cd agent-3/mcp-server
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -q
python server.py
```

macOS/Linux:

```bash
cd agent-3/mcp-server
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
python server.py
```

The local production tools use Ollama for script drafting and verbatim factual-claim candidate suggestions, ComfyUI plus an already-installed, licence-tracked Stable Diffusion checkpoint for still-image generation, Windows System.Speech or macOS Speech for offline narration (with eSpeak NG fallback), whisper.cpp for transcription, and FFmpeg/FFprobe for assembly and technical QA. Ollama, ComfyUI and model files must already be installed; Agent 3.0 never downloads models automatically.

## Integration strategy

Adapters remain subject to the zero-cost policy:
- YouTube Data API v3 and YouTube Analytics API (OAuth 2.0), subject to free quota and platform terms.
- Operator-selected research sources and public datasets; automatic general web discovery is not implemented.
- Local LLM, image, voice and video generation tools.
- Local durable workflow engine, database and object storage where practical.
- Free notifications and approval interface options.

Credentials and OAuth client secrets must be supplied by each operator. Never commit credentials. No adapter may initiate a paid trial, purchase, upgrade or paid fallback.

## Contributing

See [ROADMAP.md](ROADMAP.md), [RESEARCH_NOTES.md](RESEARCH_NOTES.md), [DECISIONS.md](DECISIONS.md) and [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md). New external actions need tests, documented permissions, cost classification, quota handling, idempotency and failure handling.

## Disclaimer

Independent software, not affiliated with or endorsed by YouTube or Google. API access and capabilities depend on operator accounts and provider terms. Zero-cost operation does not guarantee that the operator's hardware, electricity or internet connection is free.

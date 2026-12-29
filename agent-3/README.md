# YouTube Agent 3.0

An open-source, provider-neutral YouTube operations agent for individual creators, teams and agencies.

**Audience:** both individual creators and professional teams.  
**Distribution:** open source, self-hostable, provider-neutral.  
**License:** MIT, subject to the repository's existing license and attribution obligations.  
**Operating cost policy:** $0 / £0 incremental spend. Paid services, subscriptions, credit purchases and paid fallbacks are disabled by policy.  
**Status:** local MCP foundation with a working free local AI production slice; not production-ready.

## Zero-cost commitment

Agent 3.0 is designed to run using free/open-source software and hardware the operator already owns. Local Python, Ollama, Windows System.Speech or macOS Speech, eSpeak NG, FFmpeg and FFprobe are the preferred production path. A hosted provider may only be used when the exact feature is verified free, its free quota is available, and it cannot trigger a paid trial, subscription, upgrade or charge. Unknown pricing is treated as unavailable. Exhausted quotas stop the job; they never trigger paid fallback.

See [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md) for the binding project rules, [SECURITY_THREAT_MODEL.md](SECURITY_THREAT_MODEL.md) for the initial security baseline, [DATA_RETENTION_AND_DELETION.md](DATA_RETENTION_AND_DELETION.md) for operator retention and deletion guidance, and [DEPLOYMENT.md](DEPLOYMENT.md) for local setup and operations.

## Product principles

1. **Creator-owned:** channel data, credentials and decisions stay under the operator's control.
2. **Autonomous preparation:** research, drafts, analysis and planning can be automated.
3. **Gated execution:** public publishing requires exact approval.
4. **Zero-cost first:** local/open-source tools and verified free allowances only; no paid APIs, subscriptions, credits or automatic upgrades.
5. **Provider-neutral:** swap research, LLM, voice, image, video and hosting providers without making any paid provider mandatory.
6. **Evidence-led:** source provenance and claim-level checks are part of the editorial workflow.
7. **Reliable:** persistent state, idempotency, retries, reconciliation and audit logs.
8. **Open distribution:** local/self-hosted operation remains a first-class deployment path.

## Current implementation status

| Capability | Status |
|---|---|
| Zero-cost project policy and paid-generation denial | Implemented |
| MCP server and local SQLite work items | Implemented (local scaffold) |
| Local Ollama script drafting | Implemented; Qwen 3.5 4B model detected and GPU inference smoke-tested on the Windows PC |
| Offline narration | Implemented; Windows System.Speech and macOS Speech verified locally |
| Faceless-video manifest validation and FFmpeg assembly | Implemented; end-to-end MP4 smoke test passed on Windows |
| Local AI provider status MCP tool | Implemented |
| Local claim candidate extraction and source-backed claim ledger | Implemented; candidates are unsaved/unverified, evidence can be checked against saved local snapshots, and review is human-recorded |
| Automated research, source retrieval and independent claim truth verification | Not implemented |
| Scene planning and local visual generation | Implemented; ComfyUI creates individual scene images locally; bounded sequential batch generation, technical image QA and local human-review contact sheets and a per-asset append-only visual/rights decision ledger are implemented |
| Local captions, approximate scene alignment and basic audiovisual QA | Implemented; human-led subjective visual review is recorded per asset; comprehensive audio QA and forced alignment remain future work |
| Google desktop OAuth, verified channel connection and OS-vault credentials | Implemented; PKCE, state-validated loopback callback, verified Google identity and explicit channel selection |
| YouTube channel/video reads and Analytics | Implemented; read-only Data API plus opt-in Analytics scope and bounded reports |
| Upload permission and private/unlisted resumable upload | Implemented; opt-in upload scope, single-use exact approval, bearer-authenticated status/chunk requests, immutable source snapshot, OS-vault session recovery and explicit stale-session cleanup; synthetic CI coverage and one live owner-visible private-upload smoke test have passed; full non-production failure/recovery validation remains |
| Private/unlisted upload MCP tool | Implemented; requires separate upload scope and interactive single-use exact-hash approval; refreshes bearer credentials for status/chunk requests, stores resumable session URLs in the OS vault, reconciles accepted byte ranges and supports explicit stale-session cleanup; no scheduling or public publishing |
| Authenticated multi-user approval | Not implemented; non-production end-to-end validation remains required |
| Durable production workers and approval UI | Not implemented |
| Local worker execution and outcome auditing | Implemented; each handled attempt appends a payload-free audit event with outcome, job kind, worker ID and safe error code; audit-write success is surfaced in the worker result |
| Local worker session supervision | Implemented; Windows Task Scheduler and Linux systemd user-service installers with restart backoff, limited user context and bounded Windows logs; host-level service operation remains operator-managed |
| Tenant scoping across local stores | Implemented in jobs, claims, experiments and audit/approval using the configured deployment tenant; claims, experiments and audit/approval remain SQLite-backed |
| Production multi-tenant security | Not implemented; tenant is static per-deployment configuration, not authenticated caller identity; shared multi-tenant serving and independent security review remain outstanding |

## Worker queue recovery

Inspect queued/running jobs and leases without mutating the database:

```bash
youtube-agent3 --db ./data/agent3.sqlite3 --json queue
```

Preview eligible orphaned jobs before recovery (the preview opens SQLite read-only and does not create or migrate lease tables):

```bash
youtube-agent3 --db ./data/agent3.sqlite3 --json --min-age-seconds 300 recover --dry-run
```

Apply the recovery explicitly by omitting `--dry-run`. Recovery only requeues old jobs marked running that have no lease record; jobs with active or expired lease records are left to normal worker lease handling. The age threshold reduces startup races but cannot prove an old handler has stopped, so review the preview and local worker state before applying recovery. Worker leases also use per-claim attempt counts to fence a stale process even if a restarted worker reuses the same configured worker ID.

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

The local production tools use Ollama for script drafting and verbatim factual-claim candidate suggestions, ComfyUI plus a locally installed Stable Diffusion 1.5 checkpoint for individual still-image generation, Windows System.Speech or macOS Speech for offline narration (with eSpeak NG fallback), and FFmpeg for MP4 assembly. Claim suggestions are not saved or verified; the SQLite claim ledger stores operator-supplied evidence and explicit editorial review records. Ollama and ComfyUI must be running locally, and their models must already be installed; Agent 3.0 never downloads models automatically.

## Integration strategy

Build adapters behind stable interfaces, subject to the zero-cost policy:
- YouTube Data API v3 and YouTube Analytics API (OAuth 2.0), subject to free quota and platform terms.
- Free research/search sources and public datasets.
- Local or genuinely free script, image, voice and video generation tools.
- Local durable workflow engine, database and object storage where practical.
- Free notifications and approval interface options.

Credentials and OAuth client secrets must be supplied by each operator. Never commit credentials. No adapter may initiate a paid trial, purchase, upgrade or paid fallback.

## Contributing

See [ROADMAP.md](ROADMAP.md), [RESEARCH_NOTES.md](RESEARCH_NOTES.md), [DECISIONS.md](DECISIONS.md) and [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md). New external actions need tests, documented permissions, cost classification, quota handling, idempotency and failure handling.

## Disclaimer

Independent software, not affiliated with or endorsed by YouTube or Google. API access and capabilities depend on operator accounts and provider terms. Zero-cost operation does not guarantee that the operator's hardware, electricity or internet connection is free.

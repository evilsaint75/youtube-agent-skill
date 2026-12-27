# YouTube Agent 3.0

An open-source, provider-neutral YouTube operations agent for individual creators, teams and agencies.

**Audience:** both individual creators and professional teams.  
**Distribution:** open source, self-hostable, provider-neutral.  
**License:** MIT, subject to the repository's existing license and attribution obligations.  
**Operating cost policy:** $0 / £0 incremental spend. Paid services, subscriptions, credit purchases and paid fallbacks are disabled by policy.  
**Status:** architecture plus an executable local MCP foundation; not production-ready.

## Zero-cost commitment

Agent 3.0 is designed to run using free/open-source software and hardware the operator already owns. Local Python, FFmpeg and FFprobe are the preferred production path. A hosted provider may only be used when the exact feature is verified free, its free quota is available, and it cannot trigger a paid trial, subscription, upgrade or charge. Unknown pricing is treated as unavailable. Exhausted quotas stop the job; they never trigger paid fallback.

See [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md) for the binding project rules.

## Product principles

1. **Creator-owned:** channel data, credentials and decisions stay under the operator's control.
2. **Autonomous preparation:** research, drafts, analysis and planning can be automated.
3. **Gated execution:** public publishing requires exact approval.
4. **Zero-cost first:** local/open-source tools and verified free allowances only; no paid APIs, subscriptions, credits or automatic upgrades.
5. **Provider-neutral:** swap research, LLM, voice, image, video and hosting providers without making any paid provider mandatory.
6. **Evidence-led:** source provenance and claim-level checks are part of the editorial workflow.
7. **Reliable:** persistent state, idempotency, retries, reconciliation and audit logs.
8. **Open distribution:** local/self-hosted operation remains a first-class deployment path.

## Capability map

1. **Research intelligence** — niche discovery, competitor monitoring, topic and outlier analysis, source collection.
2. **Editorial strategy** — audience definition, idea scoring, series planning and content calendars.
3. **Production orchestration** — research briefs, scripts, fact checks, narration, visual plans, thumbnails and edits.
4. **Publishing operations** — metadata, upload preparation, scheduling and publishing through authorised YouTube APIs.
5. **Growth analytics** — impressions, click-through rate, retention, watch time, subscribers and experiment tracking.
6. **Autonomy supervisor** — task planning, budgets, approvals, retries, audit logs and human escalation.

## Repository layout

- `ARCHITECTURE.md` — system boundaries and component design.
- `AGENT_SPEC.md` — behaviour, planning loop and permissions.
- `AUTONOMY_POLICY.md` — approval matrix and safety rules.
- `ZERO_COST_POLICY.md` — mandatory zero-cost operating and provider admission rules.
- `RESEARCH_NOTES.md` — GitHub engineering research and adopted patterns.
- `DECISIONS.md` — architecture decision records.
- `ROADMAP.md` — staged implementation plan.
- `VIDEO_PRODUCTION.md` — faceless video workflow, manifest and current rendering boundary.
- `mcp-server/` — Python MCP server, local job store, policy module, video assembly and tests.

The existing Claude skills in `skills/yt-*` remain intact. Agent 3.0 is an additive architecture.

## Current implementation status

| Capability | Status |
|---|---|
| Architecture, agent spec and autonomy policy | Drafted |
| Zero-cost project policy | Added |
| MCP server with status and work-item tools | Implemented (local scaffold) |
| SQLite job persistence and idempotency | Implemented (local only) |
| Guarded job transitions and policy classification | Implemented; tests added |
| Paid generation denied by policy | Implemented; tests added |
| Free-quota generation requires verified allowance | Implemented; tests added |
| GitHub Actions CI workflow | Added; hosted result not yet verified |
| Research provider adapters | Not implemented |
| YouTube OAuth / Data API | Not implemented |
| YouTube Analytics adapter | Not implemented |
| Faceless-video manifest validation and local FFmpeg assembly | Implemented (operator-supplied stills/audio) |
| AI media generation and text-to-speech | Not implemented |
| Production approval UI, durable scheduler and workers | Not implemented |
| PostgreSQL, migrations and multi-tenant security | Not implemented |
| End-to-end tests | Not implemented |

## Local development

The MCP scaffold requires Python 3.11+.

```bash
cd agent-3/mcp-server
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
python server.py
```

The server persists work items locally and can assemble local MP4s from operator-supplied assets using FFmpeg. It does not generate media or connect to YouTube.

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

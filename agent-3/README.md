# YouTube Agent 3.0

An open-source, provider-neutral YouTube operations agent for individual creators, teams and agencies.

**Audience:** both individual creators and professional teams.  
**Distribution:** open source, self-hostable, provider-neutral.  
**License:** MIT, subject to the repository's existing license and attribution obligations.  
**Status:** architecture plus an executable local MCP foundation; not production-ready.

## Product principles

1. **Creator-owned:** channel data, credentials and decisions stay under the operator's control.
2. **Autonomous preparation:** research, drafts, analysis and planning can be automated.
3. **Gated execution:** public publishing and paid actions require exact permissions and approval.
4. **Provider-neutral:** swap research, LLM, voice, image, video and hosting providers.
5. **Evidence-led:** source provenance and claim-level checks are part of the editorial workflow.
6. **Reliable:** persistent state, idempotency, retries, reconciliation and audit logs.
7. **Open distribution:** local/self-hosted operation remains a first-class deployment path.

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
| Research notes and architecture decisions | Added |
| MCP server with status and work-item tools | Implemented (local scaffold) |
| SQLite job persistence and idempotency | Implemented (local only) |
| Guarded job transitions and policy classification | Implemented and unit-tested |
| GitHub Actions CI workflow | Added; first hosted run not yet verified |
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

Build adapters behind stable interfaces:
- YouTube Data API v3 and YouTube Analytics API (OAuth 2.0).
- Research/search providers.
- Script, image, voice and video generation providers.
- Durable workflow engine, database and object storage.
- Notifications and approval interface.

Credentials and OAuth client secrets must be supplied by each operator. Never commit credentials.

## Contributing

See [ROADMAP.md](ROADMAP.md), [RESEARCH_NOTES.md](RESEARCH_NOTES.md) and [DECISIONS.md](DECISIONS.md). New external actions need tests, documented permissions, cost behaviour, idempotency and failure handling.

## Disclaimer

Independent software, not affiliated with or endorsed by YouTube or Google. API access and capabilities depend on operator accounts and provider terms.

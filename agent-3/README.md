# YouTube Agent 3.0

An open-source, human-supervised operating system for planning, researching, producing, publishing and improving YouTube channels.

**Audience:** personal use first, then the wider creator community.  
**License:** MIT (the repository's existing license).  
**Status:** architecture and scaffold — integrations and unattended execution are not yet implemented.

## What 3.0 is

YouTube Agent 3.0 is a modular agent that coordinates specialist capabilities through explicit tool adapters. It is designed to work with multiple channels and production providers rather than being tied to one vendor.

### Core modules

1. **Research intelligence** — niche discovery, competitor monitoring, topic and outlier analysis, source collection.
2. **Editorial strategy** — audience definition, idea scoring, series planning and content calendars.
3. **Production orchestration** — research briefs, scripts, fact checks, narration, visual plans, thumbnails and edits.
4. **Publishing operations** — metadata, upload preparation, scheduling and publishing through authorised YouTube APIs.
5. **Growth analytics** — impressions, click-through rate, retention, watch time, subscribers and experiment tracking.
6. **Autonomy supervisor** — task planning, budgets, approvals, retries, audit logs and human escalation.

## Safety model

- Routine research, drafting, analysis and planning can run automatically.
- Spending money, enabling paid services, granting account access and public publishing require explicit user-granted permissions and configurable approval gates.
- Destructive actions, account security changes and channel deletion always require human approval.
- Never fabricate sources, analytics, quotations, dates or production status.
- Keep secrets in a secret manager or environment variables; never commit credentials.
- Every external action must be logged with its inputs, result and actor.
- Respect YouTube policies, copyright, privacy, disclosure and applicable law.

## Repository layout

- `ARCHITECTURE.md` — system boundaries and component design.
- `AGENT_SPEC.md` — behaviour, planning loop and permissions.
- `AUTONOMY_POLICY.md` — approval matrix and safety rules.
- `ROADMAP.md` — staged implementation plan.
- `mcp-server/` — initial MCP server scaffold.

The existing Claude skills in `skills/yt-*` remain intact. Agent 3.0 is an additive, provider-neutral architecture; it does not replace or silently change those skills.

## Current implementation status

| Capability | Status |
|---|---|
| Architecture and agent specification | Drafted |
| MCP server scaffold | Initial skeleton |
| Research provider adapters | Not implemented |
| YouTube OAuth / Data API | Not implemented |
| YouTube Analytics adapter | Not implemented |
| Video production adapters | Not implemented |
| Persistent job queue and scheduler | Not implemented |
| Approval UI and audit store | Not implemented |
| End-to-end tests | Not implemented |

## Local development

The MCP scaffold requires Python 3.11+.

```bash
cd agent-3/mcp-server
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\\Scripts\\Activate.ps1
pip install -e .
python server.py
```

This first scaffold only exposes an informational capability tool. It does not connect to YouTube, upload videos, schedule jobs, spend money or perform external actions.

## Integration strategy

Implement providers behind small interfaces, then register them as MCP tools. Initial targets:

- YouTube Data API v3 and YouTube Analytics API (OAuth 2.0).
- Research/search providers.
- Script, image, voice and video generation providers.
- Durable storage and job queue.
- Notifications and approval interface.

Provider credentials and OAuth client secrets must be supplied by each operator. No shared credentials are included.

## Contributing

See [ROADMAP.md](ROADMAP.md) and open an issue before adding a provider or autonomous action. All new actions need tests, documented permissions, cost behaviour and failure handling.

## Disclaimer

This is independent open-source software and is not affiliated with or endorsed by YouTube or Google. Integration availability and API permissions depend on the operator's accounts and provider terms.

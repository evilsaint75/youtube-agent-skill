# Agent 3.0 — Engineering research notes

Research date: 2026-12-27

This is a curated design review, not a claim that every referenced repository is production-ready. Re-check upstream documentation and API behaviour before implementing integrations.

## Patterns adopted

### 1. Durable execution instead of a fragile agent loop
Long-running production tasks should survive process restarts, rate limits and human approval pauses. The Temporal community's [durable MCP gateway](https://github.com/temporal-community/temporal-ai-mcp-gateway) demonstrates keeping multi-step tool execution in durable workflows and moving retries/backoff into the runtime. Its README also warns that retryable writes need idempotency because an activity can be replayed.

**Agent 3 decision:** introduce durable job/workflow execution in Phase 1/2; keep the current SQLite store explicitly local-only. For production, evaluate Temporal or an equivalent durable workflow engine rather than implementing custom retry loops.

### 2. Keep the agent simple; make workflows explicit
[Lastmile AI's mcp-agent](https://github.com/lastmile-ai/mcp-agent) demonstrates composable orchestration patterns, MCP tool lifecycle management and optional Temporal durability. The design lesson is to use one orchestrator with bounded specialist roles and deterministic workflows, not a swarm of agents for every task.

**Agent 3 decision:** one supervisor coordinates specialist services. Add a specialist agent only when it provides a clear context, permission or quality boundary.

### 3. MCP is an interface, not the whole application architecture
The [Temporal AI agent](https://github.com/temporal-community/temporal-ai-agent) demonstrates multi-turn agent goals, native and MCP tools, approval pauses and durable workflows.

**Agent 3 decision:** keep domain logic in normal Python modules and expose narrow task-level MCP tools. Do not put business rules exclusively inside MCP tool handlers.

### 4. Separate reads, drafts and public writes
AWS Prescriptive Guidance recommends designing tools around user workflows, keeping tool schemas understandable, and separating read from write operations. The GitHub secure MCP server guidance stresses least-privilege secrets, short-lived credentials, structured audit logs, correlation IDs and monitoring.

**Agent 3 decision:** read-only and draft tools are distinct from upload/publish tools. Public actions require exact, scoped approval. Credentials are never stored in Git.

### 5. Test the safety boundaries
The durable gateway example explicitly cautions that a retried write may run more than once unless the downstream action is idempotent. This is particularly important for upload, scheduling, paid media generation and comment posting.

**Agent 3 decision:** add idempotency keys, guarded job-state transitions and fail-closed policy tests before implementing any write-capable YouTube integration.

## Primary repositories reviewed

- [temporal-community/temporal-ai-mcp-gateway](https://github.com/temporal-community/temporal-ai-mcp-gateway) — durable MCP workflows, retry boundaries and idempotency caveats.
- [temporal-community/temporal-ai-agent](https://github.com/temporal-community/temporal-ai-agent) — workflow-based agent goals, approvals, state and tests.
- [lastmile-ai/mcp-agent](https://github.com/lastmile-ai/mcp-agent) — composable MCP orchestration and Temporal integration.
- [AWS MCP Prescriptive Guidance](https://docs.aws.amazon.com/prescriptive-guidance/latest/mcp-strategies/) — tool design, read/write separation and MCP integration boundaries.
- [GitHub Blog: secure and scalable remote MCP servers](https://github.blog/ai-and-ml/generative-ai/how-to-build-secure-and-scalable-remote-mcp-servers/) — secrets, least privilege, observability and operational security.

## YouTube-specific integration checklist

Before connecting a real channel, validate current Google/YouTube documentation for:
- OAuth consent, least-privilege scopes, token refresh and revocation;
- upload quotas, resumable upload, retry/reconciliation and processing state;
- privacy status defaults and explicit publication;
- Analytics API reporting dimensions, metrics and data latency;
- copyright checks, synthetic-media disclosures and YouTube policy obligations.

Do not use community code as authority for current API quotas or policy. Official Google documentation must be the source of truth for implementation.

## Deliberate non-decisions

- No commitment to a specific agent framework until a vertical slice is benchmarked.
- No public auto-publishing by default.
- No automatic paid generation without a hard budget and approval record.
- No use of a complex multi-agent framework before a single-agent workflow demonstrates a need.

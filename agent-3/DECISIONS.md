# Architecture decision records

## ADR-001 — One supervisor, bounded specialist services

**Status:** Accepted

Use one orchestrator with specialist modules for research, editorial, production, publishing and analytics. Avoid a large autonomous swarm by default. This reduces coordination cost, latency and ambiguous ownership while preserving the ability to split a specialist into an independent agent later.

## ADR-002 — Durable workflow engine for long-running work

**Status:** Accepted in principle; implementation pending

A long documentary workflow can pause for approvals, provider jobs, rendering and YouTube processing. The production runtime must persist state and resume after restarts. Evaluate Temporal first, alongside simpler alternatives, using a working end-to-end vertical slice.

## ADR-003 — Domain logic outside MCP handlers

**Status:** Accepted

MCP exposes typed workflow-level capabilities. Core rules, state transitions, provider contracts and policy checks live in reusable Python modules. This avoids coupling the application to a single agent client or protocol.

## ADR-004 — Fail-closed publication and spend policy

**Status:** Accepted

Public actions require exact approval. Metered generation requires an explicit budget and approval. Unknown and sensitive actions are denied. This policy is tested before provider integrations are added.

## ADR-005 — SQLite for local development, PostgreSQL for production

**Status:** Accepted

The initial SQLite repository is for local development and tests. A multi-user hosted service requires PostgreSQL, migrations, tenant isolation, encryption and a durable worker queue. SQLite must not be represented as production-scale storage.

## ADR-006 — Open-source distribution with multi-audience product design

**Status:** Accepted

The project is public and intended for individual creators as well as teams/agencies. Core workflows remain provider-neutral and self-hostable. Optional hosted services may be added later, but must not be required for local use.

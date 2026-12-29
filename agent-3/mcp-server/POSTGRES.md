# PostgreSQL Job Store (Experimental)

This is an optional repository implementation and schema baseline. SQLite
continues to be the default; PostgreSQL is opt-in through
`YOUTUBE_AGENT_JOB_STORE=postgres`.

## Install and configure

From `agent-3/mcp-server`:

```bash
pip install -e ".[postgres,dev]"
YOUTUBE_AGENT_JOB_STORE=postgres
YOUTUBE_AGENT_DATABASE_URL=postgresql://agent_app:...@db-host/agent
```

Treat the connection URI as a secret. Do not commit it or print it in diagnostics.
Provision the database and apply `migrations/0001_jobs.sql` with a dedicated
migration role before starting the application. The runtime role should not
have DDL privileges.

## Tenant row-level security

The migration enables and forces PostgreSQL row-level security on `jobs`.
The policy compares each row's `tenant_id` with the transaction-local setting
`youtube_agent.tenant_id`. Every repository operation sets that value using
PostgreSQL `set_config(..., true)`; transaction end clears it. Missing tenant
context therefore returns no rows and rejects writes. The runtime DB role must
not be a superuser and must not have `BYPASSRLS`.

The repository's `tenant_id` argument is still caller-provided. RLS prevents
accidental cross-tenant access when the scope is set correctly, but it does not
authenticate the caller: anyone who can choose an arbitrary tenant ID can set
that same scope. The MCP server currently uses the default tenant for its job
operations. Do not expose this as a multi-tenant service until a trusted
authenticated principal is propagated to every tenant-scoped operation.

## Validation

The ordinary CI suite validates the migration policy and repository wiring.
Live database isolation tests require a disposable PostgreSQL database and
`YOUTUBE_AGENT_TEST_DATABASE_URL`; run them only against a test database:

```bash
YOUTUBE_AGENT_TEST_DATABASE_URL=postgresql://... pytest -q tests/test_postgres_integration.py
```

This remains an experimental job repository, not a distributed queue. Tenant
provisioning, pooling, migration version tracking, backup/restore, monitoring,
load testing and independent security review remain outstanding.

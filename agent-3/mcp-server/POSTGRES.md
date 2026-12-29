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
YOUTUBE_AGENT_TENANT_ID=default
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

The MCP server now takes its job tenant from the static deployment setting `YOUTUBE_AGENT_TENANT_ID` (default `default`) and passes it to create, read and transition operations. This setting is not a per-request identity and must not be exposed as a client-controlled tool argument. It supports one configured tenant per server deployment only. The repository's `tenant_id` argument is still caller-provided to direct repository consumers. RLS prevents
accidental cross-tenant access when the scope is set correctly, but it does not
authenticate the caller: anyone who can choose an arbitrary tenant ID can set
that same scope. The MCP server uses the configured tenant for its job operations (the
`default` tenant unless `YOUTUBE_AGENT_TENANT_ID` is set). Do not expose this as a multi-tenant service until a trusted
authenticated principal is propagated to every tenant-scoped operation.

## Scope limitation: jobs only

The tenant column and RLS policy in this experimental backend apply only to
the `jobs` table. Selecting PostgreSQL for job persistence does not migrate
the other SQLite-backed stores. The claim ledger (`claims.py`), experiment
registry (`experiments.py`) and audit/approval store (`audit.py`) now also
persist and require a tenant scope, but remain SQLite-backed. Existing records
are assigned to the legacy `default` tenant during initialization. Claim and
source tables created before tenant scoping retain their original
channel/idempotency-key and channel/URL uniqueness constraints; these can
restrict otherwise independent writes from different tenants until a table
rebuild migration is applied.

The MCP process supplies the static deployment setting
`YOUTUBE_AGENT_TENANT_ID` to these stores. This prevents accidental
cross-tenant reads and approval use when all operations go through this
single-tenant process, but it is not an authenticated principal and is not a
trusted multi-tenant boundary. The stores remain local SQLite even when the
job backend is PostgreSQL. Do not describe this configuration as a
production multi-tenant service. Before shared multi-tenant use, propagate
tenant identity from a trusted authentication boundary through every tool
and repository API, complete the claim/source uniqueness migration, and
test cross-tenant reads, writes, approval decisions and audit visibility.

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

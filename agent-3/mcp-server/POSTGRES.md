# PostgreSQL Job Store (Experimental)

This is an optional repository implementation and schema baseline. The MCP server
continues to use SQLite by default; this change does not silently switch existing
installations to PostgreSQL.

## Install

From `agent-3/mcp-server`:

```bash
pip install -e ".[postgres,dev]"
```

Set `YOUTUBE_AGENT_DATABASE_URL` to a PostgreSQL connection URI in the process
environment. Treat it as a secret; do not commit it or print it in diagnostics.

## Apply the schema

Create the database and a dedicated migration role using your organisation's
PostgreSQL administration process. Apply
`migrations/0001_jobs.sql` using a role permitted to create tables and indexes.
The application role should receive only the minimum required privileges on the
jobs table. Do not run the migration with a public or shared superuser account.

The migration establishes a tenant-qualified unique key and a tenant/status index.
The optional `PostgresJobStore` exposes the same create, lookup and guarded
transition operations as the local SQLite store.

## Current limitations

- The MCP server does not yet select this repository from configuration; its
  existing SQLite wiring remains the default.
- Tenant IDs are repository arguments, not authenticated identity. A caller that
  can choose an arbitrary tenant ID can impersonate another tenant. Production
  integration must derive tenant identity from a trusted authenticated principal.
- PostgreSQL row-level security, tenant provisioning, connection pooling, migration
  version tracking, backup/restore, operational monitoring and concurrency/load
  validation are not included.
- This is not a distributed queue or worker scheduler.

Do not use this experimental backend for production or claim production tenant
isolation until trusted identity propagation, database permissions/RLS and
end-to-end multi-tenant tests are implemented and independently reviewed.


## Select PostgreSQL at runtime

The MCP server now supports an explicit backend setting. SQLite remains the
 default and is selected when `YOUTUBE_AGENT_JOB_STORE` is unset:

```bash
YOUTUBE_AGENT_JOB_STORE=postgres
YOUTUBE_AGENT_DATABASE_URL=postgresql://agent_app:...@db-host/agent
```

Install the optional driver with `pip install -e ".[postgres]"`. Provision the
database and apply the SQL migration separately before starting the server.
The server deliberately does not run schema migrations at startup, because its
runtime database role should not need DDL privileges.

Set `YOUTUBE_AGENT_JOB_STORE=sqlite` to explicitly retain the local backend.
Unknown backend names fail startup rather than silently falling back.

This wiring does not establish authenticated tenant identity: current MCP job
operations use the repository's default tenant unless a trusted caller path is
implemented. Do not expose this mode as a multi-tenant service or treat it as
production-ready. The PostgreSQL backend is opt-in and requires operational
hardening, live integration tests, RLS and independent security review.

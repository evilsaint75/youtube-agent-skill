-- PostgreSQL baseline schema for tenant-scoped jobs.
-- Apply with a dedicated migration role before granting the app role access.
CREATE TABLE IF NOT EXISTS jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN
        ('blocked', 'queued', 'running', 'succeeded', 'failed', 'cancelled')),
    idempotency_key TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    error TEXT,
    CONSTRAINT uq_jobs_tenant_channel_idempotency
        UNIQUE (tenant_id, channel_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_jobs_tenant_status_created
    ON jobs (tenant_id, status, created_at);

-- Fail closed when the application has not established a transaction-local
-- tenant. FORCE also subjects the table owner to the policy (superusers and
-- roles with BYPASSRLS must never be used by the runtime application).
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS jobs_tenant_isolation ON jobs;
CREATE POLICY jobs_tenant_isolation ON jobs
    USING (tenant_id = current_setting('youtube_agent.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('youtube_agent.tenant_id', true));

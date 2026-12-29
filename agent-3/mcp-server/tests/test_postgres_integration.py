"""Opt-in integration tests against a disposable PostgreSQL database."""
import os
from uuid import uuid4

import pytest

from youtube_agent.domain import JobStatus
from youtube_agent.postgres_store import PostgresJobStore

DATABASE_URL = os.environ.get("YOUTUBE_AGENT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL, reason="set YOUTUBE_AGENT_TEST_DATABASE_URL for live PostgreSQL tests"
)


@pytest.fixture
def store():
    repository = PostgresJobStore(DATABASE_URL)
    repository.initialise()
    return repository


def test_rls_isolates_reads_and_transitions_between_tenants(store):
    tenant_a, tenant_b = f"test-{uuid4()}", f"test-{uuid4()}"
    job = store.create_job(
        tenant_id=tenant_a,
        channel_id="channel",
        kind="integration-test",
        payload={"test": True},
        idempotency_key=str(uuid4()),
    )

    assert store.get_job(job.id, tenant_id=tenant_a) == job
    assert store.get_job(job.id, tenant_id=tenant_b) is None
    with pytest.raises(KeyError):
        store.transition(job.id, JobStatus.RUNNING, tenant_id=tenant_b)

    changed = store.transition(job.id, JobStatus.RUNNING, tenant_id=tenant_a)
    assert changed.status is JobStatus.RUNNING
    assert store.get_job(job.id, tenant_id=tenant_b) is None


def test_rls_rejects_blank_tenant_before_database_access(store):
    with pytest.raises(ValueError, match="tenant_id"):
        store.get_job(str(uuid4()), tenant_id=" ")

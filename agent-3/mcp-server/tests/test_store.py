import pytest

from youtube_agent.domain import JobStatus
from youtube_agent.store import JobConflictError, JobStore


def test_create_job_is_idempotent(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    first = store.create_job(
        channel_id="channel-a", kind="research", payload={"topic": "lost cities"},
        idempotency_key="research-001",
    )
    second = store.create_job(
        channel_id="channel-a", kind="research", payload={"topic": "different payload"},
        idempotency_key="research-001",
    )
    assert first.id == second.id
    assert second.payload == {"topic": "lost cities"}


def test_jobs_have_guarded_transitions(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job(
        channel_id="channel-a", kind="draft", payload={},
        idempotency_key="draft-001",
    )
    assert store.transition(job.id, JobStatus.RUNNING).status == JobStatus.RUNNING
    assert store.transition(job.id, JobStatus.SUCCEEDED).status == JobStatus.SUCCEEDED
    with pytest.raises(JobConflictError):
        store.transition(job.id, JobStatus.RUNNING)


def test_blocked_job_requires_release_before_queue(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job(
        channel_id="channel-a", kind="publish", payload={},
        idempotency_key="publish-001", blocked=True,
    )
    assert job.status == JobStatus.BLOCKED
    assert store.transition(job.id, JobStatus.QUEUED).status == JobStatus.QUEUED

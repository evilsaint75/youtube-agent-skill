import pytest
from youtube_agent.store import JobConflictError, JobStore
from youtube_agent.worker import WorkerLeaseStore

def test_worker_claim_heartbeat_and_finish(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    jobs = JobStore(db)
    job = jobs.create_job(channel_id="c1", kind="draft", payload={}, idempotency_key="a")
    workers = WorkerLeaseStore(db)
    claimed = workers.claim_next("worker-a", now="2026-01-01T00:00:00+00:00")
    assert claimed.id == job.id
    assert workers.heartbeat(job.id, "worker-a", now="2026-01-01T00:00:10+00:00")
    assert not workers.heartbeat(job.id, "worker-b", now="2026-01-01T00:00:10+00:00")
    assert workers.finish(job.id, "worker-a", succeeded=True, now="2026-01-01T00:00:20+00:00").status.value == "succeeded"

def test_expired_lease_is_reclaimed_and_old_worker_rejected(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, idempotency_key="a")
    workers = WorkerLeaseStore(db)
    job = workers.claim_next("worker-a", lease_seconds=5, now="2026-01-01T00:00:00+00:00")
    reclaimed = workers.claim_next("worker-b", now="2026-01-01T00:00:06+00:00")
    assert reclaimed.id == job.id
    with pytest.raises(JobConflictError):
        workers.finish(job.id, "worker-a", succeeded=True, now="2026-01-01T00:00:07+00:00")

def test_retry_limit_marks_job_failed(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, idempotency_key="a")
    workers = WorkerLeaseStore(db)
    job = workers.claim_next("worker-a", max_attempts=1, now="2026-01-01T00:00:00+00:00")
    result = workers.finish(job.id, "worker-a", succeeded=False, error_code="render_error", max_attempts=1, now="2026-01-01T00:00:01+00:00")
    assert result.status.value == "failed"

def test_retry_backoff_delays_next_claim(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, idempotency_key="a")
    workers = WorkerLeaseStore(db)
    job = workers.claim_next("worker-a", now="2026-01-01T00:00:00+00:00")
    workers.finish(job.id, "worker-a", succeeded=False, retry_delay_seconds=30, now="2026-01-01T00:00:01+00:00")
    assert workers.claim_next("worker-b", now="2026-01-01T00:00:10+00:00") is None
    assert workers.claim_next("worker-b", now="2026-01-01T00:00:32+00:00") is not None

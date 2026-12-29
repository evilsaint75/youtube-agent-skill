from datetime import datetime, timedelta

import pytest

from youtube_agent.store import JobConflictError, JobStore
from youtube_agent.worker import WorkerLeaseStore


def test_worker_claim_heartbeat_and_finish(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    jobs = JobStore(db)
    job = jobs.create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    start = job.created_at
    claimed = workers.claim_next("worker-a", now=start)
    assert claimed.id == job.id
    assert workers.heartbeat(job.id, "worker-a", now=(datetime.fromisoformat(start) + timedelta(seconds=10)).isoformat())
    assert not workers.heartbeat(job.id, "worker-b", now="2026-01-01T00:00:10+00:00")
    assert workers.finish(job.id, "worker-a", succeeded=True, now=(datetime.fromisoformat(start) + timedelta(seconds=20)).isoformat()).status.value == "succeeded"

def test_expired_lease_is_reclaimed_and_old_worker_rejected(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    created = JobStore(db).get_job(__import__("sqlite3").connect(db).execute("SELECT id FROM jobs").fetchone()[0], tenant_id="default")
    start = created.created_at
    job = workers.claim_next("worker-a", lease_seconds=5, now=start)
    after = (datetime.fromisoformat(start) + timedelta(seconds=6)).isoformat()
    reclaimed = workers.claim_next("worker-b", now=after)
    assert reclaimed.id == job.id
    with pytest.raises(JobConflictError):
        workers.finish(job.id, "worker-a", succeeded=True, now=(datetime.fromisoformat(start) + timedelta(seconds=7)).isoformat())

def test_retry_limit_marks_job_failed(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    created = JobStore(db).get_job(__import__("sqlite3").connect(db).execute("SELECT id FROM jobs").fetchone()[0], tenant_id="default")
    start = created.created_at
    job = workers.claim_next("worker-a", max_attempts=1, now=start)
    result = workers.finish(job.id, "worker-a", succeeded=False, error_code="render_error", max_attempts=1, now=(datetime.fromisoformat(start) + timedelta(seconds=1)).isoformat())
    assert result.status.value == "failed"

def test_retry_backoff_delays_next_claim(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    created = JobStore(db).get_job(__import__("sqlite3").connect(db).execute("SELECT id FROM jobs").fetchone()[0], tenant_id="default")
    start = created.created_at
    job = workers.claim_next("worker-a", now=start)
    workers.finish(job.id, "worker-a", succeeded=False, retry_delay_seconds=30, now=(datetime.fromisoformat(start) + timedelta(seconds=1)).isoformat())
    assert workers.claim_next("worker-b", now=(datetime.fromisoformat(start) + timedelta(seconds=10)).isoformat()) is None
    assert workers.claim_next("worker-b", now=(datetime.fromisoformat(start) + timedelta(seconds=32)).isoformat()) is not None


def test_end_to_end_job_retry_and_completion_lifecycle(tmp_path):
    """Exercise persisted job creation through retry and successful completion."""
    db = tmp_path / "jobs.sqlite3"
    jobs = JobStore(db)
    workers = WorkerLeaseStore(db)

    job = jobs.create_job(
        channel_id="channel-e2e",
        kind="draft",
        payload={"topic": "sample workflow"},
        tenant_id="default",
        idempotency_key="e2e-draft-001",
    )
    duplicate = jobs.create_job(
        channel_id="channel-e2e",
        kind="draft",
        payload={"topic": "ignored duplicate payload"},
        tenant_id="default",
        idempotency_key="e2e-draft-001",
    )
    assert duplicate.id == job.id

    start = datetime.fromisoformat(job.created_at)
    first_claim = workers.claim_next("worker-first", now=job.created_at)
    assert first_claim is not None and first_claim.id == job.id

    failed = workers.finish(
        job.id,
        "worker-first",
        succeeded=False,
        error_code="temporary_provider_error",
        retry_delay_seconds=5,
        now=(start + timedelta(seconds=1)).isoformat(),
    )
    assert failed.status.value == "queued"
    assert failed.error == "temporary_provider_error"
    assert workers.claim_next(
        "worker-second", now=(start + timedelta(seconds=5)).isoformat()
    ) is None

    retry_claim = workers.claim_next(
        "worker-second", now=(start + timedelta(seconds=7)).isoformat()
    )
    assert retry_claim is not None and retry_claim.id == job.id
    completed = workers.finish(
        job.id,
        "worker-second",
        succeeded=True,
        now=(start + timedelta(seconds=8)).isoformat(),
    )

    persisted = JobStore(db).get_job(job.id, tenant_id="default")
    assert completed.status.value == "succeeded"
    assert persisted.status.value == "succeeded"
    assert persisted.error is None

@pytest.mark.parametrize("kwargs", [
    {"lease_seconds": 0},
    {"lease_seconds": -1},
    {"max_attempts": 0},
    {"max_attempts": -1},
    {"worker_id": "   "},
])
def test_claim_next_rejects_invalid_worker_lease_parameters(tmp_path, kwargs):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    options = {"worker_id": "worker-a", "lease_seconds": 60, "max_attempts": 3}
    options.update(kwargs)
    with pytest.raises(ValueError):
        workers.claim_next(**options)


@pytest.mark.parametrize("kwargs", [
    {"lease_seconds": 0},
    {"lease_seconds": -5},
])
def test_heartbeat_rejects_non_positive_lease_duration(tmp_path, kwargs):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", now=job.created_at)
    with pytest.raises(ValueError, match="lease_seconds"):
        workers.heartbeat(job.id, "worker-a", **kwargs)


@pytest.mark.parametrize("kwargs", [
    {"max_attempts": 0},
    {"max_attempts": -1},
    {"retry_delay_seconds": -1},
    {"retry_delay_seconds": -100},
])
def test_finish_rejects_invalid_retry_policy(tmp_path, kwargs):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="a")
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", now=job.created_at)
    options = {"succeeded": False, "max_attempts": 3, "retry_delay_seconds": 0}
    options.update(kwargs)
    with pytest.raises(ValueError):
        workers.finish(job.id, "worker-a", now=job.created_at, **options)


def test_concurrent_workers_only_claim_a_job_once(tmp_path):
    """SQLite's immediate transaction serializes competing worker claims."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="concurrent"
    )
    workers = [WorkerLeaseStore(db) for _ in range(8)]
    barrier = Barrier(len(workers))

    def claim(index):
        barrier.wait()
        return workers[index].claim_next(f"worker-{index}", now=job.created_at)

    with ThreadPoolExecutor(max_workers=len(workers)) as pool:
        results = list(pool.map(claim, range(len(workers))))

    winners = [result for result in results if result is not None]
    assert len(winners) == 1
    assert winners[0].id == job.id


def test_expired_lease_exhausts_attempt_budget(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="expired-limit"
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", lease_seconds=5, max_attempts=1, now=job.created_at)

    after_expiry = (datetime.fromisoformat(job.created_at) + timedelta(seconds=6)).isoformat()
    assert workers.claim_next("worker-b", max_attempts=1, now=after_expiry) is None
    persisted = JobStore(db).get_job(job.id)
    assert persisted.status.value == "failed"
    assert persisted.error == "worker lease expired"


def test_expired_worker_cannot_renew_lease(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="heartbeat-expired"
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", lease_seconds=5, now=job.created_at)
    after_expiry = (datetime.fromisoformat(job.created_at) + timedelta(seconds=6)).isoformat()

    assert not workers.heartbeat(job.id, "worker-a", now=after_expiry)


def test_expired_lease_reclaim_fences_previous_worker(tmp_path):
    """A reclaimed lease belongs only to the new worker, including heartbeats."""
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default", idempotency_key="lease-fencing"
    )
    first = WorkerLeaseStore(db)
    second = WorkerLeaseStore(db)
    first_claim = first.claim_next("worker-a", lease_seconds=5, now=job.created_at)
    assert first_claim is not None

    after_expiry = (
        datetime.fromisoformat(job.created_at) + timedelta(seconds=6)
    ).isoformat()
    second_claim = second.claim_next("worker-b", now=after_expiry)
    assert second_claim is not None and second_claim.id == job.id

    later = (
        datetime.fromisoformat(after_expiry) + timedelta(seconds=1)
    ).isoformat()
    assert not first.heartbeat(job.id, "worker-a", now=later)
    with pytest.raises(JobConflictError):
        first.finish(job.id, "worker-a", succeeded=True, now=later)
    assert second.heartbeat(job.id, "worker-b", now=later)


def test_recover_orphaned_running_job_only_after_age_threshold(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="orphan-recovery",
    )
    with __import__("sqlite3").connect(db) as connection:
        connection.execute("UPDATE jobs SET status='running' WHERE id=?", (job.id,))
    workers = WorkerLeaseStore(db)
    now = (datetime.fromisoformat(job.created_at) + timedelta(seconds=600)).isoformat()

    assert workers.recover_orphaned_jobs(min_age_seconds=900, now=now) == []
    recovered = workers.recover_orphaned_jobs(min_age_seconds=300, now=now)

    assert recovered == [job.id]
    persisted = JobStore(db).get_job(job.id)
    assert persisted.status.value == "queued"
    assert persisted.error == "worker_lease_missing_recovered"


def test_recovery_does_not_touch_jobs_with_active_or_expired_lease(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="leased-not-orphan",
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", lease_seconds=5, now=job.created_at)
    now = (datetime.fromisoformat(job.created_at) + timedelta(seconds=600)).isoformat()

    assert workers.recover_orphaned_jobs(min_age_seconds=1, now=now) == []
    assert JobStore(db).get_job(job.id).status.value == "running"


def test_orphan_recovery_dry_run_does_not_mutate_jobs(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="orphan-dry-run",
    )
    with __import__("sqlite3").connect(db) as connection:
        connection.execute("UPDATE jobs SET status='running' WHERE id=?", (job.id,))
    workers = WorkerLeaseStore(db)
    now = (datetime.fromisoformat(job.created_at) + timedelta(seconds=600)).isoformat()

    eligible = workers.recover_orphaned_jobs(
        min_age_seconds=300, now=now, dry_run=True
    )

    assert eligible == [job.id]
    persisted = JobStore(db).get_job(job.id)
    assert persisted.status.value == "running"
    assert persisted.error is None


def test_reclaimed_lease_fences_stale_process_reusing_worker_id(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="same-worker-id-fencing",
    )
    stale_process = WorkerLeaseStore(db)
    restarted_process = WorkerLeaseStore(db)
    first_claim = stale_process.claim_next(
        "local-worker", lease_seconds=5, now=job.created_at
    )
    assert first_claim is not None

    after_expiry = (
        datetime.fromisoformat(job.created_at) + timedelta(seconds=6)
    ).isoformat()
    second_claim = restarted_process.claim_next(
        "local-worker", now=after_expiry
    )
    assert second_claim is not None and second_claim.id == job.id

    later = (
        datetime.fromisoformat(after_expiry) + timedelta(seconds=1)
    ).isoformat()
    assert not stale_process.heartbeat(job.id, "local-worker", now=later)
    with pytest.raises(JobConflictError):
        stale_process.finish(
            job.id, "local-worker", succeeded=True, now=later,
            result_json='{"stale": true}',
        )
    assert restarted_process.heartbeat(job.id, "local-worker", now=later)


def test_finished_worker_clears_in_memory_lease_fence(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="lease-map-cleanup",
    )
    workers = WorkerLeaseStore(db)
    assert workers.claim_next("local-worker") is not None
    assert job.id in workers._lease_attempts

    workers.finish(job.id, "local-worker", succeeded=True)

    assert job.id not in workers._lease_attempts


def test_worker_instance_without_claim_cannot_reuse_same_worker_id(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="lease-instance-token",
    )
    owner = WorkerLeaseStore(db)
    other_instance = WorkerLeaseStore(db)
    assert owner.claim_next("local-worker") is not None

    assert not other_instance.heartbeat(job.id, "local-worker")
    with pytest.raises(JobConflictError):
        other_instance.finish(job.id, "local-worker", succeeded=True)
    assert owner.heartbeat(job.id, "local-worker")


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("max_attempts", True),
        ("max_attempts", 1.5),
        ("max_attempts", 21),
    ],
)
def test_claim_next_rejects_unbounded_or_non_integer_attempt_limits(tmp_path, option, value):
    db = tmp_path / "jobs.sqlite3"
    JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={},
        tenant_id="default", idempotency_key="bounded-claim",
    )
    workers = WorkerLeaseStore(db)
    with pytest.raises(ValueError):
        workers.claim_next("worker-a", **{option: value})


@pytest.mark.parametrize("value", [True, 1.5, 21])
def test_finish_rejects_unbounded_or_non_integer_attempt_limits(tmp_path, value):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={},
        tenant_id="default", idempotency_key="bounded-finish",
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", now=job.created_at)
    with pytest.raises(ValueError, match="max_attempts"):
        workers.finish(
            job.id, "worker-a", succeeded=False, max_attempts=value,
            now=job.created_at,
        )

@pytest.mark.parametrize(
    "job_id,worker_id",
    [(None, "worker-a"), (1, "worker-a"), (" ", "worker-a"), ("job", None), ("job", 1), ("job", " ")],
)
def test_worker_heartbeat_rejects_invalid_identity(tmp_path, job_id, worker_id):
    workers = WorkerLeaseStore(tmp_path / "jobs.sqlite3")
    with pytest.raises(ValueError, match="job_id and worker_id"):
        workers.heartbeat(job_id, worker_id)


@pytest.mark.parametrize(
    "succeeded,error_code",
    [(1, None), ("yes", None), (True, 1), (False, [])],
)
def test_worker_finish_rejects_invalid_result_flags(tmp_path, succeeded, error_code):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="strict-finish-flags",
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", now=job.created_at)
    with pytest.raises(ValueError, match="succeeded must be boolean"):
        workers.finish(
            job.id, "worker-a", succeeded=succeeded, error_code=error_code,
            now=job.created_at,
        )

@pytest.mark.parametrize(
    "result_json",
    [None, 1, "[]", '"text"', '{"value": NaN}', '{"value": Infinity}', 'not-json'],
)
def test_finish_rejects_invalid_worker_result_json(tmp_path, result_json):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="strict-result-json",
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", now=job.created_at)
    if result_json is None:
        return
    with pytest.raises((TypeError, ValueError), match="result_json"):
        workers.finish(
            job.id, "worker-a", succeeded=True, result_json=result_json,
            now=job.created_at,
        )
    assert JobStore(db).get_job(job.id).status.value == "running"


def test_finish_does_not_accept_result_for_failed_job(tmp_path):
    db = tmp_path / "jobs.sqlite3"
    job = JobStore(db).create_job(
        channel_id="c1", kind="draft", payload={}, tenant_id="default",
        idempotency_key="failed-result-json",
    )
    workers = WorkerLeaseStore(db)
    workers.claim_next("worker-a", now=job.created_at)
    with pytest.raises(ValueError, match="only be persisted for a successful"):
        workers.finish(
            job.id, "worker-a", succeeded=False, result_json='{"unsafe": true}',
            now=job.created_at,
        )
    assert JobStore(db).get_job(job.id).status.value == "running"

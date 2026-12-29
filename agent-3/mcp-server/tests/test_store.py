import pytest

from youtube_agent.domain import JobStatus
from youtube_agent.store import JobConflictError, JobStore


def test_create_job_is_idempotent(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    first = store.create_job(
        channel_id="channel-a", kind="research", payload={"topic": "lost cities"},
        idempotency_key="research-001", tenant_id="default",
    )
    second = store.create_job(
        channel_id="channel-a", kind="research", payload={"topic": "different payload"},
        idempotency_key="research-001", tenant_id="default",
    )
    assert first.id == second.id
    assert second.payload == {"topic": "lost cities"}


def test_jobs_have_guarded_transitions(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job(
        channel_id="channel-a", kind="draft", payload={},
        idempotency_key="draft-001", tenant_id="default",
    )
    assert store.transition(job.id, JobStatus.RUNNING, tenant_id="default").status == JobStatus.RUNNING
    assert store.transition(job.id, JobStatus.SUCCEEDED, tenant_id="default").status == JobStatus.SUCCEEDED
    with pytest.raises(JobConflictError):
        store.transition(job.id, JobStatus.RUNNING, tenant_id="default")


def test_blocked_job_requires_release_before_queue(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job(
        channel_id="channel-a", kind="publish", payload={},
        idempotency_key="publish-001", blocked=True, tenant_id="default",
    )
    assert job.status == JobStatus.BLOCKED
    assert store.transition(job.id, JobStatus.QUEUED, tenant_id="default").status == JobStatus.QUEUED


def test_idempotency_is_scoped_to_tenant(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    first = store.create_job(
        tenant_id="tenant-a", channel_id="channel-a", kind="research",
        payload={"topic": "one"}, idempotency_key="same-key",
    )
    second = store.create_job(
        tenant_id="tenant-b", channel_id="channel-a", kind="research",
        payload={"topic": "two"}, idempotency_key="same-key",
    )
    assert first.id != second.id
    assert first.tenant_id == "tenant-a"
    assert second.tenant_id == "tenant-b"
    assert store.get_job(first.id, tenant_id="tenant-b") is None
    assert store.get_job(first.id, tenant_id="tenant-a") == first


def test_transition_cannot_cross_tenant_boundary(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job(
        tenant_id="tenant-a", channel_id="channel-a", kind="draft",
        payload={}, idempotency_key="draft-tenant",
    )
    with pytest.raises(KeyError):
        store.transition(job.id, JobStatus.RUNNING, tenant_id="tenant-b")
    assert store.get_job(job.id, tenant_id="tenant-a").status == JobStatus.QUEUED


def test_legacy_database_migrates_to_default_tenant(tmp_path):
    import sqlite3

    database = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database)
    connection.execute("""
        CREATE TABLE jobs (
            id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, kind TEXT NOT NULL,
            payload_json TEXT NOT NULL, status TEXT NOT NULL, idempotency_key TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, error TEXT,
            UNIQUE(channel_id, idempotency_key)
        )
    """)
    connection.execute(
        "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("legacy-id", "channel-a", "draft", "{}", "queued", "legacy-key",
         "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00", None),
    )
    connection.commit()
    connection.close()

    store = JobStore(database)
    migrated = store.get_job("legacy-id", tenant_id="default")
    assert migrated is not None
    assert migrated.tenant_id == "default"
    # The old uniqueness rule is gone: another tenant can use the same key.
    other = store.create_job(
        tenant_id="tenant-b", channel_id="channel-a", kind="draft",
        payload={}, idempotency_key="legacy-key",
    )
    assert other.id != migrated.id


@pytest.mark.parametrize("tenant_id", ["", " ", "x" * 129, None, 1, "tenant\nother"])
def test_job_store_rejects_invalid_tenant_scope(tmp_path, tenant_id):
    store = JobStore(tmp_path / "invalid-tenant.sqlite3")
    with pytest.raises((ValueError, TypeError), match="tenant_id"):
        store.create_job(
            tenant_id=tenant_id, channel_id="channel-a", kind="draft",
            payload={}, idempotency_key="job-1",
        )



def test_job_payload_size_is_bounded_before_persistence(tmp_path):
    import sqlite3

    database = tmp_path / "bounded.sqlite3"
    store = JobStore(database, max_payload_bytes=1024)
    with pytest.raises(ValueError, match="payload exceeds"):
        store.create_job(
            tenant_id="default", channel_id="channel-a", kind="draft",
            payload={"prompt": "x" * 1100}, idempotency_key="too-large",
        )
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


@pytest.mark.parametrize("payload", [[], "text", {"value": float("nan")}, {"value": float("inf")}, {1: "numeric key"}, {True: "boolean key"}, {"nested": (1, 2)}, {"nested": b"bytes"}, {"nested": "\ud800"}])
def test_job_payload_requires_finite_json_object(tmp_path, payload):
    store = JobStore(tmp_path / "invalid-payload.sqlite3")
    with pytest.raises((TypeError, ValueError), match="payload"):
        store.create_job(
            tenant_id="default", channel_id="channel-a", kind="draft",
            payload=payload, idempotency_key="invalid-payload",
        )


@pytest.mark.parametrize("limit", [True, 0, 1023, 10 * 1024 * 1024 + 1, "4096"])
def test_job_store_rejects_invalid_payload_size_limit(tmp_path, limit):
    with pytest.raises(ValueError, match="max_payload_bytes"):
        JobStore(tmp_path / "invalid-limit.sqlite3", max_payload_bytes=limit)

@pytest.mark.parametrize(
    "field,value",
    [
        ("channel_id", None), ("channel_id", 1), ("channel_id", " "),
        ("kind", None), ("kind", []), ("kind", " "),
        ("idempotency_key", None), ("idempotency_key", 1), ("idempotency_key", " "),
    ],
)
def test_job_creation_rejects_invalid_string_identities(tmp_path, field, value):
    store = JobStore(tmp_path / "invalid-identities.sqlite3")
    args = {
        "tenant_id": "default", "channel_id": "channel-a", "kind": "draft",
        "payload": {}, "idempotency_key": "job-1",
    }
    args[field] = value
    with pytest.raises(ValueError, match="channel_id, kind and idempotency_key"):
        store.create_job(**args)


@pytest.mark.parametrize("blocked", [None, 0, 1, "false", []])
def test_job_creation_requires_boolean_blocked_flag(tmp_path, blocked):
    store = JobStore(tmp_path / "invalid-blocked.sqlite3")
    with pytest.raises(TypeError, match="blocked"):
        store.create_job(
            tenant_id="default", channel_id="channel-a", kind="draft",
            payload={}, idempotency_key="job-1", blocked=blocked,
        )

@pytest.mark.parametrize("job_id", [None, 1, [], " "])
def test_job_transition_rejects_invalid_job_identity(tmp_path, job_id):
    store = JobStore(tmp_path / "invalid-transition-id.sqlite3")
    with pytest.raises(ValueError, match="job_id"):
        store.transition(job_id, JobStatus.RUNNING)


@pytest.mark.parametrize("new_status", ["running", None, 1, []])
def test_job_transition_requires_status_enum(tmp_path, new_status):
    store = JobStore(tmp_path / "invalid-transition-status.sqlite3")
    job = store.create_job(
        tenant_id="default", channel_id="channel-a", kind="draft",
        payload={}, idempotency_key="transition-status",
    )
    with pytest.raises(TypeError, match="JobStatus"):
        store.transition(job.id, new_status)


@pytest.mark.parametrize("error", [1, [], {}])
def test_job_transition_requires_string_error(tmp_path, error):
    store = JobStore(tmp_path / "invalid-transition-error.sqlite3")
    job = store.create_job(
        tenant_id="default", channel_id="channel-a", kind="draft",
        payload={}, idempotency_key="transition-error",
    )
    with pytest.raises(TypeError, match="error"):
        store.transition(job.id, JobStatus.RUNNING, error=error)

@pytest.mark.parametrize("job_id", [None, 1, [], " "])
def test_job_lookup_rejects_invalid_job_identity(tmp_path, job_id):
    store = JobStore(tmp_path / "invalid-lookup-id.sqlite3")
    with pytest.raises(ValueError, match="job_id"):
        store.get_job(job_id)

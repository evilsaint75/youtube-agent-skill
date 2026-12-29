from inspect import signature
from pathlib import Path

import pytest

from youtube_agent.postgres_store import PostgresJobStore


def test_postgres_store_requires_database_url(monkeypatch):
    monkeypatch.delenv("YOUTUBE_AGENT_DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="YOUTUBE_AGENT_DATABASE_URL"):
        PostgresJobStore()


def test_postgres_store_requires_optional_driver(monkeypatch):
    pytest.importorskip("psycopg")
    monkeypatch.setenv("YOUTUBE_AGENT_DATABASE_URL", "postgresql://unused")
    store = PostgresJobStore()
    assert store.database_url == "postgresql://unused"


def test_postgres_migration_enforces_tenant_row_level_security():
    migration = (
        Path(__file__).parents[1] / "migrations" / "0001_jobs.sql"
    ).read_text(encoding="utf-8")
    assert "UNIQUE (tenant_id, channel_id, idempotency_key)" in migration
    assert "tenant_id TEXT NOT NULL" in migration
    assert "ENABLE ROW LEVEL SECURITY" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "current_setting('youtube_agent.tenant_id', true)" in migration


def test_repository_sets_transaction_local_tenant_scope(monkeypatch):
    pytest.importorskip("psycopg")
    monkeypatch.setenv("YOUTUBE_AGENT_DATABASE_URL", "postgresql://unused")
    store = PostgresJobStore()
    assert store._TENANT_SETTING_SQL == (
        "SELECT set_config('youtube_agent.tenant_id', %s, true)"
    )


def test_postgres_operations_require_explicit_tenant_scope():
    for method_name in ("create_job", "get_job", "transition"):
        parameter = signature(getattr(PostgresJobStore, method_name)).parameters["tenant_id"]
        assert parameter.default is parameter.empty

@pytest.mark.parametrize(
    "field,value",
    [
        ("channel_id", None), ("channel_id", " "), ("kind", 1),
        ("kind", " "), ("idempotency_key", []), ("idempotency_key", " "),
    ],
)
def test_postgres_create_job_rejects_invalid_identity_before_connect(field, value):
    store = object.__new__(PostgresJobStore)
    args = {
        "tenant_id": "tenant-a", "channel_id": "channel-a", "kind": "draft",
        "payload": {}, "idempotency_key": "job-1",
    }
    args[field] = value
    with pytest.raises(ValueError, match="channel_id, kind and idempotency_key"):
        store.create_job(**args)


@pytest.mark.parametrize("blocked", [0, 1, None, "false"])
def test_postgres_create_job_requires_boolean_blocked_before_connect(blocked):
    store = object.__new__(PostgresJobStore)
    with pytest.raises(TypeError, match="blocked"):
        store.create_job(
            tenant_id="tenant-a", channel_id="channel-a", kind="draft",
            payload={}, idempotency_key="job-1", blocked=blocked,
        )


@pytest.mark.parametrize("payload", [[], {"bad": float("nan")}, {"bad": float("inf")}])
def test_postgres_create_job_rejects_non_json_payload_before_connect(payload):
    store = object.__new__(PostgresJobStore)
    with pytest.raises((TypeError, ValueError), match="payload"):
        store.create_job(
            tenant_id="tenant-a", channel_id="channel-a", kind="draft",
            payload=payload, idempotency_key="job-1",
        )


@pytest.mark.parametrize("job_id", [None, 1, [], " "])
def test_postgres_get_job_rejects_invalid_id_before_connect(job_id):
    store = object.__new__(PostgresJobStore)
    with pytest.raises(ValueError, match="job_id"):
        store.get_job(job_id, tenant_id="tenant-a")


@pytest.mark.parametrize("status", ["running", None, 1, []])
def test_postgres_transition_requires_job_status_before_connect(status):
    store = object.__new__(PostgresJobStore)
    with pytest.raises(TypeError, match="JobStatus"):
        store.transition("job-1", status, tenant_id="tenant-a")

@pytest.mark.parametrize(
    "payload",
    [
        {1: "numeric key"}, {True: "boolean key"},
        {"nested": (1, 2)}, {"nested": b"bytes"},
        {"nested": "\ud800"},
    ],
)
def test_postgres_create_job_rejects_non_json_values_before_connect(payload):
    store = object.__new__(PostgresJobStore)
    with pytest.raises(ValueError, match="payload"):
        store.create_job(
            tenant_id="tenant-a", channel_id="channel-a", kind="draft",
            payload=payload, idempotency_key="invalid-json",
        )


def test_postgres_create_job_rejects_oversized_payload_before_connect():
    store = object.__new__(PostgresJobStore)
    with pytest.raises(ValueError, match="1 MiB"):
        store.create_job(
            tenant_id="tenant-a", channel_id="channel-a", kind="draft",
            payload={"value": "x" * (1024 * 1024)},
            idempotency_key="oversized-json",
        )

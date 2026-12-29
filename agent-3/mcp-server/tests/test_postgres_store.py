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

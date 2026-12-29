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


def test_postgres_migration_has_tenant_scoped_unique_key():
    migration = (
        Path(__file__).parents[1] / "migrations" / "0001_jobs.sql"
    ).read_text(encoding="utf-8")
    assert "UNIQUE (tenant_id, channel_id, idempotency_key)" in migration
    assert "tenant_id TEXT NOT NULL" in migration

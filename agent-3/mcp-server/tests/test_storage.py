from pathlib import Path

import pytest

from youtube_agent.storage import create_job_store


def test_sqlite_is_default_and_remains_local(tmp_path, monkeypatch):
    monkeypatch.delenv("YOUTUBE_AGENT_JOB_STORE", raising=False)
    store = create_job_store(tmp_path / "jobs.sqlite3")
    assert store.__class__.__name__ == "JobStore"


def test_unknown_backend_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="YOUTUBE_AGENT_JOB_STORE"):
        create_job_store(tmp_path / "jobs.sqlite3", backend="mysql")


def test_postgres_selection_requires_database_url(tmp_path, monkeypatch):
    monkeypatch.setenv("YOUTUBE_AGENT_JOB_STORE", "postgres")
    monkeypatch.delenv("YOUTUBE_AGENT_DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="YOUTUBE_AGENT_DATABASE_URL"):
        create_job_store(tmp_path / "unused.sqlite3")


def test_postgres_selection_requires_optional_driver(tmp_path, monkeypatch):
    pytest.importorskip("psycopg")
    store = create_job_store(
        tmp_path / "unused.sqlite3",
        backend="postgres",
        database_url="postgresql://unused",
    )
    assert store.__class__.__name__ == "PostgresJobStore"

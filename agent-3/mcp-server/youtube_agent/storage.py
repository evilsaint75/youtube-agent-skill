"""Explicit job-store backend selection for the MCP server.

SQLite is the safe default. PostgreSQL is opt-in and requires its optional
dependency and a pre-provisioned schema.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .store import JobStore


def create_job_store(
    database: str | Path,
    *,
    backend: str | None = None,
    database_url: str | None = None,
) -> Any:
    """Create the configured job store without silently migrating a database."""
    selected = (backend or os.environ.get("YOUTUBE_AGENT_JOB_STORE", "sqlite")).strip().lower()
    if selected == "sqlite":
        return JobStore(database)
    if selected == "postgres":
        from .postgres_store import PostgresJobStore

        store = PostgresJobStore(database_url=database_url)
        return store
    raise ValueError(
        "YOUTUBE_AGENT_JOB_STORE must be either 'sqlite' or 'postgres'"
    )

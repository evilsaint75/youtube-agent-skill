"""Small SQLite job store with idempotent creation and guarded transitions.

This is a local-development persistence layer, not yet a distributed queue.
Production deployments should move the same repository contract to
PostgreSQL and dispatch work through a durable worker system.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator
from typing import Any

from .domain import Job, JobStatus, utc_now


_ALLOWED_TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.BLOCKED: {JobStatus.QUEUED, JobStatus.CANCELLED},
    JobStatus.QUEUED: {JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.BLOCKED},
    JobStatus.RUNNING: {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.QUEUED},
    JobStatus.SUCCEEDED: set(),
    JobStatus.FAILED: {JobStatus.QUEUED, JobStatus.CANCELLED},
    JobStatus.CANCELLED: set(),
}


class JobConflictError(ValueError):
    """Raised when a job transition is not allowed."""


class JobStore:
    def __init__(self, database: str | Path):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialise()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database, timeout=10)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialise(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT,
                    UNIQUE(channel_id, idempotency_key)
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at)")

    @staticmethod
    def _decode(row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            channel_id=row["channel_id"],
            kind=row["kind"],
            payload=json.loads(row["payload_json"]),
            status=JobStatus(row["status"]),
            idempotency_key=row["idempotency_key"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            error=row["error"],
        )

    def create_job(
        self,
        *,
        channel_id: str,
        kind: str,
        payload: dict[str, Any],
        idempotency_key: str,
        blocked: bool = False,
    ) -> Job:
        if not channel_id.strip() or not kind.strip() or not idempotency_key.strip():
            raise ValueError("channel_id, kind and idempotency_key are required")
        job = Job.new(
            channel_id=channel_id,
            kind=kind,
            payload=payload,
            idempotency_key=idempotency_key,
            status=JobStatus.BLOCKED if blocked else JobStatus.QUEUED,
        )
        with self._connect() as db:
            db.execute(
                """INSERT OR IGNORE INTO jobs
                   (id, channel_id, kind, payload_json, status, idempotency_key, created_at, updated_at, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)""",
                (
                    job.id, job.channel_id, job.kind, json.dumps(job.payload, sort_keys=True),
                    job.status.value, job.idempotency_key, job.created_at, job.updated_at,
                ),
            )
            row = db.execute(
                "SELECT * FROM jobs WHERE channel_id = ? AND idempotency_key = ?",
                (channel_id, idempotency_key),
            ).fetchone()
            return self._decode(row)

    def get_job(self, job_id: str) -> Job | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._decode(row) if row else None

    def transition(
        self,
        job_id: str,
        new_status: JobStatus,
        *,
        error: str | None = None,
    ) -> Job:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            current = JobStatus(row["status"])
            if new_status not in _ALLOWED_TRANSITIONS[current]:
                raise JobConflictError(f"Cannot transition job from {current.value} to {new_status.value}")
            db.execute(
                "UPDATE jobs SET status = ?, updated_at = ?, error = ? WHERE id = ?",
                (new_status.value, utc_now(), error, job_id),
            )
            updated = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._decode(updated)

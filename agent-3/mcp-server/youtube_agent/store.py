"""SQLite job store with tenant-scoped idempotency and guarded transitions.

SQLite remains the local-development backend. This schema is a compatibility
step toward a production PostgreSQL repository; it is not a distributed queue.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .audit import canonical_scope_hash
from .domain import Job, JobStatus, utc_now, validate_tenant_id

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
    def __init__(self, database: str | Path, *, max_payload_bytes: int = 1024 * 1024):
        if (
            not isinstance(max_payload_bytes, int) or isinstance(max_payload_bytes, bool)
            or not 1024 <= max_payload_bytes <= 10 * 1024 * 1024
        ):
            raise ValueError("max_payload_bytes must be between 1024 and 10485760")
        self.database = str(database)
        self.max_payload_bytes = max_payload_bytes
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
            columns = {
                row["name"] for row in db.execute("PRAGMA table_info(jobs)").fetchall()
            }
            if columns and "tenant_id" not in columns:
                # Rebuild the legacy table: SQLite cannot drop its old unique
                # constraint in place. Existing rows belong to the default tenant.
                db.execute("""
                    CREATE TABLE jobs_tenant_new (
                        id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        channel_id TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        idempotency_key TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        error TEXT,
                        UNIQUE(tenant_id, channel_id, idempotency_key)
                    )
                """)
                db.execute("""
                    INSERT INTO jobs_tenant_new
                    SELECT id, 'default', channel_id, kind, payload_json, status,
                           idempotency_key, created_at, updated_at, error
                    FROM jobs
                """)
                db.execute("DROP TABLE jobs")
                db.execute("ALTER TABLE jobs_tenant_new RENAME TO jobs")
            elif not columns:
                db.execute("""
                    CREATE TABLE jobs (
                        id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        channel_id TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        idempotency_key TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        error TEXT,
                        UNIQUE(tenant_id, channel_id, idempotency_key)
                    )
                """)
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_tenant_status_created "
                "ON jobs(tenant_id, status, created_at)"
            )

    @staticmethod
    def _decode(row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            tenant_id=row["tenant_id"],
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
        tenant_id: str,
    ) -> Job:
        tenant_id = validate_tenant_id(tenant_id)
        if any(
            not isinstance(value, str) or not value.strip()
            for value in (channel_id, kind, idempotency_key)
        ):
            raise ValueError("channel_id, kind and idempotency_key are required strings")
        if not isinstance(blocked, bool):
            raise TypeError("blocked must be a boolean")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a JSON object")
        try:
            canonical_scope_hash(payload)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must contain only finite JSON values with string keys") from exc
        try:
            payload_json = json.dumps(payload, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must contain only finite JSON values") from exc
        if len(payload_json.encode("utf-8")) > self.max_payload_bytes:
            raise ValueError("job payload exceeds configured size limit")
        job = Job.new(
            tenant_id=tenant_id,
            channel_id=channel_id,
            kind=kind,
            payload=payload,
            idempotency_key=idempotency_key,
            status=JobStatus.BLOCKED if blocked else JobStatus.QUEUED,
        )
        with self._connect() as db:
            db.execute(
                """INSERT OR IGNORE INTO jobs
                   (id, tenant_id, channel_id, kind, payload_json, status, idempotency_key,
                    created_at, updated_at, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)""",
                (
                    job.id, job.tenant_id, job.channel_id, job.kind,
                    payload_json, job.status.value,
                    job.idempotency_key, job.created_at, job.updated_at,
                ),
            )
            row = db.execute(
                """SELECT * FROM jobs
                   WHERE tenant_id = ? AND channel_id = ? AND idempotency_key = ?""",
                (tenant_id, channel_id, idempotency_key),
            ).fetchone()
            return self._decode(row)

    def get_job(self, job_id: str, *, tenant_id: str = "default") -> Job | None:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id is required")
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM jobs WHERE id = ? AND tenant_id = ?", (job_id, tenant_id)
            ).fetchone()
            return self._decode(row) if row else None

    def transition(
        self,
        job_id: str,
        new_status: JobStatus,
        *,
        tenant_id: str = "default",
        error: str | None = None,
    ) -> Job:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id is required")
        if not isinstance(new_status, JobStatus):
            raise TypeError("new_status must be a JobStatus value")
        if error is not None and not isinstance(error, str):
            raise TypeError("error must be a string when provided")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM jobs WHERE id = ? AND tenant_id = ?", (job_id, tenant_id)
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            current = JobStatus(row["status"])
            if new_status not in _ALLOWED_TRANSITIONS[current]:
                raise JobConflictError(f"Cannot transition job from {current.value} to {new_status.value}")
            db.execute(
                "UPDATE jobs SET status = ?, updated_at = ?, error = ? "
                "WHERE id = ? AND tenant_id = ?",
                (new_status.value, utc_now(), error, job_id, tenant_id),
            )
            updated = db.execute(
                "SELECT * FROM jobs WHERE id = ? AND tenant_id = ?", (job_id, tenant_id)
            ).fetchone()
            return self._decode(updated)

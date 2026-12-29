"""Optional PostgreSQL job repository.

Install the `postgres` extra and set YOUTUBE_AGENT_DATABASE_URL to use it.
SQLite remains the default local-development backend.
"""
from __future__ import annotations

import json
import os
from typing import Any

from .audit import canonical_scope_hash
from .domain import Job, JobStatus, utc_now, validate_tenant_id
from .store import _ALLOWED_TRANSITIONS, JobConflictError


class PostgresJobStore:
    """Tenant-scoped job store backed by PostgreSQL and psycopg 3.

    Each operation sets a transaction-local tenant scope. PostgreSQL RLS is
    the database-side enforcement boundary; tenant_id must still come from a
    trusted authenticated principal at the application boundary.
    """

    _TENANT_SETTING_SQL = "SELECT set_config('youtube_agent.tenant_id', %s, true)"

    def __init__(self, database_url: str | None = None):
        self.database_url = database_url or os.environ.get("YOUTUBE_AGENT_DATABASE_URL")
        if not self.database_url:
            raise ValueError("YOUTUBE_AGENT_DATABASE_URL is required for PostgreSQL")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL support requires the optional 'postgres' extra"
            ) from exc
        self._psycopg = psycopg
        self._dict_row = dict_row

    def _connect(self, tenant_id: str):
        tenant_id = validate_tenant_id(tenant_id)
        connection = self._psycopg.connect(
            self.database_url, row_factory=self._dict_row
        )
        # SET LOCAL semantics: the value is cleared automatically at transaction
        # end and cannot leak through a future pooled/reused connection.
        connection.execute(
            self._TENANT_SETTING_SQL,
            (tenant_id,),
        )
        return connection

    def initialise(self) -> None:
        """Apply the idempotent base schema; run with a migration-capable DB role."""
        from pathlib import Path

        migration = (
            Path(__file__).parent.parent / "migrations" / "0001_jobs.sql"
        ).read_text(encoding="utf-8")
        with self._psycopg.connect(self.database_url) as connection:
            connection.execute(migration)

    @staticmethod
    def _decode(row: dict[str, Any]) -> Job:
        payload = row["payload"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        return Job(
            id=str(row["id"]),
            tenant_id=row["tenant_id"],
            channel_id=row["channel_id"],
            kind=row["kind"],
            payload=payload,
            status=JobStatus(row["status"]),
            idempotency_key=row["idempotency_key"],
            created_at=row["created_at"].isoformat(),
            updated_at=row["updated_at"].isoformat(),
            error=row["error"],
        )

    def create_job(
        self, *, channel_id: str, kind: str, payload: dict[str, Any],
        idempotency_key: str, blocked: bool = False, tenant_id: str,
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
            encoded_payload = json.dumps(payload, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must contain only finite JSON values") from exc
        if len(encoded_payload.encode("utf-8")) > 1024 * 1024:
            raise ValueError("job payload exceeds configured 1 MiB size limit")
        status = JobStatus.BLOCKED if blocked else JobStatus.QUEUED
        now = utc_now()
        with self._connect(tenant_id) as connection:
            row = connection.execute(
                """INSERT INTO jobs
                   (tenant_id, channel_id, kind, payload, status, idempotency_key,
                    created_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (tenant_id, channel_id, idempotency_key) DO NOTHING
                   RETURNING *""",
                (tenant_id, channel_id, kind, self._psycopg.types.json.Jsonb(payload),
                 status.value, idempotency_key, now, now),
            ).fetchone()
            if row is None:
                row = connection.execute(
                    """SELECT * FROM jobs WHERE tenant_id=%s AND channel_id=%s
                       AND idempotency_key=%s""",
                    (tenant_id, channel_id, idempotency_key),
                ).fetchone()
            return self._decode(row)

    def get_job(self, job_id: str, *, tenant_id: str) -> Job | None:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id is required")
        with self._connect(tenant_id) as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE id=%s AND tenant_id=%s",
                (job_id, tenant_id),
            ).fetchone()
            return self._decode(row) if row else None

    def transition(
        self, job_id: str, new_status: JobStatus, *,
        tenant_id: str, error: str | None = None,
    ) -> Job:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id is required")
        if not isinstance(new_status, JobStatus):
            raise TypeError("new_status must be a JobStatus value")
        if error is not None and not isinstance(error, str):
            raise TypeError("error must be a string when provided")
        with self._connect(tenant_id) as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE id=%s AND tenant_id=%s FOR UPDATE",
                (job_id, tenant_id),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            current = JobStatus(row["status"])
            if new_status not in _ALLOWED_TRANSITIONS[current]:
                raise JobConflictError(
                    f"Cannot transition job from {current.value} to {new_status.value}"
                )
            updated = connection.execute(
                """UPDATE jobs SET status=%s, updated_at=%s, error=%s
                   WHERE id=%s AND tenant_id=%s RETURNING *""",
                (new_status.value, utc_now(), error, job_id, tenant_id),
            ).fetchone()
            return self._decode(updated)

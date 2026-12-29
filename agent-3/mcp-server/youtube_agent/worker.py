"""Single-host SQLite worker leases and bounded retry scheduling."""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from .domain import Job, utc_now
from .store import JobConflictError, JobStore


def find_orphaned_jobs_readonly(
    database: str | Path, *, min_age_seconds: int = 300, now: str | None = None
) -> list[str]:
    """List old running jobs without leases using a strictly read-only DB handle."""
    if (
        not isinstance(min_age_seconds, int)
        or isinstance(min_age_seconds, bool)
        or not 1 <= min_age_seconds <= 604800
    ):
        raise ValueError("min_age_seconds must be between 1 and 604800")
    path = Path(database).expanduser()
    if not path.is_file():
        raise FileNotFoundError("Database file does not exist")
    current = now or utc_now()
    cutoff = (datetime.fromisoformat(current) - timedelta(seconds=min_age_seconds)).isoformat()
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=5) as db:
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        if "jobs" not in tables:
            raise sqlite3.OperationalError("Job table is missing")
        if "worker_leases" in tables:
            rows = db.execute(
                """SELECT j.id FROM jobs j
                   LEFT JOIN worker_leases l ON l.job_id=j.id
                   WHERE j.status='running' AND l.job_id IS NULL
                     AND j.updated_at<=?
                   ORDER BY j.updated_at, j.id""",
                (cutoff,),
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT id FROM jobs WHERE status='running' AND updated_at<=?
                   ORDER BY updated_at, id""",
                (cutoff,),
            ).fetchall()
    return [row[0] for row in rows]


class WorkerLeaseStore:
    """Coordinates local workers on one host; not a distributed queue."""

    def __init__(self, database: str | Path):
        self.jobs = JobStore(database)
        self.database = str(database)
        # Attempt numbers fence stale processes even when they reuse the same
        # configured worker_id after a lease has expired and been reclaimed.
        self._lease_attempts: dict[str, int] = {}
        with sqlite3.connect(self.database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS worker_leases (
                job_id TEXT PRIMARY KEY REFERENCES jobs(id), worker_id TEXT NOT NULL,
                expires_at TEXT NOT NULL, heartbeat_at TEXT NOT NULL,
                attempt_count INTEGER NOT NULL DEFAULT 1)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_worker_leases_expiry ON worker_leases(expires_at)")
            cols = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            if "available_at" not in cols:
                db.execute("ALTER TABLE jobs ADD COLUMN available_at TEXT")
                db.execute("UPDATE jobs SET available_at=created_at WHERE available_at IS NULL")
            db.execute("CREATE TABLE IF NOT EXISTS worker_attempts (job_id TEXT PRIMARY KEY REFERENCES jobs(id), attempt_count INTEGER NOT NULL)")

    def recover_orphaned_jobs(
        self, *, min_age_seconds: int = 300, now: str | None = None,
        dry_run: bool = False
    ) -> list[str]:
        """Explicitly requeue old running jobs that have no lease record.

        The age threshold avoids racing a worker during startup or brief
        lease-table inconsistencies. Expired leases are handled separately by
        claim_next and are never treated as orphaned here.
        """
        if (
            not isinstance(min_age_seconds, int)
            or isinstance(min_age_seconds, bool)
            or not 1 <= min_age_seconds <= 604800
        ):
            raise ValueError("min_age_seconds must be between 1 and 604800")
        current = now or utc_now()
        cutoff = (datetime.fromisoformat(current) - timedelta(seconds=min_age_seconds)).isoformat()
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                """SELECT j.id FROM jobs j
                   LEFT JOIN worker_leases l ON l.job_id=j.id
                   WHERE j.status='running' AND l.job_id IS NULL
                     AND j.updated_at<=?
                   ORDER BY j.updated_at, j.id""",
                (cutoff,),
            ).fetchall()
            job_ids = [row[0] for row in rows]
            if not dry_run:
                for job_id in job_ids:
                    db.execute(
                        """UPDATE jobs SET status='queued', updated_at=?, error=?,
                           available_at=? WHERE id=? AND status='running'
                           AND NOT EXISTS (SELECT 1 FROM worker_leases WHERE job_id=?)""",
                        (current, "worker_lease_missing_recovered", current, job_id, job_id),
                    )
        return job_ids

    def claim_next(self, worker_id: str, *, lease_seconds: int = 60,
                   max_attempts: int = 3, now: str | None = None) -> Job | None:
        if (
            not isinstance(worker_id, str) or not worker_id.strip()
            or not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool)
            or not 1 <= lease_seconds <= 86400
            or not isinstance(max_attempts, int) or isinstance(max_attempts, bool)
            or not 1 <= max_attempts <= 20
        ):
            raise ValueError("worker_id, lease_seconds and max_attempts must be within their supported bounds")
        current = now or utc_now()
        expiry = (datetime.fromisoformat(current) + timedelta(seconds=lease_seconds)).isoformat()
        with sqlite3.connect(self.database, timeout=10) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            stale = db.execute("SELECT job_id, attempt_count FROM worker_leases WHERE expires_at <= ?", (current,)).fetchall()
            for lease in stale:
                attempts = db.execute("SELECT attempt_count FROM worker_attempts WHERE job_id=?", (lease["job_id"],)).fetchone()
                count = attempts[0] if attempts else lease["attempt_count"]
                status = "failed" if count >= max_attempts else "queued"
                db.execute("UPDATE jobs SET status=?, updated_at=?, error=? WHERE id=? AND status='running'",
                           (status, current, "worker lease expired", lease["job_id"]))
                db.execute("DELETE FROM worker_leases WHERE job_id=?", (lease["job_id"],))
            row = db.execute("""SELECT j.* FROM jobs j LEFT JOIN worker_leases l ON l.job_id=j.id
                WHERE j.status='queued' AND l.job_id IS NULL AND (j.available_at IS NULL OR j.available_at<=?) ORDER BY j.created_at, j.id LIMIT 1""", (current,)).fetchone()
            if row is None:
                return None
            db.execute("INSERT INTO worker_attempts(job_id,attempt_count) VALUES(?,1) ON CONFLICT(job_id) DO UPDATE SET attempt_count=attempt_count+1", (row["id"],))
            attempt = db.execute("SELECT attempt_count FROM worker_attempts WHERE job_id=?", (row["id"],)).fetchone()[0]
            db.execute("UPDATE jobs SET status='running', updated_at=?, error=NULL WHERE id=?", (current, row["id"]))
            db.execute("INSERT INTO worker_leases(job_id,worker_id,expires_at,heartbeat_at,attempt_count) VALUES(?,?,?,?,?)",
                       (row["id"], worker_id, expiry, current, attempt))
            self._lease_attempts[row["id"]] = attempt
            return self.jobs.get_job(row["id"])

    def heartbeat(self, job_id: str, worker_id: str, *, lease_seconds: int = 60,
                  now: str | None = None) -> bool:
        if (
            not isinstance(job_id, str) or not job_id.strip()
            or not isinstance(worker_id, str) or not worker_id.strip()
        ):
            raise ValueError("job_id and worker_id are required strings")
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or not 1 <= lease_seconds <= 86400:
            raise ValueError("lease_seconds must be between 1 and 86400")
        current = now or utc_now()
        expiry = (datetime.fromisoformat(current) + timedelta(seconds=lease_seconds)).isoformat()
        attempt = self._lease_attempts.get(job_id)
        if attempt is None:
            return False
        with sqlite3.connect(self.database, timeout=10) as db:
            result = db.execute(
                "UPDATE worker_leases SET heartbeat_at=?, expires_at=? "
                "WHERE job_id=? AND worker_id=? AND attempt_count=? AND expires_at>?",
                (current, expiry, job_id, worker_id, attempt, current),
            )
            return result.rowcount == 1

    def finish(self, job_id: str, worker_id: str, *, succeeded: bool,
               error_code: str | None = None, max_attempts: int = 3,
               retry_delay_seconds: int = 0, now: str | None = None,
               result_json: str | None = None) -> Job:
        if (
            not isinstance(job_id, str) or not job_id.strip()
            or not isinstance(worker_id, str) or not worker_id.strip()
            or not isinstance(succeeded, bool)
            or (error_code is not None and not isinstance(error_code, str))
        ):
            raise ValueError("job_id and worker_id are required strings, succeeded must be boolean, and error_code must be a string")
        if result_json is not None:
            if not isinstance(result_json, str):
                raise TypeError("result_json must be a JSON object string")
            try:
                result_size = len(result_json.encode("utf-8"))
            except UnicodeEncodeError:
                raise ValueError("result_json must be valid UTF-8") from None
            if result_size > 50 * 1024 * 1024:
                raise ValueError("result_json exceeds the 50 MiB persistence limit")
            def reject_constant(value: str) -> None:
                raise ValueError(f"invalid JSON constant: {value}")

            try:
                parsed_result = json.loads(result_json, parse_constant=reject_constant)
            except (TypeError, ValueError) as exc:
                raise ValueError("result_json must contain finite JSON") from exc
            if not isinstance(parsed_result, dict):
                raise ValueError("result_json must encode a JSON object")

            def validate_finite_json(value: object) -> None:
                if isinstance(value, str):
                    try:
                        value.encode("utf-8")
                    except UnicodeEncodeError:
                        raise ValueError("result_json must contain valid Unicode strings") from None
                elif isinstance(value, float) and not math.isfinite(value):
                    raise ValueError("result_json must contain only finite JSON numbers")
                if isinstance(value, dict):
                    for key, nested in value.items():
                        validate_finite_json(key)
                        validate_finite_json(nested)
                elif isinstance(value, list):
                    for nested in value:
                        validate_finite_json(nested)

            validate_finite_json(parsed_result)
        if result_json is not None and not succeeded:
            raise ValueError("result_json can only be persisted for a successful job")
        if (
            not isinstance(max_attempts, int) or isinstance(max_attempts, bool)
            or not 1 <= max_attempts <= 20
            or not isinstance(retry_delay_seconds, int) or isinstance(retry_delay_seconds, bool)
            or not 0 <= retry_delay_seconds <= 86400
        ):
            raise ValueError("max_attempts must be between 1 and 20 and retry_delay_seconds between 0 and 86400")
        current = now or utc_now()
        with sqlite3.connect(self.database, timeout=10) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            lease = db.execute("SELECT * FROM worker_leases WHERE job_id=?", (job_id,)).fetchone()
            expected_attempt = self._lease_attempts.get(job_id)
            if (
                expected_attempt is None or lease is None or lease["worker_id"] != worker_id
                or lease["expires_at"] <= current
                or lease["attempt_count"] != expected_attempt
            ):
                self._lease_attempts.pop(job_id, None)
                raise JobConflictError("Worker does not own an active lease for this job")
            if succeeded:
                status, error = "succeeded", None
                if result_json is not None:
                    db.execute(
                        """INSERT INTO job_results(job_id,result_json,completed_at)
                           VALUES(?,?,?) ON CONFLICT(job_id) DO UPDATE SET
                           result_json=excluded.result_json, completed_at=excluded.completed_at""",
                        (job_id, result_json, current),
                    )
            elif lease["attempt_count"] >= max_attempts:
                status, error = "failed", (error_code or "worker_error")[:128]
            else:
                status, error = "queued", (error_code or "worker_error")[:128]
            retry_at = (datetime.fromisoformat(current) + timedelta(seconds=retry_delay_seconds * (2 ** (lease["attempt_count"] - 1)))).isoformat()
            db.execute("UPDATE jobs SET status=?, updated_at=?, error=?, available_at=? WHERE id=?",
                       (status, current, error, retry_at if status == "queued" else current, job_id))
            db.execute("DELETE FROM worker_leases WHERE job_id=?", (job_id,))
        self._lease_attempts.pop(job_id, None)
        return self.jobs.get_job(job_id)

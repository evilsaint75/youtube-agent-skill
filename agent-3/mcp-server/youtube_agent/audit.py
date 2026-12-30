"""SQLite append-only audit events and exact-scope approval records.

This module is a local single-process foundation. It is not a distributed approval
service and must not be treated as a substitute for production identity controls.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from .domain import utc_now, validate_tenant_id


def canonical_scope_hash(scope: dict[str, Any]) -> str:
    """Hash a finite JSON object so approval binds to unambiguous exact parameters."""
    if not isinstance(scope, dict):
        raise TypeError("approval scope must be a JSON object")

    def validate_json_value(value: Any) -> None:
        if value is None or isinstance(value, (str, bool, int)):
            return
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("approval scope must contain only finite JSON values")
            return
        if isinstance(value, list):
            for item in value:
                validate_json_value(item)
            return
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise ValueError("approval scope object keys must be strings")
            for item in value.values():
                validate_json_value(item)
            return
        raise ValueError("approval scope must contain only finite JSON values")

    validate_json_value(scope)
    try:
        encoded = json.dumps(
            scope, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ValueError("approval scope must contain valid finite JSON values") from exc


class AuditApprovalStore:
    """Persist immutable audit events and expiring, exact-scope approval decisions."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialise()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialise(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    id TEXT PRIMARY KEY,
                    occurred_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    job_id TEXT,
                    action TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_audit_channel_time
                    ON audit_events(channel_id, occurred_at);
                CREATE INDEX IF NOT EXISTS idx_audit_job_time
                    ON audit_events(job_id, occurred_at);
                CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                    BEFORE UPDATE ON audit_events BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                    BEFORE DELETE ON audit_events BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END;
                CREATE TABLE IF NOT EXISTS upload_provenance (
                    tenant_id TEXT NOT NULL,
                    account_subject_hash TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    audit_reference TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, account_subject_hash, channel_id, video_id)
                );
                CREATE TRIGGER IF NOT EXISTS upload_provenance_no_update
                    BEFORE UPDATE ON upload_provenance BEGIN
                    SELECT RAISE(ABORT, 'upload provenance is immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS upload_provenance_no_delete
                    BEFORE DELETE ON upload_provenance BEGIN
                    SELECT RAISE(ABORT, 'upload provenance is immutable');
                END;
                CREATE TABLE IF NOT EXISTS approval_requests (
                    id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    scope_json TEXT NOT NULL,
                    scope_hash TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS approval_requests_no_update
                    BEFORE UPDATE ON approval_requests BEGIN
                    SELECT RAISE(ABORT, 'approval requests are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS approval_requests_no_delete
                    BEFORE DELETE ON approval_requests BEGIN
                    SELECT RAISE(ABORT, 'approval requests are append-only');
                END;
                CREATE TABLE IF NOT EXISTS approval_decisions (
                    id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL REFERENCES approval_requests(id),
                    decision TEXT NOT NULL CHECK(decision IN ('approved', 'rejected')),
                    decided_by TEXT NOT NULL,
                    decided_at TEXT NOT NULL,
                    note TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_approval_request_decisions
                    ON approval_decisions(request_id, decided_at);
                CREATE TABLE IF NOT EXISTS approval_consumptions (
                    request_id TEXT PRIMARY KEY REFERENCES approval_requests(id),
                    consumed_at TEXT NOT NULL,
                    consumed_by TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approval_reservations (
                    request_id TEXT PRIMARY KEY REFERENCES approval_requests(id),
                    reservation_id TEXT NOT NULL UNIQUE,
                    reserved_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    reserved_by TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS approval_consumptions_no_update
                    BEFORE UPDATE ON approval_consumptions BEGIN
                    SELECT RAISE(ABORT, 'approval consumptions are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS approval_consumptions_no_delete
                    BEFORE DELETE ON approval_consumptions BEGIN
                    SELECT RAISE(ABORT, 'approval consumptions are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS approval_decisions_no_update
                    BEFORE UPDATE ON approval_decisions BEGIN
                    SELECT RAISE(ABORT, 'approval decisions are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS approval_decisions_no_delete
                    BEFORE DELETE ON approval_decisions BEGIN
                    SELECT RAISE(ABORT, 'approval decisions are append-only');
                END;
            """)
            for table in ("audit_events", "approval_requests"):
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if "tenant_id" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
            db.execute("CREATE INDEX IF NOT EXISTS idx_audit_tenant_channel_time ON audit_events(tenant_id, channel_id, occurred_at)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_approval_tenant_scope ON approval_requests(tenant_id, channel_id, job_id, action, scope_hash)")

    def record_upload_provenance(
        self, *, tenant_id: str, account_subject: str, channel_id: str,
        video_id: str, job_id: str, published_at: str,
        operation_id: str, audit_reference: str,
    ) -> dict[str, Any]:
        """Persist immutable evidence from a verified private upload."""
        tenant_id = validate_tenant_id(tenant_id)
        fields = (account_subject, channel_id, video_id, job_id, operation_id, audit_reference)
        if any(not isinstance(value, str) or not value.strip() for value in fields):
            raise ValueError("all upload provenance fields are required")
        if not isinstance(published_at, str) or not published_at.strip():
            raise ValueError("published_at is required")
        if len(account_subject) > 1024 or len(channel_id) > 128 or len(video_id) > 64:
            raise ValueError("upload provenance identity is invalid")
        try:
            parsed = datetime.fromisoformat(published_at)
        except ValueError:
            raise ValueError("published_at must be an ISO-8601 timestamp") from None
        if parsed.tzinfo is None:
            raise ValueError("published_at must include a timezone")
        subject_hash = hashlib.sha256(account_subject.encode("utf-8")).hexdigest()
        record = {
            "tenant_id": tenant_id, "account_subject_hash": subject_hash,
            "channel_id": channel_id, "video_id": video_id, "job_id": job_id,
            "published_at": published_at, "operation_id": operation_id,
            "audit_reference": audit_reference, "recorded_at": utc_now(),
        }
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            audit = db.execute(
                """SELECT tenant_id, channel_id, job_id, action, outcome, details_json
                   FROM audit_events WHERE id = ?""",
                (audit_reference,),
            ).fetchone()
            if (
                audit is None
                or audit["tenant_id"] != tenant_id
                or audit["channel_id"] != channel_id
                or audit["job_id"] != job_id
                or audit["action"] != "youtube.upload.private_unlisted"
                or audit["outcome"] != "uploaded_verified"
                or json.loads(audit["details_json"]).get("video_id") != video_id
            ):
                raise ValueError("upload provenance must reference its matching verified upload audit event")
            existing = db.execute(
                """SELECT * FROM upload_provenance
                   WHERE tenant_id = ? AND account_subject_hash = ?
                     AND channel_id = ? AND video_id = ?""",
                (tenant_id, subject_hash, channel_id, video_id),
            ).fetchone()
            if existing is not None:
                comparable = ("job_id", "published_at", "operation_id", "audit_reference")
                if any(existing[key] != record[key] for key in comparable):
                    raise ValueError("conflicting upload provenance already exists")
                return {key: existing[key] for key in record}
            db.execute(
                """INSERT INTO upload_provenance
                   (tenant_id, account_subject_hash, channel_id, video_id, job_id,
                    published_at, operation_id, audit_reference, recorded_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                tuple(record[key] for key in (
                    "tenant_id", "account_subject_hash", "channel_id", "video_id",
                    "job_id", "published_at", "operation_id", "audit_reference", "recorded_at"
                )),
            )
        return record

    def get_upload_provenance(
        self, *, tenant_id: str, account_subject: str,
        channel_id: str, video_id: str,
    ) -> dict[str, Any] | None:
        """Return provenance only for the exact tenant, account, channel and video."""
        tenant_id = validate_tenant_id(tenant_id)
        if any(not isinstance(value, str) or not value.strip()
               for value in (account_subject, channel_id, video_id)):
            raise ValueError("account_subject, channel_id and video_id are required")
        subject_hash = hashlib.sha256(account_subject.encode("utf-8")).hexdigest()
        with self._connect() as db:
            row = db.execute(
                """SELECT * FROM upload_provenance
                   WHERE tenant_id = ? AND account_subject_hash = ?
                     AND channel_id = ? AND video_id = ?""",
                (tenant_id, subject_hash, channel_id, video_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def append_event(
        self, *, tenant_id: str, actor: str, channel_id: str, action: str, outcome: str,
        job_id: str | None = None, details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        if any(not isinstance(value, str) or not value.strip() for value in (actor, channel_id, action, outcome)):
            raise ValueError("actor, channel_id, action and outcome are required strings")
        if job_id is not None and (not isinstance(job_id, str) or not job_id.strip()):
            raise ValueError("job_id must be a non-empty string when provided")
        if details is not None:
            if not isinstance(details, dict):
                raise ValueError("details must be a JSON object")
            canonical_scope_hash(details)
        event = {
            "id": str(uuid4()), "occurred_at": utc_now(), "actor": actor,
            "tenant_id": tenant_id, "channel_id": channel_id, "job_id": job_id, "action": action,
            "outcome": outcome, "details": details if details is not None else {},
        }
        with self._connect() as db:
            db.execute(
                """INSERT INTO audit_events
                   (id, occurred_at, actor, channel_id, job_id, action, outcome, details_json, tenant_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (event["id"], event["occurred_at"], actor, channel_id, job_id,
                 action, outcome, json.dumps(event["details"], sort_keys=True, allow_nan=False), tenant_id),
            )
        return event

    def list_events(
        self, *, tenant_id: str, channel_id: str, job_id: str | None = None, limit: int = 100,
    ) -> list[dict[str, Any]]:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(channel_id, str) or not channel_id.strip():
            raise ValueError("channel_id is required")
        if job_id is not None and (not isinstance(job_id, str) or not job_id.strip()):
            raise ValueError("job_id must be a non-empty string when provided")
        if (
            not isinstance(limit, int) or isinstance(limit, bool)
            or not 1 <= limit <= 1000
        ):
            raise ValueError("limit must be an integer between 1 and 1000")
        query = "SELECT * FROM audit_events WHERE tenant_id = ? AND channel_id = ?"
        args: list[Any] = [tenant_id, channel_id]
        if job_id is not None:
            query += " AND job_id = ?"
            args.append(job_id)
        query += " ORDER BY occurred_at DESC, rowid DESC LIMIT ?"
        args.append(limit)
        with self._connect() as db:
            rows = db.execute(query, args).fetchall()
        return [{
            "id": row["id"], "occurred_at": row["occurred_at"], "actor": row["actor"],
            "channel_id": row["channel_id"], "job_id": row["job_id"],
            "action": row["action"], "outcome": row["outcome"],
            "details": json.loads(row["details_json"]),
        } for row in rows]

    def request_approval(
        self, *, tenant_id: str, channel_id: str, job_id: str, action: str, scope: dict[str, Any],
        requested_by: str, ttl_seconds: int = 900,
    ) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        fields = (channel_id, job_id, action, requested_by)
        if any(not isinstance(value, str) or not value.strip() for value in fields):
            raise ValueError("channel_id, job_id, action and requested_by are required strings")
        if (
            not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool)
            or not 1 <= ttl_seconds <= 86400
        ):
            raise ValueError("ttl_seconds must be an integer between 1 and 86400")
        now = datetime.now(UTC)
        request = {
            "id": str(uuid4()), "tenant_id": tenant_id, "channel_id": channel_id, "job_id": job_id,
            "action": action, "scope": scope, "scope_hash": canonical_scope_hash(scope),
            "requested_by": requested_by, "requested_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=ttl_seconds)).isoformat(),
        }
        with self._connect() as db:
            db.execute(
                """INSERT INTO approval_requests
                   (id, channel_id, job_id, action, scope_json, scope_hash,
                    requested_by, requested_at, expires_at, tenant_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (request["id"], channel_id, job_id, action,
                 json.dumps(scope, sort_keys=True), request["scope_hash"],
                 requested_by, request["requested_at"], request["expires_at"], tenant_id),
            )
        self.append_event(
            tenant_id=tenant_id, actor=requested_by, channel_id=channel_id, job_id=job_id,
            action="approval.request", outcome="pending",
            details={"request_id": request["id"], "scope_hash": request["scope_hash"]},
        )
        return request

    def decide_approval(
        self, request_id: str, *, tenant_id: str, decision: str, decided_by: str, note: str = "",
    ) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(decision, str) or decision not in {"approved", "rejected"}:
            raise ValueError("decision must be approved or rejected")
        if not isinstance(decided_by, str) or not decided_by.strip():
            raise ValueError("decided_by is required")
        if not isinstance(note, str):
            raise TypeError("note must be a string")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            request = db.execute(
                "SELECT * FROM approval_requests WHERE id = ? AND tenant_id = ?", (request_id, tenant_id)
            ).fetchone()
            if request is None:
                raise KeyError(request_id)
            if datetime.fromisoformat(request["expires_at"]) <= datetime.now(UTC):
                raise ValueError("approval request has expired")
            latest = db.execute(
                """SELECT decision FROM approval_decisions WHERE request_id = ?
                   ORDER BY decided_at DESC, rowid DESC LIMIT 1""", (request_id,)
            ).fetchone()
            if latest is not None:
                raise ValueError("approval request already has a decision")
            result = {
                "id": str(uuid4()), "request_id": request_id, "decision": decision,
                "decided_by": decided_by, "decided_at": utc_now(), "note": note,
            }
            db.execute(
                """INSERT INTO approval_decisions
                   (id, request_id, decision, decided_by, decided_at, note)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (result["id"], request_id, decision, decided_by, result["decided_at"], note),
            )
        self.append_event(
            tenant_id=tenant_id, actor=decided_by, channel_id=request["channel_id"], job_id=request["job_id"],
            action="approval.decision", outcome=decision,
            details={"request_id": request_id, "scope_hash": request["scope_hash"], "note": note},
        )
        return result

    def claim_exact_approval(
        self, *, tenant_id: str, channel_id: str, job_id: str, action: str, scope: dict[str, Any],
        consumed_by: str,
    ) -> bool:
        """Atomically consume the newest approved exact-scope request once.

        Resumable retries use their already-persisted OS-vault session instead
        of claiming approval again. A fresh upload needs a fresh approval.
        """
        tenant_id = validate_tenant_id(tenant_id)
        if any(not isinstance(value, str) or not value.strip() for value in (channel_id, job_id, action)):
            raise ValueError("channel_id, job_id and action are required strings")
        if not isinstance(consumed_by, str) or not consumed_by.strip():
            raise ValueError("consumed_by is required")
        digest = canonical_scope_hash(scope)
        now = utc_now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT r.id FROM approval_requests r
                   JOIN approval_decisions d ON d.request_id = r.id
                   WHERE r.tenant_id = ? AND r.channel_id = ? AND r.job_id = ? AND r.action = ?
                     AND r.scope_hash = ? AND r.expires_at > ?
                     AND d.decision = 'approved'
                     AND d.id = (
                       SELECT d2.id FROM approval_decisions d2
                       WHERE d2.request_id = r.id
                       ORDER BY d2.decided_at DESC, d2.rowid DESC LIMIT 1
                     )
                   ORDER BY r.requested_at DESC, r.rowid DESC LIMIT 1""",
                (tenant_id, channel_id, job_id, action, digest, now),
            ).fetchone()
            if row is None:
                return False
            try:
                db.execute(
                    "INSERT INTO approval_consumptions (request_id, consumed_at, consumed_by) VALUES (?, ?, ?)",
                    (row["id"], now, consumed_by),
                )
            except sqlite3.IntegrityError:
                return False
        self.append_event(
            tenant_id=tenant_id, actor=consumed_by, channel_id=channel_id, job_id=job_id,
            action="approval.consumed", outcome="consumed",
            details={"request_id": row["id"], "scope_hash": digest},
        )
        return True

    def reserve_exact_approval(
        self, *, tenant_id: str, channel_id: str, job_id: str, action: str,
        scope: dict[str, Any], reserved_by: str, lease_seconds: int = 900,
    ) -> str | None:
        """Reserve an exact approval while its resumable session is persisted.

        The lease prevents concurrent callers from persisting competing sessions.
        Expired reservations can be reclaimed after a process crash.
        """
        tenant_id = validate_tenant_id(tenant_id)
        if any(not isinstance(value, str) or not value.strip() for value in (channel_id, job_id, action)):
            raise ValueError("channel_id, job_id and action are required strings")
        if not isinstance(reserved_by, str) or not reserved_by.strip():
            raise ValueError("reserved_by is required")
        if (
            not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool)
            or not 1 <= lease_seconds <= 3600
        ):
            raise ValueError("lease_seconds must be an integer between 1 and 3600")
        digest = canonical_scope_hash(scope)
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat()
        expires = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        reservation_id = str(uuid4())
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM approval_reservations WHERE expires_at <= ?", (now,))
            row = db.execute(
                """SELECT r.id FROM approval_requests r
                   JOIN approval_decisions d ON d.request_id = r.id
                   WHERE r.tenant_id = ? AND r.channel_id = ? AND r.job_id = ?
                     AND r.action = ? AND r.scope_hash = ? AND r.expires_at > ?
                     AND d.decision = 'approved'
                     AND d.id = (SELECT d2.id FROM approval_decisions d2
                       WHERE d2.request_id = r.id
                       ORDER BY d2.decided_at DESC, d2.rowid DESC LIMIT 1)
                     AND NOT EXISTS (SELECT 1 FROM approval_consumptions c WHERE c.request_id = r.id)
                     AND NOT EXISTS (SELECT 1 FROM approval_reservations p WHERE p.request_id = r.id)
                   ORDER BY r.requested_at DESC, r.rowid DESC LIMIT 1""",
                (tenant_id, channel_id, job_id, action, digest, now),
            ).fetchone()
            if row is None:
                return None
            db.execute(
                """INSERT INTO approval_reservations
                   (request_id, reservation_id, reserved_at, expires_at, reserved_by)
                   VALUES (?, ?, ?, ?, ?)""",
                (row["id"], reservation_id, now, expires, reserved_by),
            )
        return reservation_id

    def finalize_approval_reservation(self, reservation_id: str, *, consumed_by: str) -> bool:
        """Atomically turn a live reservation into an immutable consumption."""
        if (
            not isinstance(reservation_id, str) or not reservation_id.strip()
            or not isinstance(consumed_by, str) or not consumed_by.strip()
        ):
            raise ValueError("reservation_id and consumed_by are required strings")
        now = utc_now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT r.request_id, q.tenant_id, q.channel_id, q.job_id, q.scope_hash
                   FROM approval_reservations r JOIN approval_requests q ON q.id = r.request_id
                   WHERE r.reservation_id = ? AND r.expires_at > ? AND q.expires_at > ?""",
                (reservation_id, now, now),
            ).fetchone()
            if row is None:
                return False
            db.execute(
                "INSERT INTO approval_consumptions (request_id, consumed_at, consumed_by) VALUES (?, ?, ?)",
                (row["request_id"], now, consumed_by),
            )
            db.execute("DELETE FROM approval_reservations WHERE reservation_id = ?", (reservation_id,))
        self.append_event(
            tenant_id=row["tenant_id"], actor=consumed_by, channel_id=row["channel_id"],
            job_id=row["job_id"], action="approval.consumed", outcome="consumed",
            details={"request_id": row["request_id"], "scope_hash": row["scope_hash"]},
        )
        return True

    def release_approval_reservation(self, reservation_id: str) -> bool:
        """Release a failed persistence attempt so the approval remains retryable."""
        if not isinstance(reservation_id, str) or not reservation_id.strip():
            raise ValueError("reservation_id is required")
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM approval_reservations WHERE reservation_id = ?", (reservation_id,)
            )
            return cursor.rowcount == 1
    def has_exact_approval(
        self, *, tenant_id: str, channel_id: str, job_id: str, action: str, scope: dict[str, Any],
    ) -> bool:
        tenant_id = validate_tenant_id(tenant_id)
        if any(not isinstance(value, str) or not value.strip() for value in (channel_id, job_id, action)):
            raise ValueError("channel_id, job_id and action are required strings")
        digest = canonical_scope_hash(scope)
        with self._connect() as db:
            row = db.execute(
                """SELECT r.id FROM approval_requests r
                   JOIN approval_decisions d ON d.request_id = r.id
                   WHERE r.tenant_id = ? AND r.channel_id = ? AND r.job_id = ? AND r.action = ?
                     AND r.scope_hash = ? AND r.expires_at > ?
                     AND d.decision = 'approved'
                     AND d.id = (
                       SELECT d2.id FROM approval_decisions d2
                       WHERE d2.request_id = r.id
                       ORDER BY d2.decided_at DESC, d2.rowid DESC LIMIT 1
                     )
                   LIMIT 1""",
                (tenant_id, channel_id, job_id, action, digest, utc_now()),
            ).fetchone()
        return row is not None

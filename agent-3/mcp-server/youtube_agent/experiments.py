"""Local SQLite experiment registry with append-only outcome history."""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .domain import validate_tenant_id


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class ExperimentRegistry:
    """Channel-scoped local experiment records; descriptive, not causal inference."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS experiments (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, title TEXT NOT NULL,
                hypothesis TEXT NOT NULL, change_description TEXT NOT NULL,
                success_metric TEXT NOT NULL, baseline_json TEXT NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(experiments)")}
            if "tenant_id" not in columns:
                db.execute("ALTER TABLE experiments ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
            db.execute("CREATE INDEX IF NOT EXISTS idx_experiments_tenant_channel_created ON experiments(tenant_id, channel_id, created_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS experiment_events (
                id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(id),
                event_type TEXT NOT NULL, note TEXT NOT NULL, metrics_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_experiment_events_exp ON experiment_events(experiment_id, created_at)")

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def create(self, *, tenant_id: str, channel_id: str, title: str, hypothesis: str,
               change_description: str, success_metric: str,
               baseline: dict[str, Any] | None = None) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        fields = (tenant_id, channel_id, title, hypothesis, change_description, success_metric)
        if any(not isinstance(x, str) or not x.strip() for x in fields):
            raise ValueError("channel_id, title, hypothesis, change_description and success_metric are required")
        if baseline is not None and not isinstance(baseline, dict):
            raise ValueError("baseline must be an object")
        now, experiment_id = _now(), str(uuid.uuid4())
        with self._connect() as db:
            db.execute("""INSERT INTO experiments
                (id, tenant_id, channel_id, title, hypothesis, change_description,
                 success_metric, baseline_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?)""",
                (experiment_id, tenant_id, channel_id, title, hypothesis, change_description,
                 success_metric, json.dumps(baseline or {}, sort_keys=True), now, now))
            db.execute("INSERT INTO experiment_events VALUES (?, ?, 'created', ?, '{}', ?)",
                       (str(uuid.uuid4()), experiment_id, "Experiment registered", now))
            return self.get(experiment_id, tenant_id=tenant_id, db=db)

    def add_note(self, experiment_id: str, *, tenant_id: str, note: str,
                 metrics: dict[str, Any] | None = None,
                 status: str | None = None) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(note, str) or not note.strip():
            raise ValueError("note is required")
        if metrics is not None and not isinstance(metrics, dict):
            raise ValueError("metrics must be an object")
        if status is not None and status not in {"planned", "running", "completed", "cancelled"}:
            raise ValueError("status must be planned, running, completed or cancelled")
        with self._connect() as db:
            row = db.execute("SELECT id FROM experiments WHERE id=? AND tenant_id=?", (experiment_id, tenant_id)).fetchone()
            if row is None:
                raise KeyError(experiment_id)
            now = _now()
            if status is not None:
                db.execute("UPDATE experiments SET status=?, updated_at=? WHERE id=? AND tenant_id=?",
                           (status, now, experiment_id, tenant_id))
            else:
                db.execute("UPDATE experiments SET updated_at=? WHERE id=? AND tenant_id=?", (now, experiment_id, tenant_id))
            db.execute("INSERT INTO experiment_events VALUES (?, ?, 'note', ?, ?, ?)",
                       (str(uuid.uuid4()), experiment_id, note, json.dumps(metrics or {}, sort_keys=True), now))
            return self.get(experiment_id, tenant_id=tenant_id, db=db)

    def get(self, experiment_id: str, *, tenant_id: str, db=None) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        if db is None:
            with self._connect() as connection:
                return self.get(experiment_id, tenant_id=tenant_id, db=connection)
        row = db.execute(
            "SELECT * FROM experiments WHERE id=? AND tenant_id=?", (experiment_id, tenant_id)
        ).fetchone()
        if row is None:
            raise KeyError(experiment_id)
        result = dict(row)
        result["baseline"] = json.loads(result.pop("baseline_json"))
        result["events"] = []
        for event in db.execute("SELECT * FROM experiment_events WHERE experiment_id=? ORDER BY created_at, rowid", (experiment_id,)):
            item = dict(event)
            item["metrics"] = json.loads(item.pop("metrics_json"))
            result["events"].append(item)
        return result

    def list(self, tenant_id: str, channel_id: str, limit: int = 50) -> list[dict[str, Any]]:
        tenant_id = validate_tenant_id(tenant_id)
        if not isinstance(channel_id, str) or not channel_id.strip():
            raise ValueError("channel_id is required")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with self._connect() as db:
            ids = db.execute(
                "SELECT id FROM experiments WHERE tenant_id=? AND channel_id=? ORDER BY created_at DESC LIMIT ?",
                (tenant_id, channel_id, limit),
            ).fetchall()
            return [self.get(row["id"], tenant_id=tenant_id, db=db) for row in ids]

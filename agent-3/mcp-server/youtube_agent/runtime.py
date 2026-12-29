"""Executable local job dispatch for explicitly allow-listed, reversible work."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .local_providers import DEFAULT_LOCAL_MODEL, OllamaLocalTextProvider
from .worker import WorkerLeaseStore

JobHandler = Callable[[dict[str, Any]], dict[str, Any]]


def draft_script_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Draft a script with the configured local Ollama model; never uses cloud fallback."""
    required = ("topic", "audience")
    if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in required):
        raise ValueError("draft_script jobs require non-empty topic and audience")
    minutes = payload.get("target_minutes", 5)
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 60:
        raise ValueError("target_minutes must be an integer from 1 to 60")
    style = payload.get("style", "documentary")
    source_notes = payload.get("source_notes", "")
    model = payload.get("model", DEFAULT_LOCAL_MODEL)
    if not isinstance(style, str) or not isinstance(source_notes, str) or not isinstance(model, str):
        raise ValueError("style, source_notes and model must be strings")
    script = OllamaLocalTextProvider(model).draft_video_script(
        topic=payload["topic"], audience=payload["audience"],
        source_notes=source_notes, target_minutes=minutes, style=style,
    )
    return {
        "script": script,
        "provider": "ollama-local",
        "model": model,
        "incremental_cost": 0,
        "fact_check_required": True,
    }


class LocalJobRuntime:
    """Claim, execute and persist one allow-listed local job at a time.

    Handlers are injected explicitly. Unknown job kinds never execute. This
    runtime intentionally has no upload, publication, scheduling or deletion
    handlers; public side effects remain outside autonomous dispatch.
    """

    def __init__(
        self,
        database: str | Path,
        worker_id: str,
        handlers: Mapping[str, JobHandler] | None = None,
        *,
        lease_seconds: int = 3600,
        max_attempts: int = 3,
        retry_delay_seconds: int = 30,
    ) -> None:
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise ValueError("worker_id is required")
        if not 1 <= lease_seconds <= 86400:
            raise ValueError("lease_seconds must be between 1 and 86400")
        if not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        if not 0 <= retry_delay_seconds <= 86400:
            raise ValueError("retry_delay_seconds must be between 0 and 86400")
        self.database = str(database)
        self.worker_id = worker_id
        self.leases = WorkerLeaseStore(database)
        self.handlers = dict(handlers or {"draft_script": draft_script_job})
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        with sqlite3.connect(self.database) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS job_results (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id),
                    result_json TEXT NOT NULL,
                    completed_at TEXT NOT NULL
                )"""
            )

    def get_result(self, job_id: str) -> dict[str, Any] | None:
        """Return a persisted successful result, if present."""
        with sqlite3.connect(self.database) as db:
            row = db.execute(
                "SELECT result_json FROM job_results WHERE job_id=?", (job_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def run_once(self) -> dict[str, Any] | None:
        """Execute the next available job and return a safe status summary."""
        job = self.leases.claim_next(
            self.worker_id, lease_seconds=self.lease_seconds,
            max_attempts=self.max_attempts,
        )
        if job is None:
            return None
        handler = self.handlers.get(job.kind)
        if handler is None:
            finished = self.leases.finish(
                job.id, self.worker_id, succeeded=False,
                error_code="unsupported_job_kind", max_attempts=self.max_attempts,
            )
            return {"job_id": job.id, "status": finished.status.value,
                    "error": "unsupported_job_kind"}
        try:
            result = handler(dict(job.payload))
            if not isinstance(result, dict):
                raise TypeError("job handler must return a JSON object")
            encoded = json.dumps(result, sort_keys=True, ensure_ascii=False, allow_nan=False)
            with sqlite3.connect(self.database, timeout=10) as db:
                db.execute(
                    """INSERT INTO job_results(job_id,result_json,completed_at)
                       VALUES(?,?,datetime('now'))
                       ON CONFLICT(job_id) DO UPDATE SET
                       result_json=excluded.result_json, completed_at=excluded.completed_at""",
                    (job.id, encoded),
                )
            finished = self.leases.finish(
                job.id, self.worker_id, succeeded=True, max_attempts=self.max_attempts,
            )
            return {"job_id": job.id, "status": finished.status.value,
                    "result": json.loads(encoded)}
        except Exception as exc:
            # Do not persist provider exception text, which may contain prompts,
            # local paths or other sensitive operator data.
            error_code = f"handler_{type(exc).__name__}".lower()[:128]
            finished = self.leases.finish(
                job.id, self.worker_id, succeeded=False, error_code=error_code,
                max_attempts=self.max_attempts,
                retry_delay_seconds=self.retry_delay_seconds,
            )
            return {"job_id": job.id, "status": finished.status.value,
                    "error": error_code}

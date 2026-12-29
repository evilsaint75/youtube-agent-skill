"""Executable local job dispatch for explicitly allow-listed, reversible work."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path
from threading import Event, Thread
from typing import Any

from .audit import AuditApprovalStore, canonical_scope_hash
from .comfyui_local import generate_manifest_scene_images
from .local_media import DEFAULT_WHISPER_MODEL, inspect_video, transcribe_audio
from .local_providers import DEFAULT_LOCAL_MODEL, LocalNarrator, OllamaLocalTextProvider
from .scene_planner import write_scene_plan
from .store import JobConflictError
from .video_pipeline import render_project
from .worker import WorkerLeaseStore

JobHandler = Callable[[dict[str, Any]], dict[str, Any]]


def draft_script_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Draft a script with the configured local Ollama model; never uses cloud fallback."""
    required = ("topic", "audience")
    if any(not isinstance(payload.get(key), str) for key in required):
        raise TypeError("draft_script topic and audience must be strings")
    if any(not payload[key].strip() for key in required):
        raise ValueError("draft_script topic and audience must not be empty")
    minutes = payload.get("target_minutes", 5)
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 60:
        raise ValueError("target_minutes must be an integer from 1 to 60")
    style = payload.get("style", "documentary")
    source_notes = payload.get("source_notes", "")
    model = payload.get("model", DEFAULT_LOCAL_MODEL)
    if not isinstance(style, str) or not isinstance(source_notes, str) or not isinstance(model, str):
        raise TypeError("style, source_notes and model must be strings")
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


def plan_scenes_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Write a deterministic scene-plan manifest from a supplied script."""
    script, output_path = payload.get("script"), payload.get("output_path")
    if not isinstance(script, str) or not isinstance(output_path, str):
        raise TypeError("plan_scenes script and output_path must be strings")
    if not script.strip() or not output_path.strip():
        raise ValueError("plan_scenes script and output_path must not be empty")
    options = {
        key: payload[key] for key in (
            "title", "aspect_ratio", "target_scene_seconds", "words_per_minute",
            "format_preset", "channel_style",
        ) if key in payload
    }
    return write_scene_plan(script, output_path, **options)


def synthesize_narration_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Create offline narration using the operating system speech engine."""
    text, output_path = payload.get("text"), payload.get("output_path")
    if not isinstance(text, str) or not isinstance(output_path, str):
        raise TypeError("synthesize_narration text and output_path must be strings")
    if not text.strip() or not output_path.strip():
        raise ValueError("synthesize_narration text and output_path must not be empty")
    voice, speed = payload.get("voice", "auto"), payload.get("speed", 175)
    if not isinstance(voice, str) or isinstance(speed, bool) or not isinstance(speed, int):
        raise TypeError("voice must be a string and speed must be an integer")
    return LocalNarrator().synthesize(text, output_path, voice=voice, speed=speed)


def transcribe_audio_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Create local SRT subtitles with an already-installed Whisper model."""
    audio_path, output_path = payload.get("audio_path"), payload.get("output_srt_path")
    if not isinstance(audio_path, str) or not isinstance(output_path, str):
        raise TypeError("transcribe_audio paths must be strings")
    if not audio_path.strip() or not output_path.strip():
        raise ValueError("transcribe_audio paths must not be empty")
    model_path = payload.get("model_path", str(DEFAULT_WHISPER_MODEL))
    language = payload.get("language", "en")
    if not isinstance(model_path, str) or not isinstance(language, str):
        raise TypeError("model_path and language must be strings")
    return transcribe_audio(audio_path, output_path, model_path, language)


def render_video_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Render and technically inspect a local manifest; no upload or publication."""
    project_path, output_path = payload.get("project_path"), payload.get("output_path")
    if not isinstance(project_path, str) or not isinstance(output_path, str):
        raise TypeError("render_video paths must be strings")
    if not project_path.strip() or not output_path.strip():
        raise ValueError("render_video paths must not be empty")
    return render_project(project_path, output_path)


def generate_scene_images_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Generate scene stills using the local ComfyUI service only."""
    project_path = payload.get("project_path")
    if not isinstance(project_path, str) or not project_path.strip():
        raise TypeError("generate_local_scene_images project_path must be a non-empty string")
    options = {key: payload[key] for key in ("scene_indices", "checkpoint", "width", "height", "steps", "cfg", "timeout_seconds_per_scene", "skip_existing") if key in payload}
    result = generate_manifest_scene_images(project_path=project_path, **options)
    if result.get("status") != "completed":
        raise RuntimeError("Local scene image generation failed")
    return result


def inspect_video_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Run local technical media QA on a supplied video."""
    video_path = payload.get("video_path")
    if not isinstance(video_path, str):
        raise TypeError("inspect_video video_path must be a string")
    if not video_path.strip():
        raise ValueError("inspect_video video_path must not be empty")
    subtitle_path = payload.get("subtitle_path")
    if subtitle_path is not None and not isinstance(subtitle_path, str):
        raise TypeError("subtitle_path must be a string")
    return inspect_video(video_path, subtitle_path=subtitle_path or None)


DEFAULT_HANDLERS: dict[str, JobHandler] = {
    "draft_script": draft_script_job,
    "plan_scenes": plan_scenes_job,
    "generate_local_scene_images": generate_scene_images_job,
    "generate_local_narration": synthesize_narration_job,
    "transcribe_local_audio": transcribe_audio_job,
    "render_local_video": render_video_job,
    "inspect_local_video": inspect_video_job,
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
        max_result_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise ValueError("worker_id is required")
        if (
            not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool)
            or not 1 <= lease_seconds <= 86400
        ):
            raise ValueError("lease_seconds must be an integer between 1 and 86400")
        if (
            not isinstance(max_attempts, int) or isinstance(max_attempts, bool)
            or not 1 <= max_attempts <= 20
        ):
            raise ValueError("max_attempts must be an integer between 1 and 20")
        if (
            not isinstance(retry_delay_seconds, int) or isinstance(retry_delay_seconds, bool)
            or not 0 <= retry_delay_seconds <= 86400
        ):
            raise ValueError("retry_delay_seconds must be an integer between 0 and 86400")
        if (
            not isinstance(max_result_bytes, int) or isinstance(max_result_bytes, bool)
            or not 1024 <= max_result_bytes <= 50 * 1024 * 1024
        ):
            raise ValueError("max_result_bytes must be between 1024 and 52428800")
        self.database = str(database)
        self.worker_id = worker_id
        self.leases = WorkerLeaseStore(database)
        self.audit = AuditApprovalStore(database)
        self.handlers = dict(DEFAULT_HANDLERS if handlers is None else handlers)
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        self.max_result_bytes = max_result_bytes
        with sqlite3.connect(self.database) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS job_results (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id),
                    result_json TEXT NOT NULL,
                    completed_at TEXT NOT NULL
                )"""
            )

    def _record_job_event(
        self, job: Any, *, outcome: str, details: dict[str, Any]
    ) -> bool:
        """Append a payload-free worker event; report audit failure without hiding job state."""
        try:
            self.audit.append_event(
                tenant_id=job.tenant_id,
                actor=f"worker:{self.worker_id}",
                channel_id=job.channel_id,
                job_id=job.id,
                action="worker_job_attempt",
                outcome=outcome,
                details={"job_kind": job.kind, "worker_id": self.worker_id, **details},
            )
            return True
        except (OSError, sqlite3.Error, ValueError):
            return False

    def _heartbeat_lease(self, job_id: str, stop: Event) -> None:
        """Renew a running job lease while its local handler is executing."""
        interval = max(0.1, self.lease_seconds / 3)
        while not stop.wait(interval):
            try:
                if not self.leases.heartbeat(
                    job_id, self.worker_id, lease_seconds=self.lease_seconds
                ):
                    return
            except sqlite3.Error:
                # Completion remains fenced by finish(); a failed heartbeat
                # must never be treated as permission to commit a result.
                return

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
                error_code="unsupported_job_kind", max_attempts=1,
            )
            audited = self._record_job_event(
                job, outcome=finished.status.value,
                details={"error_code": "unsupported_job_kind"},
            )
            return {"job_id": job.id, "status": finished.status.value,
                    "error": "unsupported_job_kind", "audit_recorded": audited}
        heartbeat_stop = Event()
        heartbeat = Thread(
            target=self._heartbeat_lease, args=(job.id, heartbeat_stop),
            name=f"lease-heartbeat-{job.id[:8]}", daemon=True,
        )
        heartbeat.start()
        try:
            result = handler(dict(job.payload))
            if not isinstance(result, dict):
                raise TypeError("job handler must return a JSON object")
            canonical_scope_hash(result)
            encoded = json.dumps(result, sort_keys=True, ensure_ascii=False, allow_nan=False)
            if len(encoded.encode("utf-8")) > self.max_result_bytes:
                raise ValueError("job result exceeds configured persistence limit")
        except Exception as exc:  # noqa: BLE001 - worker boundary sanitizes provider and filesystem failures
            # Do not persist provider exception text, which may contain prompts,
            # local paths or other sensitive operator data.
            error_code = f"handler_{type(exc).__name__}".lower()[:128]
            try:
                finished = self.leases.finish(
                    job.id, self.worker_id, succeeded=False, error_code=error_code,
                    max_attempts=self.max_attempts,
                    retry_delay_seconds=self.retry_delay_seconds,
                )
            except JobConflictError:
                self._record_job_event(
                    job, outcome="lease_lost",
                    details={"error_code": "worker_lease_conflict"},
                )
                raise
            audited = self._record_job_event(
                job, outcome=finished.status.value, details={"error_code": error_code},
            )
            return {"job_id": job.id, "status": finished.status.value,
                    "error": error_code, "audit_recorded": audited}
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=1)
        try:
            finished = self.leases.finish(
                job.id, self.worker_id, succeeded=True, max_attempts=self.max_attempts,
                result_json=encoded,
            )
        except JobConflictError:
            self._record_job_event(
                job, outcome="lease_lost",
                details={"error_code": "worker_lease_conflict"},
            )
            raise
        audited = self._record_job_event(
            job, outcome=finished.status.value,
            details={"result_persisted": True},
        )
        return {"job_id": job.id, "status": finished.status.value,
                "result": json.loads(encoded), "audit_recorded": audited}

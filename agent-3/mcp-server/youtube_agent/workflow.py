"""Persistent, approval-gated local production workflow coordination."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from .asset_reviews import AssetReviewStore
from .domain import utc_now, validate_tenant_id
from .runtime import LocalJobRuntime
from .store import JobStore


class LocalWorkflowController:
    """Coordinate local production stages while preserving operator review gates."""

    def __init__(self, database: str | Path, tenant_id: str = "default") -> None:
        self.database = str(database)
        self.tenant_id = validate_tenant_id(tenant_id)
        self.jobs = JobStore(database)
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS production_workflows (
                    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, channel_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL, state TEXT NOT NULL, config_json TEXT NOT NULL,
                    draft_job_id TEXT NOT NULL, scene_job_id TEXT, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(tenant_id, channel_id, idempotency_key)
                )"""
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_workflows_state "
                "ON production_workflows(tenant_id,state,updated_at)"
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS workflow_reviews (
                    id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, stage TEXT NOT NULL,
                    reviewer TEXT NOT NULL, rationale TEXT NOT NULL, created_at TEXT NOT NULL,
                    UNIQUE(workflow_id,stage)
                )"""
            )

    def _row(self, workflow_id: str) -> sqlite3.Row | None:
        with sqlite3.connect(self.database, timeout=10) as db:
            db.row_factory = sqlite3.Row
            return db.execute(
                "SELECT * FROM production_workflows WHERE id=? AND tenant_id=?",
                (workflow_id, self.tenant_id),
            ).fetchone()

    def _save(self, workflow_id: str, state: str, config: dict[str, Any]) -> None:
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                "UPDATE production_workflows SET state=?,config_json=?,updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (state, json.dumps(config, sort_keys=True), utc_now(),
                 workflow_id, self.tenant_id),
            )

    def _queue(
        self, workflow_id: str, channel_id: str, kind: str,
        payload: dict[str, Any], config_key: str,
    ) -> dict[str, Any]:
        """Create/recover one stage job idempotently and persist its identifier."""
        row = self._row(workflow_id)
        if row is None:
            raise KeyError(workflow_id)
        config = json.loads(row["config_json"])
        job_id = config.get(config_key)
        if not job_id:
            job = self.jobs.create_job(
                channel_id=channel_id, kind=kind, payload=payload,
                idempotency_key=f"workflow:{workflow_id}:{config_key}",
                tenant_id=self.tenant_id,
            )
            job_id = job.id
            config[config_key] = job_id
            self._save(workflow_id, config_key.removesuffix("_job_id"), config)
        job = self.jobs.get_job(job_id, tenant_id=self.tenant_id)
        if job is None:
            raise RuntimeError("Workflow stage job is missing")
        return job.to_dict()

    def create(
        self, *, channel_id: str, topic: str, audience: str, output_path: str,
        idempotency_key: str, intended_use: str, title: str = "", style: str = "documentary",
        target_minutes: int = 5, aspect_ratio: str = "16:9",
        narration_output_path: str = "", subtitle_output_path: str = "",
        video_output_path: str = "", generate_images: bool = False,
        editorial_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Queue local script drafting and persist the workflow record."""
        required = (channel_id, topic, audience, output_path, idempotency_key, intended_use, style, aspect_ratio)
        if any(not isinstance(v, str) or not v.strip() for v in required):
            raise ValueError("channel, topic, audience, output_path, idempotency_key, style and aspect_ratio are required")
        if intended_use not in {"monetized_youtube", "noncommercial_youtube"}:
            raise ValueError("intended_use must be monetized_youtube or noncommercial_youtube")
        if not isinstance(generate_images, bool):
            raise TypeError("generate_images must be a boolean")
        if editorial_context is not None:
            if not isinstance(editorial_context, dict):
                raise TypeError("editorial_context must be an object")
            if len(json.dumps(editorial_context, ensure_ascii=False)) > 16384:
                raise ValueError("editorial_context exceeds the 16 KiB limit")
        if isinstance(target_minutes, bool) or not isinstance(target_minutes, int) or not 1 <= target_minutes <= 60:
            raise ValueError("target_minutes must be an integer from 1 to 60")
        manifest = Path(output_path).expanduser().resolve()
        config = {
            "topic": topic, "audience": audience, "output_path": str(manifest), "intended_use": intended_use, "generate_images": generate_images,
            "editorial_context": editorial_context or {},
            "title": title or topic, "style": style, "target_minutes": target_minutes,
            "aspect_ratio": aspect_ratio,
            "narration_output_path": narration_output_path or str(manifest.with_name(manifest.stem + "_narration.wav")),
            "subtitle_output_path": subtitle_output_path or str(manifest.with_suffix(".srt")),
            "video_output_path": video_output_path or str(manifest.with_suffix(".mp4")),
        }
        for key in ("narration_output_path", "subtitle_output_path"):
            media_path = Path(config[key]).expanduser().resolve()
            if not media_path.is_relative_to(manifest.parent):
                raise ValueError(f"{key} must be inside the project directory")
            config[key] = str(media_path)
        with sqlite3.connect(self.database, timeout=10) as db:
            row = db.execute(
                "SELECT id FROM production_workflows WHERE tenant_id=? AND channel_id=? AND idempotency_key=?",
                (self.tenant_id, channel_id, idempotency_key),
            ).fetchone()
        if row:
            return self.get(row[0])  # type: ignore[return-value]
        draft = self.jobs.create_job(
            channel_id=channel_id, kind="draft_script",
            payload={"topic": topic, "audience": audience, "style": style, "target_minutes": target_minutes},
            idempotency_key=f"workflow:{idempotency_key}:draft", tenant_id=self.tenant_id,
        )
        workflow_id, now = str(uuid4()), utc_now()
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                """INSERT OR IGNORE INTO production_workflows
                   (id,tenant_id,channel_id,idempotency_key,state,config_json,draft_job_id,
                    scene_job_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (workflow_id, self.tenant_id, channel_id, idempotency_key,
                 "drafting_script", json.dumps(config, sort_keys=True), draft.id, None, now, now),
            )
            row = db.execute(
                "SELECT id FROM production_workflows WHERE tenant_id=? AND channel_id=? AND idempotency_key=?",
                (self.tenant_id, channel_id, idempotency_key),
            ).fetchone()
        return self.get(row[0])  # type: ignore[index,return-value]

    def get(self, workflow_id: str) -> dict[str, Any] | None:
        row = self._row(workflow_id)
        if row is None:
            return None
        config = json.loads(row["config_json"])
        def job_for(key: str) -> dict[str, Any] | None:
            job_id = config.get(key)
            job = self.jobs.get_job(job_id, tenant_id=self.tenant_id) if job_id else None
            return job.to_dict() if job else None
        draft = self.jobs.get_job(row["draft_job_id"], tenant_id=self.tenant_id)
        scene = self.jobs.get_job(row["scene_job_id"], tenant_id=self.tenant_id) if row["scene_job_id"] else None
        return {
            "workflow_id": row["id"], "channel_id": row["channel_id"], "state": row["state"],
            "config": config, "draft_job": draft.to_dict() if draft else None,
            "scene_plan_job": scene.to_dict() if scene else None,
            "narration_job": job_for("narration_job_id"),
            "transcription_job": job_for("transcription_job_id"),
            "render_job": job_for("render_job_id"), "inspection_job": job_for("inspection_job_id"), "asset_generation_job": job_for("asset_generation_job_id"),
            "script_approval_required": row["state"] == "awaiting_script_review",
            "asset_and_scene_review_required": row["state"] == "awaiting_scene_review",
            "final_review_required": row["state"] == "awaiting_final_review",
            "public_actions_enabled": False,
        }

    def approve_script(self, workflow_id: str, *, reviewer: str, rationale: str) -> dict[str, Any]:
        """Record script review and queue deterministic scene planning."""
        if not all(isinstance(v, str) and v.strip() for v in (reviewer, rationale)):
            raise ValueError("reviewer and rationale are required")
        current = self.sync(workflow_id)
        if current["state"] != "awaiting_script_review":
            raise ValueError("Workflow is not awaiting script review")
        result = LocalJobRuntime(self.database, "workflow-controller").get_result(current["draft_job"]["id"])
        if not result or not isinstance(result.get("script"), str) or not result["script"].strip():
            raise ValueError("Completed draft script result is missing")
        config = current["config"]
        scene = self.jobs.create_job(
            channel_id=current["channel_id"], kind="plan_scenes",
            payload={"script": result["script"], "output_path": config["output_path"],
                     "title": config["title"], "aspect_ratio": config["aspect_ratio"]},
            idempotency_key=f"workflow:{workflow_id}:scene-plan", tenant_id=self.tenant_id,
        )
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE production_workflows SET state='planning_scenes',scene_job_id=?,updated_at=? "
                "WHERE id=? AND tenant_id=? AND state='awaiting_script_review'",
                (scene.id, utc_now(), workflow_id, self.tenant_id),
            )
            db.execute(
                "INSERT OR IGNORE INTO workflow_reviews VALUES(?,?,?,?,?,?)",
                (str(uuid4()), workflow_id, "script", reviewer.strip(), rationale.strip(), utc_now()),
            )
        return self.get(workflow_id)  # type: ignore[return-value]

    def approve_scene_assets(
        self, workflow_id: str, *, reviewer: str, rationale: str,
    ) -> dict[str, Any]:
        """Verify operator-supplied scene files and current per-scene ledger approvals, then queue local narration."""
        if not all(isinstance(v, str) and v.strip() for v in (reviewer, rationale)):
            raise ValueError("reviewer and rationale are required")
        current = self.sync(workflow_id)
        if current["state"] != "awaiting_scene_review":
            raise ValueError("Workflow is not awaiting scene and asset review")
        config = current["config"]
        manifest_path = Path(config["output_path"]).expanduser().resolve()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        scenes = manifest.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("Scene manifest has no scenes")
        base = manifest_path.parent
        narration: list[str] = []
        for scene in scenes:
            if not isinstance(scene, dict):
                raise TypeError("Scene manifest contains an invalid scene")
            image_value = scene.get("image")
            if not isinstance(image_value, str) or not image_value.strip():
                raise ValueError("Every scene must reference an image asset")
            image_path = (base / image_value).resolve()
            if not image_path.is_relative_to(base):
                raise ValueError("Scene asset path escapes the project directory")
            if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                raise ValueError("Scene assets must be PNG, JPEG or WebP files")
            if not image_path.is_file() or image_path.stat().st_size == 0:
                raise ValueError(f"Scene asset is missing or empty: {image_value}")
            text = scene.get("narration_text")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Every scene must contain narration text")
            narration.append(text.strip())
        manifest["intended_use"] = config["intended_use"]
        manifest["rights_confirmed"] = False
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        ledger = AssetReviewStore(manifest_path.parent / ".agent3" / "asset_reviews.sqlite3")
        asset_status = ledger.get_status(manifest_path)
        if not asset_status["ready"]:
            raise ValueError("Per-scene visual and rights ledger must be complete before narration: " + "; ".join(asset_status["blockers"]))
        manifest["rights_confirmed"] = True
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                "INSERT OR IGNORE INTO workflow_reviews VALUES(?,?,?,?,?,?)",
                (str(uuid4()), workflow_id, "scene_assets", reviewer.strip(),
                 rationale.strip(), utc_now()),
            )
        job = self.jobs.create_job(
            channel_id=current["channel_id"], kind="generate_local_narration",
            payload={"text": "\n\n".join(narration), "output_path": config["narration_output_path"]},
            idempotency_key=f"workflow:{workflow_id}:narration", tenant_id=self.tenant_id,
        )
        config["narration_job_id"] = job.id
        self._save(workflow_id, "narrating", config)
        return self.get(workflow_id)  # type: ignore[return-value]

    def sync_active(self) -> list[dict[str, Any]]:
        """Synchronise every in-flight workflow after a worker completes a stage."""
        active_states = ("drafting_script", "planning_scenes", "generating_assets", "narrating", "transcribing", "rendering", "inspecting")
        placeholders = ",".join("?" for _ in active_states)
        with sqlite3.connect(self.database, timeout=10) as db:
            # Placeholder count comes from a fixed internal tuple; all values are bound.
            rows = db.execute(
                f"SELECT id FROM production_workflows WHERE tenant_id=? AND state IN ({placeholders}) ORDER BY created_at",  # nosec B608
                (self.tenant_id, *active_states),
            ).fetchall()
        results = []
        for row in rows:
            try:
                results.append(self.sync(row[0]))
            except (OSError, ValueError, RuntimeError) as exc:
                results.append({"workflow_id": row[0], "state": "sync_error", "error": type(exc).__name__})
        return results


    def approve_final_review(self, workflow_id: str, *, reviewer: str, rationale: str) -> dict[str, Any]:
        """Record final human review after technical QA; never publish or upload."""
        if not all(isinstance(v, str) and v.strip() for v in (reviewer, rationale)):
            raise ValueError("reviewer and rationale are required")
        current = self.get(workflow_id)
        if current is None:
            raise KeyError(workflow_id)
        if current["state"] != "awaiting_final_review":
            raise ValueError("Workflow is not awaiting final review")
        inspection = current["inspection_job"]
        result = LocalJobRuntime(self.database, "workflow-controller").get_result(inspection["id"]) if inspection else None
        if not result or result.get("passed") is not True:
            raise ValueError("Final review requires a passing technical inspection result")
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                "INSERT OR IGNORE INTO workflow_reviews VALUES(?,?,?,?,?,?)",
                (str(uuid4()), workflow_id, "final", reviewer.strip(), rationale.strip(), utc_now()),
            )
        self._save(workflow_id, "completed_local_reviewed", current["config"])
        return self.get(workflow_id)  # type: ignore[return-value]


    def sync(self, workflow_id: str) -> dict[str, Any]:
        """Advance completed local stages idempotently; never cross a human review gate."""
        current = self.get(workflow_id)
        if current is None:
            raise KeyError(workflow_id)
        state, config = current["state"], current["config"]
        draft, scene = current["draft_job"], current["scene_plan_job"]
        if state == "drafting_script" and draft and draft["status"] == "succeeded":
            self._save(workflow_id, "awaiting_script_review", config)
        elif state == "planning_scenes" and scene and scene["status"] == "succeeded":
            if config.get("generate_images"):
                manifest = json.loads(Path(config["output_path"]).read_text(encoding="utf-8"))
                scene_count = len(manifest.get("scenes", []))
                if not 1 <= scene_count <= 30:
                    self._save(workflow_id, "failed", config)
                else:
                    image_job = self.jobs.create_job(
                        channel_id=current["channel_id"], kind="generate_local_scene_images",
                        payload={"project_path": config["output_path"], "scene_indices": [1], "skip_existing": True},
                        idempotency_key=f"workflow:{workflow_id}:scene-image:1", tenant_id=self.tenant_id,
                    )
                    config["asset_generation_job_id"] = image_job.id
                    config["asset_generation_scene_count"] = scene_count
                    config["asset_generation_next_index"] = 2
                    self._save(workflow_id, "generating_assets", config)
            else:
                self._save(workflow_id, "awaiting_scene_review", config)
        elif state == "generating_assets":
            asset_job = current["asset_generation_job"]
            if asset_job and asset_job["status"] in {"failed", "cancelled"}:
                self._save(workflow_id, "failed", config)
            elif asset_job and asset_job["status"] == "succeeded":
                next_index = config["asset_generation_next_index"]
                if next_index <= config["asset_generation_scene_count"]:
                    next_job = self.jobs.create_job(
                        channel_id=current["channel_id"], kind="generate_local_scene_images",
                        payload={"project_path": config["output_path"], "scene_indices": [next_index], "skip_existing": True},
                        idempotency_key=f"workflow:{workflow_id}:scene-image:{next_index}", tenant_id=self.tenant_id,
                    )
                    config["asset_generation_job_id"] = next_job.id
                    config["asset_generation_next_index"] = next_index + 1
                    self._save(workflow_id, "generating_assets", config)
                else:
                    self._save(workflow_id, "awaiting_scene_review", config)
        elif state in {"drafting_script", "planning_scenes", "narrating", "transcribing", "rendering", "inspecting"}:
            stage_jobs = {
                "drafting_script": draft, "planning_scenes": scene,
                "narrating": current["narration_job"],
                "transcribing": current["transcription_job"],
                "rendering": current["render_job"],
                "inspecting": current["inspection_job"],
            }
            job = stage_jobs[state]
            if job and job["status"] in {"failed", "cancelled"}:
                self._save(workflow_id, "failed", config)
            elif job and job["status"] == "succeeded":
                if state == "narrating":
                    audio = config["narration_output_path"]
                    subtitle = config["subtitle_output_path"]
                    next_job = self.jobs.create_job(
                        channel_id=current["channel_id"], kind="transcribe_local_audio",
                        payload={"audio_path": audio, "output_srt_path": subtitle},
                        idempotency_key=f"workflow:{workflow_id}:transcription", tenant_id=self.tenant_id,
                    )
                    config["transcription_job_id"] = next_job.id
                    self._save(workflow_id, "transcribing", config)
                elif state == "transcribing":
                    manifest_path = Path(config["output_path"]).expanduser().resolve()
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    manifest["narration_audio"] = Path(config["narration_output_path"]).resolve().relative_to(manifest_path.parent).as_posix()
                    manifest["subtitles"] = Path(config["subtitle_output_path"]).resolve().relative_to(manifest_path.parent).as_posix()
                    manifest["burn_subtitles"] = True
                    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    next_job = self.jobs.create_job(
                        channel_id=current["channel_id"], kind="render_local_video",
                        payload={"project_path": str(manifest_path), "output_path": config["video_output_path"]},
                        idempotency_key=f"workflow:{workflow_id}:render", tenant_id=self.tenant_id,
                    )
                    config["render_job_id"] = next_job.id
                    self._save(workflow_id, "rendering", config)
                elif state == "rendering":
                    next_job = self.jobs.create_job(
                        channel_id=current["channel_id"], kind="inspect_local_video",
                        payload={"video_path": config["video_output_path"], "subtitle_path": config["subtitle_output_path"]},
                        idempotency_key=f"workflow:{workflow_id}:inspection", tenant_id=self.tenant_id,
                    )
                    config["inspection_job_id"] = next_job.id
                    self._save(workflow_id, "inspecting", config)
                elif state == "inspecting":
                    result = LocalJobRuntime(self.database, "workflow-controller").get_result(job["id"])
                    if not result or result.get("passed") is not True:
                        self._save(workflow_id, "qa_failed", config)
                    else:
                        self._save(workflow_id, "awaiting_final_review", config)
        return self.get(workflow_id)  # type: ignore[return-value]

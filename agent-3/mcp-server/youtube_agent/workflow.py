"""Persistent, approval-gated local production workflow coordination.

The controller links the existing local worker stages without treating generated
text as fact-checked or generated assets as rights-cleared. Script approval is
an explicit operator action. Scene/asset review remains a later required gate.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from .domain import utc_now, validate_tenant_id
from .runtime import LocalJobRuntime
from .store import JobStore


class LocalWorkflowController:
    """Coordinate a script-to-scene-plan workflow over the local SQLite queue."""

    def __init__(self, database: str | Path, tenant_id: str = "default") -> None:
        self.database = str(database)
        self.tenant_id = validate_tenant_id(tenant_id)
        self.jobs = JobStore(database)
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS production_workflows (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    state TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    draft_job_id TEXT NOT NULL,
                    scene_job_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(tenant_id, channel_id, idempotency_key)
                )"""
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_workflows_state "
                "ON production_workflows(tenant_id, state, updated_at)"
            )

    def create(
        self,
        *,
        channel_id: str,
        topic: str,
        audience: str,
        output_path: str,
        idempotency_key: str,
        title: str = "",
        style: str = "documentary",
        target_minutes: int = 5,
        aspect_ratio: str = "16:9",
    ) -> dict[str, Any]:
        """Queue local script drafting and persist a workflow record."""
        values = (channel_id, topic, audience, output_path, idempotency_key, style, aspect_ratio)
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("channel, topic, audience, output_path, idempotency_key, style and aspect_ratio are required")
        if isinstance(target_minutes, bool) or not isinstance(target_minutes, int) or not 1 <= target_minutes <= 60:
            raise ValueError("target_minutes must be an integer from 1 to 60")
        config = {
            "topic": topic, "audience": audience, "output_path": output_path,
            "title": title or topic, "style": style, "target_minutes": target_minutes,
            "aspect_ratio": aspect_ratio,
        }
        with sqlite3.connect(self.database, timeout=10) as db:
            row = db.execute(
                "SELECT id FROM production_workflows WHERE tenant_id=? AND channel_id=? AND idempotency_key=?",
                (self.tenant_id, channel_id, idempotency_key),
            ).fetchone()
        if row:
            return self.get(row[0])  # type: ignore[return-value]
        draft = self.jobs.create_job(
            channel_id=channel_id, kind="draft_script",
            payload={
                "topic": topic, "audience": audience, "style": style,
                "target_minutes": target_minutes,
            },
            idempotency_key=f"workflow:{idempotency_key}:draft",
            tenant_id=self.tenant_id,
        )
        workflow_id = str(uuid4())
        now = utc_now()
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute(
                """INSERT INTO production_workflows
                   (id,tenant_id,channel_id,idempotency_key,state,config_json,
                    draft_job_id,scene_job_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (workflow_id, self.tenant_id, channel_id, idempotency_key,
                 "drafting_script", json.dumps(config, sort_keys=True),
                 draft.id, None, now, now),
            )
        return self.get(workflow_id)  # type: ignore[return-value]

    def get(self, workflow_id: str) -> dict[str, Any] | None:
        """Return workflow state and the linked job summaries."""
        with sqlite3.connect(self.database, timeout=10) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT * FROM production_workflows WHERE id=? AND tenant_id=?",
                (workflow_id, self.tenant_id),
            ).fetchone()
        if row is None:
            return None
        draft = self.jobs.get_job(row["draft_job_id"], tenant_id=self.tenant_id)
        scene = (
            self.jobs.get_job(row["scene_job_id"], tenant_id=self.tenant_id)
            if row["scene_job_id"] else None
        )
        return {
            "workflow_id": row["id"], "channel_id": row["channel_id"],
            "state": row["state"], "config": json.loads(row["config_json"]),
            "draft_job": draft.to_dict() if draft else None,
            "scene_plan_job": scene.to_dict() if scene else None,
            "script_approval_required": row["state"] == "awaiting_script_review",
            "asset_and_scene_review_required": row["state"] in {
                "awaiting_scene_review", "awaiting_asset_review"
            },
            "public_actions_enabled": False,
        }

    def sync(self, workflow_id: str) -> dict[str, Any]:
        """Reflect worker completion without approving or dispatching the next stage."""
        current = self.get(workflow_id)
        if current is None:
            raise KeyError(workflow_id)
        state = current["state"]
        target = state
        draft = current["draft_job"]
        scene = current["scene_plan_job"]
        if state == "drafting_script" and draft and draft["status"] == "succeeded":
            target = "awaiting_script_review"
        elif state == "planning_scenes" and scene and scene["status"] == "succeeded":
            target = "awaiting_scene_review"
        elif state in {"drafting_script", "planning_scenes"}:
            job = draft if state == "drafting_script" else scene
            if job and job["status"] in {"failed", "cancelled"}:
                target = "failed"
        if target != state:
            with sqlite3.connect(self.database, timeout=10) as db:
                db.execute(
                    "UPDATE production_workflows SET state=?,updated_at=? "
                    "WHERE id=? AND tenant_id=? AND state=?",
                    (target, utc_now(), workflow_id, self.tenant_id, state),
                )
        return self.get(workflow_id)  # type: ignore[return-value]

    def approve_script(self, workflow_id: str, *, reviewer: str, rationale: str) -> dict[str, Any]:
        """Record operator script approval and queue the scene planner exactly once."""
        if not isinstance(reviewer, str) or not reviewer.strip() or not isinstance(rationale, str) or not rationale.strip():
            raise ValueError("reviewer and rationale are required")
        current = self.sync(workflow_id)
        if current["state"] != "awaiting_script_review":
            raise ValueError("Workflow is not awaiting script review")
        draft_job = current["draft_job"]
        runtime = LocalJobRuntime(self.database, "workflow-controller")
        result = runtime.get_result(draft_job["id"])
        if not result or not isinstance(result.get("script"), str) or not result["script"].strip():
            raise ValueError("Completed draft script result is missing")
        config = current["config"]
        with sqlite3.connect(self.database, timeout=10) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state,scene_job_id FROM production_workflows WHERE id=? AND tenant_id=?",
                (workflow_id, self.tenant_id),
            ).fetchone()
            if row is None:
                raise KeyError(workflow_id)
            if row["scene_job_id"]:
                db.commit()
                return self.get(workflow_id)  # type: ignore[return-value]
            if row["state"] != "awaiting_script_review":
                raise ValueError("Workflow changed while script approval was being recorded")
            # Create the idempotent job before taking the workflow-row write lock;
            # JobStore uses its own connection and must not run inside this transaction.
            db.commit()
        scene = self.jobs.create_job(
            channel_id=current["channel_id"], kind="plan_scenes",
            payload={
                "script": result["script"], "output_path": config["output_path"],
                "title": config["title"], "aspect_ratio": config["aspect_ratio"],
            },
            idempotency_key=f"workflow:{workflow_id}:scene-plan",
            tenant_id=self.tenant_id,
        )
        with sqlite3.connect(self.database, timeout=10) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE production_workflows SET state='planning_scenes',scene_job_id=?,updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (scene.id, utc_now(), workflow_id, self.tenant_id),
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS workflow_reviews (
                    id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, stage TEXT NOT NULL,
                    reviewer TEXT NOT NULL, rationale TEXT NOT NULL, created_at TEXT NOT NULL
                )"""
            )
            db.execute(
                "INSERT INTO workflow_reviews VALUES(?,?,?,?,?,?)",
                (str(uuid4()), workflow_id, "script", reviewer.strip(), rationale.strip(), utc_now()),
            )
        return self.get(workflow_id)  # type: ignore[return-value]

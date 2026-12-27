"""Append-only human scene review and rights attestations.

Records are bound to the SHA-256 of the current image. A changed asset makes
previous review and rights records stale. This ledger records operator claims;
it does not determine legal rights or licence compatibility.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from .domain import utc_now

REVIEW_DECISIONS = {"approved", "rejected", "needs_changes"}
RIGHTS_DECISIONS = {"cleared", "restricted", "uncleared"}
PERMITTED_USES = {
    "monetized_youtube", "noncommercial_youtube", "personal_only", "unknown"
}


class AssetReviewError(ValueError):
    """Invalid asset review or rights record."""


def _required(value: str, field: str, limit: int = 2000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AssetReviewError(f"{field} is required")
    value = value.strip()
    if len(value) > limit:
        raise AssetReviewError(f"{field} must be {limit} characters or fewer")
    return value


def _asset(project_path: str | Path, scene_index: int) -> tuple[Path, Path, dict[str, Any], str]:
    manifest = Path(project_path).expanduser().resolve()
    try:
        project = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AssetReviewError(f"Cannot read project manifest: {exc}") from exc
    scenes = project.get("scenes") if isinstance(project, dict) else None
    if not isinstance(scenes, list) or not 1 <= scene_index <= len(scenes):
        raise AssetReviewError("scene_index must identify an existing scene (1-based)")
    scene = scenes[scene_index - 1]
    if not isinstance(scene, dict):
        raise AssetReviewError("Scene entry must be an object")
    raw = scene.get("image")
    if not isinstance(raw, str) or not raw.strip():
        raise AssetReviewError("Scene has no image asset to review")
    root = manifest.parent
    image = (root / raw).resolve()
    if not image.is_relative_to(root) or not image.is_file():
        raise AssetReviewError("Scene image is missing or its path escapes the project")
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    return manifest, image, project, digest


class AssetReviewStore:
    """Portable per-project SQLite ledger with append-only decision history."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS asset_decisions (
                    id TEXT PRIMARY KEY,
                    scene_index INTEGER NOT NULL,
                    asset_path TEXT NOT NULL,
                    asset_sha256 TEXT NOT NULL,
                    record_type TEXT NOT NULL CHECK(record_type IN ('visual_review','rights')),
                    decision TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_asset_decisions_lookup
                ON asset_decisions(scene_index, record_type, created_at)
            """)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _append(
        self, *, project_path: str | Path, scene_index: int, record_type: str,
        decision: str, reviewer: str, rationale: str, details: dict[str, Any],
    ) -> dict[str, Any]:
        _, image, _, digest = _asset(project_path, scene_index)
        record = {
            "id": str(uuid4()), "scene_index": scene_index,
            "asset_path": image.relative_to(Path(project_path).expanduser().resolve().parent).as_posix(),
            "asset_sha256": digest, "record_type": record_type,
            "decision": decision, "reviewer": reviewer, "rationale": rationale,
            "details": details, "created_at": utc_now(),
        }
        with self._connect() as db:
            db.execute("""
                INSERT INTO asset_decisions
                (id,scene_index,asset_path,asset_sha256,record_type,decision,
                 reviewer,rationale,details_json,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                record["id"], record["scene_index"], record["asset_path"],
                record["asset_sha256"], record["record_type"], record["decision"],
                record["reviewer"], record["rationale"],
                json.dumps(details, sort_keys=True), record["created_at"],
            ))
        return record

    def record_visual_review(
        self, *, project_path: str | Path, scene_index: int, decision: str,
        reviewer: str, rationale: str,
    ) -> dict[str, Any]:
        if decision not in REVIEW_DECISIONS:
            raise AssetReviewError(f"decision must be one of {sorted(REVIEW_DECISIONS)}")
        reviewer = _required(reviewer, "reviewer", 200)
        rationale = _required(rationale, "rationale")
        return self._append(
            project_path=project_path, scene_index=scene_index,
            record_type="visual_review", decision=decision, reviewer=reviewer,
            rationale=rationale, details={},
        )

    def record_rights(
        self, *, project_path: str | Path, scene_index: int, decision: str,
        rights_basis: str, permitted_use: str, evidence_description: str,
        reviewer: str, attribution_required: bool = False,
        attribution_text: str = "", restrictions: str = "", evidence_reference: str = "",
    ) -> dict[str, Any]:
        if decision not in RIGHTS_DECISIONS:
            raise AssetReviewError(f"decision must be one of {sorted(RIGHTS_DECISIONS)}")
        if permitted_use not in PERMITTED_USES:
            raise AssetReviewError(f"permitted_use must be one of {sorted(PERMITTED_USES)}")
        if not isinstance(attribution_required, bool):
            raise AssetReviewError("attribution_required must be a boolean")
        details = {
            "rights_basis": _required(rights_basis, "rights_basis", 300),
            "permitted_use": permitted_use,
            "evidence_description": _required(evidence_description, "evidence_description"),
            "attribution_required": attribution_required,
            "attribution_text": attribution_text.strip() if attribution_text else "",
            "restrictions": restrictions.strip() if restrictions else "",
            "evidence_reference": evidence_reference.strip() if evidence_reference else "",
        }
        if attribution_required and not details["attribution_text"]:
            raise AssetReviewError("attribution_text is required when attribution_required is true")
        reviewer = _required(reviewer, "reviewer", 200)
        rationale = _required(evidence_description, "evidence_description")
        return self._append(
            project_path=project_path, scene_index=scene_index,
            record_type="rights", decision=decision, reviewer=reviewer,
            rationale=rationale, details=details,
        )

    def get_status(self, project_path: str | Path) -> dict[str, Any]:
        manifest = Path(project_path).expanduser().resolve()
        try:
            project = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AssetReviewError(f"Cannot read project manifest: {exc}") from exc
        scenes = project.get("scenes") if isinstance(project, dict) else None
        if not isinstance(scenes, list):
            raise AssetReviewError("Project manifest must contain a scenes array")
        results = []
        with self._connect() as db:
            for index, scene in enumerate(scenes, start=1):
                if not isinstance(scene, dict) or not isinstance(scene.get("image"), str):
                    results.append({
                        "scene_index": index, "asset_present": False,
                        "visual_review": "missing", "rights_review": "missing",
                        "ready": False,
                    })
                    continue
                image = (manifest.parent / scene["image"]).resolve()
                if not image.is_relative_to(manifest.parent) or not image.is_file():
                    results.append({
                        "scene_index": index, "asset_present": False,
                        "visual_review": "missing_or_unsafe", "rights_review": "missing",
                        "ready": False,
                    })
                    continue
                digest = hashlib.sha256(image.read_bytes()).hexdigest()
                current: dict[str, dict[str, Any] | None] = {}
                stale: dict[str, bool] = {}
                for kind in ("visual_review", "rights"):
                    rows = db.execute("""
                        SELECT * FROM asset_decisions
                        WHERE scene_index=? AND record_type=? ORDER BY created_at DESC
                    """, (index, kind)).fetchall()
                    matching = next((row for row in rows if row["asset_sha256"] == digest), None)
                    current[kind] = dict(matching) if matching else None
                    stale[kind] = bool(rows) and matching is None
                visual = current["visual_review"]
                rights = current["rights"]
                rights_details = json.loads(rights["details_json"]) if rights else {}
                intended = project.get("intended_use")
                visual_ok = bool(visual and visual["decision"] == "approved")
                rights_ok = bool(
                    rights and rights["decision"] == "cleared"
                    and rights_details.get("permitted_use") == intended
                    and intended in {"monetized_youtube", "noncommercial_youtube"}
                )
                results.append({
                    "scene_index": index, "asset_present": True,
                    "asset_path": image.relative_to(manifest.parent).as_posix(),
                    "asset_sha256": digest,
                    "visual_review": visual["decision"] if visual else ("stale" if stale["visual_review"] else "missing"),
                    "visual_reviewer": visual["reviewer"] if visual else None,
                    "rights_review": rights["decision"] if rights else ("stale" if stale["rights"] else "missing"),
                    "rights_reviewer": rights["reviewer"] if rights else None,
                    "permitted_use": rights_details.get("permitted_use"),
                    "attribution_required": rights_details.get("attribution_required"),
                    "attribution_text": rights_details.get("attribution_text"),
                    "restrictions": rights_details.get("restrictions"),
                    "visual_review_stale": stale["visual_review"],
                    "rights_review_stale": stale["rights"],
                    "ready": visual_ok and rights_ok,
                })
        blockers = [
            f"Scene {item['scene_index']}: visual approval or matching rights clearance is missing, stale or incompatible"
            for item in results if not item["ready"]
        ]
        return {
            "ready": bool(results) and not blockers,
            "intended_use": project.get("intended_use"),
            "scenes": results, "blockers": blockers,
            "incremental_cost": 0,
            "note": "Human attestations only; no licence or legal-rights verification is performed.",
        }

    def history(self, project_path: str | Path, scene_index: int) -> list[dict[str, Any]]:
        manifest = Path(project_path).expanduser().resolve()
        try:
            project = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AssetReviewError(f"Cannot read project manifest: {exc}") from exc
        scenes = project.get("scenes") if isinstance(project, dict) else None
        if not isinstance(scenes, list) or not 1 <= scene_index <= len(scenes):
            raise AssetReviewError("scene_index must identify an existing scene (1-based)")
        with self._connect() as db:
            rows = db.execute("""
                SELECT * FROM asset_decisions WHERE scene_index=?
                ORDER BY created_at, id
            """, (scene_index,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item.pop("details_json"))
            result.append(item)
        return result

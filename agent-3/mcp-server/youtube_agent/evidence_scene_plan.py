"""Evidence-linked scene-plan validation and export.

This module enriches an existing deterministic scene-plan JSON file with
explicit links to human-reviewed claims in the local claim ledger. It never
infers claim support from narration and never changes ledger assessments.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .claims import ClaimLedgerStore


def write_evidence_linked_scene_plan(
    scene_plan_path: str | Path,
    output_path: str | Path,
    *,
    channel_id: str,
    project_id: str,
    scene_claims: dict[str, list[str]],
    claim_store: ClaimLedgerStore,
    tenant_id: str,
) -> dict[str, Any]:
    """Write a separate plan annotated with claim/evidence review status."""
    if not isinstance(channel_id, str) or not channel_id.strip():
        raise ValueError("channel_id is required")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("project_id is required")
    if not isinstance(scene_claims, dict):
        raise ValueError("scene_claims must be an object mapping scene IDs to claim ID lists")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract

    source = Path(scene_plan_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if source == target:
        raise ValueError("output_path must be different from scene_plan_path")
    try:
        plan = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read scene plan: {exc}") from exc
    if not isinstance(plan, dict) or not isinstance(plan.get("scenes"), list):
        raise ValueError("scene plan must be an object containing a scenes array")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract

    scenes = plan["scenes"]
    scene_ids = [scene.get("scene_id") for scene in scenes if isinstance(scene, dict)]
    if len(scene_ids) != len(scenes) or any(not isinstance(value, str) or not value for value in scene_ids):
        raise ValueError("every scene must have a non-empty scene_id")
    if len(set(scene_ids)) != len(scene_ids):
        raise ValueError("scene_id values must be unique")
    unknown_scenes = set(scene_claims) - set(scene_ids)
    if unknown_scenes:
        raise ValueError(f"scene_claims references unknown scenes: {', '.join(sorted(unknown_scenes))}")

    resolved: dict[str, dict[str, Any]] = {}
    blockers: list[str] = []
    for scene_id, claim_ids in scene_claims.items():
        if not isinstance(claim_ids, list) or any(not isinstance(cid, str) or not cid.strip() for cid in claim_ids):
            raise ValueError(f"claim IDs for {scene_id} must be a list of non-empty strings")
        if len(set(claim_ids)) != len(claim_ids):
            raise ValueError(f"claim IDs for {scene_id} must be unique")
        resolved[scene_id] = {}
        for claim_id in claim_ids:
            claim = claim_store.get_claim(claim_id, channel_id, tenant_id)
            if claim is None:
                blockers.append(f"{scene_id}: claim {claim_id} is missing or outside channel scope")
                resolved[scene_id][claim_id] = {"status": "unavailable"}
                continue
            if claim.get("project_id") != project_id:
                blockers.append(f"{scene_id}: claim {claim_id} belongs to a different project")
                resolved[scene_id][claim_id] = {"status": "wrong_project"}
                continue
            review = claim.get("latest_review") or {}
            assessment = claim.get("assessment", "unverified")
            if assessment != "supported" or review.get("decision") != "supported":
                blockers.append(f"{scene_id}: claim {claim_id} is not currently human-reviewed as supported")
            resolved[scene_id][claim_id] = {
                "status": "supported" if assessment == "supported" and review.get("decision") == "supported" else assessment,
                "review_id": review.get("id"),
                "evidence_count": review.get("evidence_count", 0),
            }

    enriched = json.loads(json.dumps(plan))
    for scene in enriched["scenes"]:
        links = resolved.get(scene["scene_id"], {})
        scene["claim_evidence"] = [
            {"claim_id": claim_id, **metadata} for claim_id, metadata in links.items()
        ]
        scene["claim_evidence_status"] = (
            "supported" if links and all(item["status"] == "supported" for item in links.values())
            else "blocked" if links else "unlinked"
        )
    enriched["evidence_linking"] = {
        "channel_id": channel_id,
        "project_id": project_id,
        "status": "blocked" if blockers else "linked",
        "blockers": blockers,
        "human_review_required": True,
        "truth_assessment_performed": False,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(enriched, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "plan_path": str(target),
        "scene_count": len(scenes),
        "linked_claim_count": sum(len(value) for value in scene_claims.values()),
        "status": enriched["evidence_linking"]["status"],
        "blockers": blockers,
        "published": False,
    }

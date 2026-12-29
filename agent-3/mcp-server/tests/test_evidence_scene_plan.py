from __future__ import annotations

import json

import pytest

from youtube_agent.claims import ClaimLedgerStore
from youtube_agent.evidence_scene_plan import write_evidence_linked_scene_plan


def _supported_claim(store: ClaimLedgerStore, channel: str = "channel-a", project: str = "project-a") -> str:
    claim = store.create_claim(
        tenant_id="default", channel_id=channel, project_id=project, claim_text="A reviewed factual statement.",
        idempotency_key="claim-1",
    )
    store.add_evidence(
        tenant_id="default", claim_id=claim["id"], channel_id=channel,
        source_url="https://example.org/source", source_title="Source",
        excerpt="Evidence excerpt.", relationship="supports",
        accessed_at="2026-12-28T10:00:00+00:00",
    )
    store.review_claim(
        tenant_id="default", claim_id=claim["id"], channel_id=channel, decision="supported",
        reviewer="editor", rationale="Evidence directly supports the statement.",
    )
    return claim["id"]


def _plan(path):
    path.write_text(json.dumps({
        "title": "Test", "scenes": [
            {"scene_id": "scene_001", "narration_text": "Fact."},
            {"scene_id": "scene_002", "narration_text": "Commentary."},
        ],
    }), encoding="utf-8")


def test_links_supported_claim_to_scene(tmp_path):
    store = ClaimLedgerStore(tmp_path / "claims.sqlite3")
    claim_id = _supported_claim(store)
    source, target = tmp_path / "plan.json", tmp_path / "linked.json"
    _plan(source)
    result = write_evidence_linked_scene_plan(
        source, target, channel_id="channel-a", project_id="project-a",
        scene_claims={"scene_001": [claim_id]}, claim_store=store, tenant_id="default",
    )
    data = json.loads(target.read_text(encoding="utf-8"))
    assert result["status"] == "linked"
    assert data["scenes"][0]["claim_evidence_status"] == "supported"
    assert data["scenes"][1]["claim_evidence_status"] == "unlinked"
    assert data["evidence_linking"]["truth_assessment_performed"] is False


def test_missing_or_cross_channel_claim_fails_closed(tmp_path):
    store = ClaimLedgerStore(tmp_path / "claims.sqlite3")
    claim_id = _supported_claim(store)
    source, target = tmp_path / "plan.json", tmp_path / "linked.json"
    _plan(source)
    result = write_evidence_linked_scene_plan(
        source, target, channel_id="channel-b", project_id="project-a",
        scene_claims={"scene_001": [claim_id, "missing-id"]}, claim_store=store, tenant_id="default",
    )
    assert result["status"] == "blocked"
    assert len(result["blockers"]) == 2
    assert json.loads(target.read_text(encoding="utf-8"))["scenes"][0]["claim_evidence_status"] == "blocked"


def test_wrong_project_and_unreviewed_claim_block(tmp_path):
    store = ClaimLedgerStore(tmp_path / "claims.sqlite3")
    claim = store.create_claim(
        tenant_id="default", channel_id="channel-a", project_id="other-project",
        claim_text="Unreviewed statement.", idempotency_key="unreviewed",
    )
    source, target = tmp_path / "plan.json", tmp_path / "linked.json"
    _plan(source)
    result = write_evidence_linked_scene_plan(
        source, target, channel_id="channel-a", project_id="project-a",
        scene_claims={"scene_001": [claim["id"]]}, claim_store=store, tenant_id="default",
    )
    assert result["status"] == "blocked"
    assert "different project" in result["blockers"][0]


def test_rejects_unknown_scene_and_same_output(tmp_path):
    store = ClaimLedgerStore(tmp_path / "claims.sqlite3")
    source = tmp_path / "plan.json"
    _plan(source)
    with pytest.raises(ValueError, match="unknown scenes"):
        write_evidence_linked_scene_plan(
            source, tmp_path / "linked.json", channel_id="channel-a",
            project_id="project-a", scene_claims={"missing": []}, claim_store=store, tenant_id="default",
        )
    with pytest.raises(ValueError, match="different"):
        write_evidence_linked_scene_plan(
            source, source, channel_id="channel-a", project_id="project-a",
            scene_claims={}, claim_store=store, tenant_id="default",
        )

import json

import pytest

from youtube_agent.asset_reviews import AssetReviewError, AssetReviewStore


def make_project(tmp_path, intended_use="monetized_youtube"):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "scene.png").write_bytes(b"image-bytes-v1")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Test",
        "intended_use": intended_use,
        "scenes": [{"image": "assets/scene.png"}],
    }), encoding="utf-8")
    return manifest


def test_visual_and_rights_are_separate_and_required(tmp_path):
    manifest = make_project(tmp_path)
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    assert not store.get_status(manifest)["ready"]

    visual = store.record_visual_review(
        project_path=manifest, scene_index=1, decision="approved",
        reviewer="operator", rationale="Composition and prompt match checked.",
    )
    assert visual["record_type"] == "visual_review"
    assert not store.get_status(manifest)["ready"]

    rights = store.record_rights(
        project_path=manifest, scene_index=1, decision="cleared",
        rights_basis="operator-reviewed model licence",
        permitted_use="monetized_youtube",
        evidence_description="Reviewed the applicable model licence and restrictions.",
        reviewer="operator",
    )
    assert rights["record_type"] == "rights"
    status = store.get_status(manifest)
    assert status["ready"]
    assert status["scenes"][0]["visual_review"] == "approved"
    assert status["scenes"][0]["rights_review"] == "cleared"


def test_changed_asset_invalidates_both_decisions(tmp_path):
    manifest = make_project(tmp_path)
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    store.record_visual_review(
        project_path=manifest, scene_index=1, decision="approved",
        reviewer="operator", rationale="Reviewed.",
    )
    store.record_rights(
        project_path=manifest, scene_index=1, decision="cleared",
        rights_basis="permission", permitted_use="monetized_youtube",
        evidence_description="Written permission checked.", reviewer="operator",
    )
    (tmp_path / "assets" / "scene.png").write_bytes(b"image-bytes-v2")
    status = store.get_status(manifest)
    assert not status["ready"]
    assert status["scenes"][0]["visual_review"] == "stale"
    assert status["scenes"][0]["rights_review"] == "stale"


def test_rights_must_match_project_intended_use(tmp_path):
    manifest = make_project(tmp_path, "noncommercial_youtube")
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    store.record_visual_review(
        project_path=manifest, scene_index=1, decision="approved",
        reviewer="operator", rationale="Reviewed.",
    )
    store.record_rights(
        project_path=manifest, scene_index=1, decision="cleared",
        rights_basis="permission", permitted_use="monetized_youtube",
        evidence_description="Permission checked.", reviewer="operator",
    )
    assert not store.get_status(manifest)["ready"]


def test_history_is_append_only_and_keeps_revisions(tmp_path):
    manifest = make_project(tmp_path)
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    for decision in ("needs_changes", "approved"):
        store.record_visual_review(
            project_path=manifest, scene_index=1, decision=decision,
            reviewer="operator", rationale=f"Decision: {decision}",
        )
    history = store.history(manifest, 1)
    assert [item["decision"] for item in history] == ["needs_changes", "approved"]


def test_attribution_required_needs_text(tmp_path):
    manifest = make_project(tmp_path)
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    with pytest.raises(AssetReviewError, match="attribution_text"):
        store.record_rights(
            project_path=manifest, scene_index=1, decision="cleared",
            rights_basis="licence", permitted_use="monetized_youtube",
            evidence_description="Licence checked.", reviewer="operator",
            attribution_required=True,
        )


def test_rejects_path_traversal_and_missing_image(tmp_path):
    manifest = make_project(tmp_path)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["scenes"][0]["image"] = "../outside.png"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    with pytest.raises(AssetReviewError, match="missing or its path escapes"):
        store.record_visual_review(
            project_path=manifest, scene_index=1, decision="approved",
            reviewer="operator", rationale="Nope",
        )


def test_history_remains_available_after_asset_changes(tmp_path):
    manifest = make_project(tmp_path)
    store = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    store.record_visual_review(
        project_path=manifest, scene_index=1, decision="approved",
        reviewer="operator", rationale="Reviewed original bytes.",
    )
    (tmp_path / "assets" / "scene.png").write_bytes(b"replacement")
    history = store.history(manifest, 1)
    assert len(history) == 1
    assert history[0]["decision"] == "approved"

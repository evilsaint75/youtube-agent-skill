import json

from youtube_agent.video_pipeline import load_project, validate_project


def test_valid_project_warns_when_rights_not_confirmed(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline
    monkeypatch.setattr(video_pipeline, "inspect_scene_assets", lambda project: {"errors": [], "warnings": []})
    (tmp_path / "scene.jpg").write_bytes(b"test fixture")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({"title": "Sample", "aspect_ratio": "16:9",
        "rights_confirmed": False, "scenes": [{"image": "scene.jpg", "duration_seconds": 12}]}))
    report = validate_project(load_project(manifest))
    assert report.valid
    assert any("Rights are not confirmed" in warning for warning in report.warnings)

def test_rejects_path_traversal(tmp_path):
    report = validate_project({"title": "Unsafe", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "../outside.jpg", "duration_seconds": 4}]})
    assert not report.valid
    assert any("escapes" in error for error in report.errors)

def test_rejects_missing_scene_image(tmp_path):
    report = validate_project({"title": "Missing", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "missing.jpg", "duration_seconds": 5}]})
    assert not report.valid
    assert any("not found" in error for error in report.errors)

def test_subtitle_path_must_exist_inside_project(tmp_path):
    report = validate_project({"title": "Captions", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "missing.jpg", "duration_seconds": 2}],
        "subtitles": "../outside.srt"})
    assert any("subtitles path escapes" in error for error in report.errors)

def test_missing_subtitle_is_validation_error(tmp_path):
    report = validate_project({"title": "Captions", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "missing.jpg", "duration_seconds": 2}],
        "subtitles": "captions.srt"})
    assert any("subtitle file not found" in error for error in report.errors)

def test_approval_readiness_fails_closed_without_rights_captions_or_qa():
    from youtube_agent.video_pipeline import assess_approval_readiness
    result = assess_approval_readiness({"rights_confirmed": False}, {"passed": False})
    assert result["ready"] is False
    assert len(result["blockers"]) == 5

def test_approval_readiness_passes_only_with_all_gates():
    from youtube_agent.video_pipeline import assess_approval_readiness
    result = assess_approval_readiness(
        {"rights_confirmed": True, "subtitles": "captions.srt"}, {"passed": True},
        {"ready": True, "blockers": [], "reviewed_claim_count": 0},
        {"ready": True, "blockers": [], "scenes": []})
    assert result["ready"] is True
    assert result["blockers"] == []


def test_non_boolean_rights_confirmation_is_rejected():
    report = validate_project({"title": "Invalid rights flag", "rights_confirmed": "false",
        "_manifest_dir": ".", "scenes": [{"image": "missing.jpg", "duration_seconds": 1}]})
    assert any("rights_confirmed must be a boolean" in error for error in report.errors)


def test_global_narration_audio_must_exist_inside_project(tmp_path):
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "../outside.wav",
        "scenes": [{"image": "missing.jpg", "duration_seconds": 3}],
    })
    assert any("narration_audio path escapes" in error for error in report.errors)


def test_global_narration_rejects_missing_file_and_invalid_normalization(tmp_path):
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "voice.wav", "audio_normalization": "boost",
        "scenes": [{"image": "missing.jpg", "duration_seconds": 3}],
    })
    assert any("narration audio file not found" in error for error in report.errors)
    assert any("audio_normalization" in error for error in report.errors)


def test_global_narration_cannot_be_combined_with_scene_audio(tmp_path):
    (tmp_path / "voice.wav").write_bytes(b"fixture")
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "voice.wav",
        "scenes": [{"image": "missing.jpg", "audio": "voice.wav", "duration_seconds": 3}],
    })
    assert any("cannot be combined with per-scene audio" in error for error in report.errors)


def test_global_narration_manifest_defaults_to_loudnorm(tmp_path):
    (tmp_path / "voice.wav").write_bytes(b"fixture")
    report = validate_project({
        "title": "Narration", "_manifest_dir": str(tmp_path),
        "narration_audio": "voice.wav",
        "scenes": [{"image": "missing.jpg", "duration_seconds": 3}],
    })
    assert not any("audio_normalization" in error for error in report.errors)


def test_approval_readiness_fails_without_claim_review():
    from youtube_agent.video_pipeline import assess_approval_readiness
    result = assess_approval_readiness(
        {"rights_confirmed": True, "subtitles": "captions.srt"}, {"passed": True})
    assert result["ready"] is False
    assert any("claim-ledger" in blocker for blocker in result["blockers"])


def test_claim_review_manifest_requires_explicit_scope_and_ids():
    report = validate_project({
        "title": "Claim review", "_manifest_dir": ".",
        "claim_review": {"channel_id": "", "project_id": "p", "claim_ids": ["c"]},
        "scenes": [{"image": "missing.jpg", "duration_seconds": 1}],
    })
    assert any("claim_review.channel_id" in error for error in report.errors)


def test_scene_asset_qa_errors_block_project_validation(tmp_path, monkeypatch):
    from youtube_agent import video_pipeline
    monkeypatch.setattr(
        video_pipeline, "inspect_scene_assets",
        lambda project: {"errors": ["scene 1: image could not decode"], "warnings": []},
    )
    report = validate_project({
        "title": "Broken visual", "_manifest_dir": str(tmp_path),
        "scenes": [{"image": "scene.png", "duration_seconds": 3}],
    })
    assert not report.valid
    assert "scene 1: image could not decode" in report.errors

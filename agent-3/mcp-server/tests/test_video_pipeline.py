import json
from youtube_agent.video_pipeline import load_project, validate_project

def test_valid_project_warns_when_rights_not_confirmed(tmp_path):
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

import json

import pytest

from youtube_agent.scene_review import SceneReviewError, create_scene_review_sheet


def test_contact_sheet_contains_local_images_prompts_and_rights_notes(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "one image.png").write_bytes(b"image")
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "title": "Demo <test>", "aspect_ratio": "16:9",
        "scenes": [{
            "image": "assets/one image.png", "duration_seconds": 5,
            "start_seconds": 0, "end_seconds": 5,
            "visual_prompt": "A lighthouse & a storm",
            "source_note": "Review licence",
            "asset_status": "generated_local_review_required",
        }],
    }), encoding="utf-8")
    result = create_scene_review_sheet(manifest)
    page = (tmp_path / "scene-review.html").read_text(encoding="utf-8")
    assert result["images_found"] == 1
    assert result["approval_granted"] is False
    assert "assets/one%20image.png" in page
    assert "A lighthouse &amp; a storm" in page
    assert "Review licence" in page
    assert "Demo &lt;test&gt;" in page
    assert "Human review" in page


def test_contact_sheet_reports_missing_image_and_unsafe_path(tmp_path):
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "scenes": [{"image": "missing.png"}, {"image": "../outside.png"}],
    }), encoding="utf-8")
    result = create_scene_review_sheet(manifest)
    page = (tmp_path / "scene-review.html").read_text(encoding="utf-8")
    assert result["images_found"] == 0
    assert result["missing_or_unsafe"] == 2
    assert "Image missing or path unsafe" in page


@pytest.mark.parametrize("path", ["../outside.html", "C:/outside.html", "review.txt"])
def test_contact_sheet_output_path_must_be_safe_html(tmp_path, path):
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({"scenes": [{"image": "x.png"}]}), encoding="utf-8")
    with pytest.raises(SceneReviewError):
        create_scene_review_sheet(manifest, path)


def test_contact_sheet_rejects_more_than_one_hundred_scenes(tmp_path):
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({"scenes": [{}] * 101}), encoding="utf-8")
    with pytest.raises(SceneReviewError, match="100 scenes"):
        create_scene_review_sheet(manifest)


def test_contact_sheet_handles_scene_without_image(tmp_path):
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps({
        "scenes": [{"visual_prompt": "A mountain"}],
    }), encoding="utf-8")
    result = create_scene_review_sheet(manifest)
    assert result["missing_or_unsafe"] == 1
    assert "A mountain" in (tmp_path / "scene-review.html").read_text(encoding="utf-8")

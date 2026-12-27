"""Tests for the loopback-only ComfyUI adapter."""
import json

import pytest

from youtube_agent import comfyui_local as comfy


def test_only_local_comfy_endpoint_is_allowed():
    assert comfy._local_url("http://127.0.0.1:8188") == comfy.DEFAULT_COMFY_URL
    assert comfy._local_url("http://localhost:8188/") == comfy.DEFAULT_COMFY_URL
    for value in (
        "https://127.0.0.1:8188",
        "http://example.com:8188",
        "http://127.0.0.1:9999",
        "http://127.0.0.1:8188/path",
        "http://127.0.0.1:badport",
    ):
        with pytest.raises(comfy.ComfyLocalError):
            comfy._local_url(value)


def test_output_path_must_be_png_and_inside_project(tmp_path):
    (tmp_path / "assets").mkdir()
    assert comfy._safe_project_asset_path(tmp_path, "assets/test.png") == (
        tmp_path / "assets" / "test.png"
    )
    for value in ("../outside.png", "C:/outside.png", "assets/test.jpg"):
        with pytest.raises(comfy.ComfyLocalError):
            comfy._safe_project_asset_path(tmp_path, value)


def test_workflow_has_expected_local_nodes_and_seed():
    graph = comfy._workflow(
        "model.safetensors", "A lighthouse", "text",
        width=512, height=512, seed=123, steps=20, cfg=7.0,
    )
    assert graph["1"]["class_type"] == "CheckpointLoaderSimple"
    assert graph["1"]["inputs"]["ckpt_name"] == "model.safetensors"
    assert graph["5"]["inputs"]["seed"] == 123
    assert graph["5"]["inputs"]["steps"] == 20
    assert graph["7"]["class_type"] == "SaveImage"


def test_manifest_scene_generation_updates_only_after_success(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({
        "title": "Test", "rights_confirmed": True,
        "scenes": [{
            "image": "assets/scene_001.jpg",
            "visual_prompt": "A dramatic lighthouse on a rocky coast",
            "duration_seconds": 5,
        }],
    }), encoding="utf-8")

    def fake_generate(**kwargs):
        assert kwargs["prompt"] == "A dramatic lighthouse on a rocky coast"
        assert kwargs["output_path"] == "assets/scene_001.png"
        output = tmp_path / kwargs["output_path"]
        output.write_bytes(comfy.PNG_SIGNATURE + b"fake-png-payload")
        sidecar = output.with_suffix(".asset.json")
        sidecar.write_text("{}", encoding="utf-8")
        return {
            "output": str(output),
            "metadata": str(sidecar),
            "prompt_id": "local-test",
            "incremental_cost": 0,
        }

    monkeypatch.setattr(comfy, "generate_local_image", fake_generate)
    result = comfy.generate_manifest_scene_image(
        project_path=manifest_path, scene_index=1
    )
    updated = json.loads(manifest_path.read_text(encoding="utf-8"))
    scene = updated["scenes"][0]
    assert result["prompt_id"] == "local-test"
    assert scene["image"] == "assets/scene_001.png"
    assert scene["asset_status"] == "generated_local_review_required"
    assert "CreativeML OpenRAIL-M" in scene["source_note"]
    assert updated["rights_confirmed"] is False
    assert updated["planning"]["operator_review_required"] is True


def test_manifest_scene_index_and_prompt_fail_closed(tmp_path):
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({"scenes": [{"image": "x.jpg"}]}), encoding="utf-8")
    with pytest.raises(comfy.ComfyLocalError):
        comfy.generate_manifest_scene_image(project_path=manifest_path, scene_index=0)
    with pytest.raises(comfy.ComfyLocalError, match="visual_prompt"):
        comfy.generate_manifest_scene_image(project_path=manifest_path, scene_index=1)


def test_manifest_generation_defaults_to_aspect_ratio_dimensions(tmp_path, monkeypatch):
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({
        "aspect_ratio": "9:16",
        "scenes": [{
            "image": "assets/scene_001.jpg",
            "visual_prompt": "A vertical documentary scene",
        }],
    }), encoding="utf-8")
    captured = {}

    def fake_generate(**kwargs):
        captured.update(kwargs)
        output = tmp_path / kwargs["output_path"]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(comfy.PNG_SIGNATURE + b"fake")
        sidecar = output.with_suffix(".asset.json")
        sidecar.write_text("{}", encoding="utf-8")
        return {"output": str(output), "metadata": str(sidecar), "prompt_id": "vertical"}

    monkeypatch.setattr(comfy, "generate_local_image", fake_generate)
    result = comfy.generate_manifest_scene_image(
        project_path=manifest_path, scene_index=1
    )
    assert captured["width"] == 432
    assert captured["height"] == 768
    assert result["aspect_ratio"] == "9:16"


def test_unregistered_checkpoint_is_rejected_before_network_access(tmp_path):
    with pytest.raises(comfy.ComfyLocalError, match="Only the installed"):
        comfy.generate_local_image(
            project_root=tmp_path,
            output_path="assets/test.png",
            prompt="A scene",
            checkpoint="unregistered-model.safetensors",
        )


def test_batch_generates_scenes_in_order_and_updates_manifest(tmp_path, monkeypatch):
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({
        "aspect_ratio": "16:9",
        "rights_confirmed": True,
        "scenes": [
            {"image": "assets/scene_001.jpg", "visual_prompt": "First scene"},
            {"image": "assets/scene_002.jpg", "visual_prompt": "Second scene"},
        ],
    }), encoding="utf-8")
    calls = []

    def fake_generate(**kwargs):
        calls.append(kwargs["prompt"])
        output = tmp_path / kwargs["output_path"]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(comfy.PNG_SIGNATURE + b"batch-test")
        sidecar = output.with_suffix(".asset.json")
        sidecar.write_text("{}", encoding="utf-8")
        return {
            "output": str(output),
            "metadata": str(sidecar),
            "prompt_id": f"prompt-{len(calls)}",
            "incremental_cost": 0,
        }

    monkeypatch.setattr(comfy, "generate_local_image", fake_generate)
    result = comfy.generate_manifest_scene_images(project_path=manifest_path)
    updated = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert result["status"] == "completed"
    assert result["completed_count"] == 2
    assert result["skipped_count"] == 0
    assert calls == ["First scene", "Second scene"]
    assert [scene["asset_status"] for scene in updated["scenes"]] == [
        "generated_local_review_required",
        "generated_local_review_required",
    ]
    assert updated["rights_confirmed"] is False


def test_batch_skips_existing_files_by_default(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    existing = tmp_path / "assets" / "already.png"
    existing.write_bytes(comfy.PNG_SIGNATURE + b"existing")
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({
        "scenes": [
            {"image": "assets/already.png", "visual_prompt": "Already done"},
            {"image": "assets/new.jpg", "visual_prompt": "Needs generation"},
        ],
    }), encoding="utf-8")
    calls = []

    def fake_generate(**kwargs):
        calls.append(kwargs["prompt"])
        output = tmp_path / kwargs["output_path"]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(comfy.PNG_SIGNATURE + b"new")
        sidecar = output.with_suffix(".asset.json")
        sidecar.write_text("{}", encoding="utf-8")
        return {"output": str(output), "metadata": str(sidecar), "prompt_id": "new"}

    monkeypatch.setattr(comfy, "generate_local_image", fake_generate)
    result = comfy.generate_manifest_scene_images(project_path=manifest_path)
    assert result["status"] == "completed"
    assert result["skipped_count"] == 1
    assert result["skipped"][0]["scene_index"] == 1
    assert calls == ["Needs generation"]


def test_batch_stops_on_failure_and_reports_partial_progress(tmp_path, monkeypatch):
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({
        "scenes": [
            {"image": "assets/scene_001.jpg", "visual_prompt": "First"},
            {"image": "assets/scene_002.jpg", "visual_prompt": "Second"},
            {"image": "assets/scene_003.jpg", "visual_prompt": "Third"},
        ],
    }), encoding="utf-8")
    calls = []

    def fake_generate(**kwargs):
        calls.append(kwargs["prompt"])
        if kwargs["prompt"] == "Second":
            raise comfy.ComfyLocalError("GPU out of memory")
        output = tmp_path / kwargs["output_path"]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(comfy.PNG_SIGNATURE + b"first")
        sidecar = output.with_suffix(".asset.json")
        sidecar.write_text("{}", encoding="utf-8")
        return {"output": str(output), "metadata": str(sidecar), "prompt_id": "first"}

    monkeypatch.setattr(comfy, "generate_local_image", fake_generate)
    result = comfy.generate_manifest_scene_images(project_path=manifest_path)
    assert result["status"] == "partial"
    assert result["completed_count"] == 1
    assert result["failed_scene"] == {
        "scene_index": 2,
        "error": "GPU out of memory",
    }
    assert calls == ["First", "Second"]
    updated = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert updated["scenes"][0]["asset_status"] == "generated_local_review_required"
    assert "asset_status" not in updated["scenes"][1]


def test_batch_validates_indices_and_limits_scene_count(tmp_path):
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({"scenes": [{"visual_prompt": "One"}]}), encoding="utf-8")
    with pytest.raises(comfy.ComfyLocalError, match="1-based"):
        comfy.generate_manifest_scene_images(project_path=manifest_path, scene_indices=[0])
    with pytest.raises(comfy.ComfyLocalError, match="duplicates"):
        comfy.generate_manifest_scene_images(project_path=manifest_path, scene_indices=[1, 1])
    manifest_path.write_text(json.dumps({"scenes": [{}] * 31}), encoding="utf-8")
    with pytest.raises(comfy.ComfyLocalError, match="30 scenes"):
        comfy.generate_manifest_scene_images(project_path=manifest_path)


def test_batch_rejects_duplicate_scene_asset_paths_before_generation(tmp_path, monkeypatch):
    manifest_path = tmp_path / "project.json"
    manifest_path.write_text(json.dumps({
        "scenes": [
            {"image": "assets/shared.jpg", "visual_prompt": "First"},
            {"image": "assets/shared.png", "visual_prompt": "Second"},
        ],
    }), encoding="utf-8")
    def should_not_generate(**kwargs):
        raise AssertionError("Generation must not start for duplicate output paths")
    monkeypatch.setattr(comfy, "generate_local_image", should_not_generate)
    with pytest.raises(comfy.ComfyLocalError, match="share an image output path"):
        comfy.generate_manifest_scene_images(project_path=manifest_path)

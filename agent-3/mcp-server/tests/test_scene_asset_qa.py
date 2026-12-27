import hashlib
import json
from types import SimpleNamespace

from youtube_agent import scene_asset_qa as qa


def _mock_media(monkeypatch, *, width=768, height=432, decode_ok=True, stats="lavfi.signalstats.YAVG=110\nlavfi.signalstats.YLOW=20\nlavfi.signalstats.YHIGH=220"):
    monkeypatch.setattr(qa, "find_media_binary", lambda name: f"/fake/{name}")
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if "ffprobe" in args[0]:
            return SimpleNamespace(returncode=0, stdout=json.dumps({
                "streams": [{"codec_name": "png", "width": width, "height": height}]
            }), stderr="")
        return SimpleNamespace(returncode=0 if decode_ok else 1, stdout=stats, stderr="")

    monkeypatch.setattr(qa.subprocess, "run", fake_run)
    return calls


def test_scene_image_qa_accepts_decodable_matching_image(tmp_path, monkeypatch):
    image = tmp_path / "scene.png"
    image.write_bytes(b"not decoded by mocked ffmpeg, but nonempty")
    _mock_media(monkeypatch)
    result = qa.inspect_scene_assets({
        "_manifest_dir": str(tmp_path), "aspect_ratio": "16:9",
        "scenes": [{"image": "scene.png"}],
    })
    assert result["passed"] is True
    assert result["scenes"][0]["width"] == 768


def test_scene_image_qa_rejects_wrong_aspect_and_decode_failure(tmp_path, monkeypatch):
    (tmp_path / "scene.png").write_bytes(b"image")
    _mock_media(monkeypatch, width=512, height=512, decode_ok=False)
    result = qa.inspect_scene_assets({
        "_manifest_dir": str(tmp_path), "aspect_ratio": "16:9",
        "scenes": [{"image": "scene.png"}],
    })
    assert result["passed"] is False
    assert any("aspect ratio" in item for item in result["errors"])
    assert any("could not decode" in item for item in result["errors"])


def test_scene_image_qa_rejects_uniform_black_blank(tmp_path, monkeypatch):
    (tmp_path / "scene.png").write_bytes(b"image")
    _mock_media(monkeypatch, stats="lavfi.signalstats.YAVG=0\nlavfi.signalstats.YLOW=0\nlavfi.signalstats.YHIGH=0")
    result = qa.inspect_scene_assets({
        "_manifest_dir": str(tmp_path), "aspect_ratio": "16:9",
        "scenes": [{"image": "scene.png"}],
    })
    assert any("uniform black or white blank" in item for item in result["errors"])


def test_generated_asset_requires_sidecar_and_matching_hash(tmp_path, monkeypatch):
    image = tmp_path / "scene.png"
    image.write_bytes(b"image")
    _mock_media(monkeypatch)
    manifest = {
        "_manifest_dir": str(tmp_path), "aspect_ratio": "16:9",
        "scenes": [{
            "image": "scene.png", "asset_status": "generated_local_review_required",
            "asset_metadata": "scene.asset.json",
        }],
    }
    missing = qa.inspect_scene_assets(manifest)
    assert any("sidecar is missing" in item for item in missing["errors"])

    metadata = {
        "provider": "comfyui-local", "human_review_required": True,
        "rights_confirmed": False, "checkpoint": "local-model.safetensors",
        "model_license": "Example license", "image_sha256": hashlib.sha256(b"wrong").hexdigest(),
    }
    (tmp_path / "scene.asset.json").write_text(json.dumps(metadata), encoding="utf-8")
    mismatch = qa.inspect_scene_assets(manifest)
    assert any("SHA-256 does not match" in item for item in mismatch["errors"])


def test_generated_asset_accepts_valid_provenance_hash(tmp_path, monkeypatch):
    image = tmp_path / "scene.png"
    image.write_bytes(b"image")
    _mock_media(monkeypatch)
    metadata = {
        "provider": "comfyui-local", "human_review_required": True,
        "rights_confirmed": False, "checkpoint": "local-model.safetensors",
        "model_license": "Example license", "image_sha256": hashlib.sha256(b"image").hexdigest(),
    }
    (tmp_path / "scene.asset.json").write_text(json.dumps(metadata), encoding="utf-8")
    result = qa.inspect_scene_assets({
        "_manifest_dir": str(tmp_path), "aspect_ratio": "16:9",
        "scenes": [{
            "image": "scene.png", "asset_status": "generated_local_review_required",
            "asset_metadata": "scene.asset.json",
        }],
    })
    assert result["passed"] is True

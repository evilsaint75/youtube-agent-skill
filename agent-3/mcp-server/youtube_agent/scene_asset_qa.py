"""Bounded local validation of still-image scene assets and generated provenance."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from youtube_agent.local_media import find_media_binary

SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE_BYTES = 50 * 1024 * 1024
RATIO_TOLERANCE = 0.035


def inspect_scene_assets(project: dict[str, Any]) -> dict[str, Any]:
    """Decode and inspect each still image; verify generated-asset sidecar hashes.

    This checks file integrity and basic technical suitability only. It cannot
    judge editorial quality, factual accuracy, model rights, or commercial use.
    """
    base = Path(project.get("_manifest_dir", ".")).resolve()
    ratio = project.get("aspect_ratio", "16:9")
    ratios = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0}
    expected_ratio = ratios.get(ratio)
    scenes = project.get("scenes")
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    ffprobe, ffmpeg = find_media_binary("ffprobe"), find_media_binary("ffmpeg")
    if not ffprobe or not ffmpeg:
        return {"passed": False, "errors": ["FFmpeg and FFprobe are required for scene asset QA"],
                "warnings": [], "scenes": []}

    if not isinstance(scenes, list):
        return {"passed": False, "errors": ["scenes must be an array"], "warnings": [], "scenes": []}

    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            continue
        relative = scene.get("image")
        if not isinstance(relative, str) or not relative.strip():
            continue  # Manifest validation reports the missing path.
        path = (base / relative).resolve()
        scene_errors: list[str] = []
        scene_warnings: list[str] = []
        width = height = None
        if not path.is_relative_to(base):
            scene_errors.append("image path escapes the project directory")
        elif path.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
            scene_errors.append("unsupported image type; use PNG, JPEG or WebP")
        elif not path.is_file():
            scene_errors.append("image file is missing")
        else:
            size = path.stat().st_size
            if size <= 0:
                scene_errors.append("image file is empty")
            elif size > MAX_IMAGE_BYTES:
                scene_errors.append(f"image exceeds the {MAX_IMAGE_BYTES // (1024 * 1024)} MiB safety limit")
            else:
                try:
                    probe = subprocess.run(
                        [ffprobe, "-v", "error", "-select_streams", "v:0",
                         "-show_entries", "stream=codec_name,width,height",
                         "-of", "json", str(path)],
                        capture_output=True, text=True, check=False, timeout=30,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    probe = None
                    scene_errors.append(f"FFprobe execution failed: {exc}")
                try:
                    streams = json.loads(probe.stdout).get("streams", []) if probe.returncode == 0 else []
                except (json.JSONDecodeError, AttributeError):
                    streams = []
                if not streams:
                    scene_errors.append("FFprobe could not identify a decodable image stream")
                else:
                    width, height = int(streams[0].get("width", 0)), int(streams[0].get("height", 0))
                    if width < 1 or height < 1:
                        scene_errors.append("image dimensions are invalid")
                    elif expected_ratio and abs((width / height) / expected_ratio - 1) > RATIO_TOLERANCE:
                        scene_errors.append(
                            f"image aspect ratio {width}:{height} does not match project {ratio}"
                        )
                    if width < 720 or height < 405:
                        scene_warnings.append("image is below common 720p delivery dimensions")
                    try:
                        decode = subprocess.run(
                            [ffmpeg, "-v", "error", "-i", str(path), "-frames:v", "1",
                             "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-"],
                            capture_output=True, text=True, check=False, timeout=45,
                        )
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        decode = None
                        scene_errors.append(f"FFmpeg execution failed: {exc}")
                    if decode is None or decode.returncode != 0:
                        scene_errors.append("FFmpeg could not decode the image")
                    else:
                        stats = {}
                        for line in decode.stdout.splitlines() + decode.stderr.splitlines():
                            if "lavfi.signalstats." in line and "=" in line:
                                key, value = line.rsplit("=", 1)
                                try:
                                    stats[key.rsplit(".", 1)[-1]] = float(value.strip())
                                except ValueError:
                                    pass
                        if (
                            (stats.get("YAVG", 255) <= 2 or stats.get("YAVG", 0) >= 253)
                            and stats.get("YHIGH", 255) - stats.get("YLOW", 0) <= 2
                        ):
                            scene_errors.append("image appears to be a uniform black or white blank frame")

        asset_status = scene.get("asset_status")
        metadata_relative = scene.get("asset_metadata")
        if asset_status == "generated_local_review_required":
            if not isinstance(metadata_relative, str) or not metadata_relative.strip():
                scene_errors.append("generated image is missing its provenance sidecar path")
            else:
                metadata_path = (base / metadata_relative).resolve()
                if not metadata_path.is_relative_to(base) or not metadata_path.is_file():
                    scene_errors.append("generated image provenance sidecar is missing or unsafe")
                else:
                    try:
                        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        metadata = {}
                    if not isinstance(metadata, dict):
                        metadata = {}
                    if metadata.get("provider") != "comfyui-local":
                        scene_errors.append("generated image provenance provider is invalid")
                    if metadata.get("human_review_required") is not True:
                        scene_errors.append("generated image provenance must require human review")
                    if metadata.get("rights_confirmed") is not False:
                        scene_errors.append("generated image provenance must keep rights unconfirmed")
                    if not isinstance(metadata.get("checkpoint"), str) or not metadata.get("checkpoint"):
                        scene_errors.append("generated image provenance is missing checkpoint")
                    if not isinstance(metadata.get("model_license"), str) or not metadata.get("model_license"):
                        scene_errors.append("generated image provenance is missing model license")
                    if path.is_relative_to(base) and path.is_file() and isinstance(metadata.get("image_sha256"), str):
                        digest = hashlib.sha256(path.read_bytes()).hexdigest()
                        if digest != metadata["image_sha256"]:
                            scene_errors.append("generated image SHA-256 does not match provenance sidecar")
                    elif path.is_file():
                        scene_errors.append("generated image provenance is missing image SHA-256")
        item = {"scene_index": index, "image": relative, "passed": not scene_errors,
                "errors": scene_errors, "warnings": scene_warnings}
        if width is not None and height is not None:
            item["width"], item["height"] = width, height
        results.append(item)
        errors.extend(f"scene {index}: {message}" for message in scene_errors)
        warnings.extend(f"scene {index}: {message}" for message in scene_warnings)

    return {"passed": not errors, "errors": errors, "warnings": warnings,
            "scenes": results,
            "note": "Technical integrity checks only; human visual, factual and rights review remains mandatory."}

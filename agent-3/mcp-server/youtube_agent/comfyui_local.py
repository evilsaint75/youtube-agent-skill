"""Local ComfyUI image generation over its loopback-only API.

No cloud provider, remote API, paid service, or fallback is used. Generated
assets remain subject to model-license and human rights review.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any
from uuid import uuid4

DEFAULT_COMFY_URL = "http://127.0.0.1:8188"
DEFAULT_CHECKPOINT = "v1-5-pruned-emaonly-fp16.safetensors"
MODEL_LICENSE = "CreativeML OpenRAIL-M"
MODEL_LICENSE_URL = "https://huggingface.co/Comfy-Org/stable-diffusion-1.5"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ComfyLocalError(RuntimeError):
    """Local ComfyUI is unavailable or image generation failed."""


def _local_url(base_url: str) -> str:
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(base_url)
        port = parsed.port
    except ValueError as exc:
        raise ComfyLocalError("ComfyUI URL contains an invalid port") from exc
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or port != 8188
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ComfyLocalError("ComfyUI URL must be the local loopback service on port 8188")
    return DEFAULT_COMFY_URL


def _request_json(
    url: str, *, method: str = "GET", payload: dict[str, Any] | None = None,
    timeout: int = 10,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method=method,
    )
    try:
        # _local_url() rejects every non-loopback host before callers reach here.
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise ComfyLocalError(f"ComfyUI local API request failed: {exc}") from exc
    if not isinstance(result, dict):
        raise ComfyLocalError("ComfyUI returned an unexpected response")
    return result


def comfy_local_status(base_url: str = DEFAULT_COMFY_URL) -> dict[str, Any]:
    """Check the local ComfyUI API, GPU memory and installed checkpoint names."""
    base_url = _local_url(base_url)
    stats = _request_json(f"{base_url}/api/system_stats")
    system = stats.get("system", {})
    devices = stats.get("devices", [])
    checkpoints: list[str] = []
    try:
        info = _request_json(f"{base_url}/api/object_info/CheckpointLoaderSimple")
        node = info.get("CheckpointLoaderSimple", {})
        required = node.get("input", {}).get("required", {})
        names = required.get("ckpt_name", [])
        if names and isinstance(names[0], list):
            checkpoints = [str(name) for name in names[0]]
    except ComfyLocalError:
        checkpoints = []
    return {
        "available": True,
        "provider": "comfyui-local",
        "base_url": base_url,
        "comfyui_version": system.get("comfyui_version"),
        "python_version": system.get("python_version"),
        "devices": devices,
        "checkpoints": checkpoints,
        "default_checkpoint_available": DEFAULT_CHECKPOINT in checkpoints,
        "incremental_cost": 0,
        "cloud_fallback": False,
    }


def _safe_project_asset_path(project_root: str | Path, relative_path: str) -> Path:
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise ComfyLocalError("project_root must be an existing directory")
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ComfyLocalError("output_path must be a non-empty relative path")
    relative = Path(relative_path)
    windows_path = PureWindowsPath(relative_path)
    if relative.is_absolute() or windows_path.is_absolute() or windows_path.drive or ".." in relative.parts or ".." in windows_path.parts:
        raise ComfyLocalError("output_path must remain inside the project directory")
    output = (root / relative).resolve()
    if not output.is_relative_to(root):
        raise ComfyLocalError("output_path escapes the project directory")
    if output.suffix.lower() != ".png":
        raise ComfyLocalError("local ComfyUI scene assets must use the .png extension")
    return output


def _workflow(
    checkpoint: str, prompt: str, negative_prompt: str, *,
    width: int, height: int, seed: int, steps: int, cfg: float,
) -> dict[str, Any]:
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": checkpoint},
        },
        "2": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["1", 1]},
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["1", 1]},
        },
        "4": {
            "class_type": "EmptyLatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                "latent_image": ["4", 0], "seed": seed, "steps": steps,
                "cfg": cfg, "sampler_name": "euler", "scheduler": "normal",
                "denoise": 1.0,
            },
        },
        "6": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
        },
        "7": {
            "class_type": "SaveImage",
            "inputs": {"images": ["6", 0], "filename_prefix": "youtube_agent3"},
        },
    }


def _checkpoint_sha256(checkpoint: str) -> str | None:
    """Hash the actual local checkpoint when its configured model directory is known."""
    candidates: list[Path] = []
    configured = os.environ.get("COMFYUI_MODELS_DIR")
    if configured:
        candidates.append(Path(configured).expanduser() / "checkpoints" / checkpoint)
        candidates.append(Path(configured).expanduser() / checkpoint)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        candidates.append(
            Path(os.environ["LOCALAPPDATA"])
            / "Comfy-Desktop" / "ComfyUI-Shared" / "models" / "checkpoints" / checkpoint
        )
    for path in candidates:
        if path.is_file():
            with path.open("rb") as handle:
                return hashlib.file_digest(handle, "sha256").hexdigest()
    return None


def generate_local_image(
    *, project_root: str | Path, output_path: str,
    prompt: str, checkpoint: str = DEFAULT_CHECKPOINT,
    negative_prompt: str = "text, watermark, logo, subtitles, low quality, blurry, distorted anatomy",
    width: int = 512, height: int = 512, seed: int = -1,
    steps: int = 20, cfg: float = 7.0,
    timeout_seconds: int = 600, base_url: str = DEFAULT_COMFY_URL,
) -> dict[str, Any]:
    """Generate one PNG using only a local ComfyUI server and a local checkpoint."""
    base_url = _local_url(base_url)
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 2000:
        raise ComfyLocalError("prompt must contain 1-2000 characters")
    if not isinstance(negative_prompt, str) or len(negative_prompt) > 1000:
        raise ComfyLocalError("negative_prompt must be at most 1000 characters")
    if checkpoint != DEFAULT_CHECKPOINT:
        raise ComfyLocalError(
            "Only the installed Stable Diffusion 1.5 checkpoint is enabled until another "
            "model's license and provenance are explicitly registered"
        )
    if (
        isinstance(width, bool) or isinstance(height, bool)
        or not isinstance(width, int) or not isinstance(height, int)
        or width < 256 or height < 256 or width > 768 or height > 768
        or width % 8 or height % 8 or width * height > 589_824
    ):
        raise ComfyLocalError("width/height must be multiples of 8, 256-768, and <=589824 pixels")
    if isinstance(steps, bool) or not isinstance(steps, int) or not 10 <= steps <= 30:
        raise ComfyLocalError("steps must be an integer from 10 to 30")
    if not isinstance(cfg, (int, float)) or isinstance(cfg, bool) or not 1 <= cfg <= 12:
        raise ComfyLocalError("cfg must be between 1 and 12")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < -1 or seed > 2**64 - 1:
        raise ComfyLocalError("seed must be -1 or an unsigned 64-bit integer")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 30 <= timeout_seconds <= 1800:
        raise ComfyLocalError("timeout_seconds must be between 30 and 1800")

    output = _safe_project_asset_path(project_root, output_path)
    status = comfy_local_status(base_url)
    if checkpoint not in status["checkpoints"]:
        raise ComfyLocalError(
            f"Checkpoint {checkpoint!r} is not installed. Available checkpoints: "
            f"{status['checkpoints']}"
        )

    actual_seed = secrets.randbelow(2**63) if seed == -1 else seed
    client_id = str(uuid4())
    queued = _request_json(
        f"{base_url}/api/prompt",
        method="POST",
        payload={
            "prompt": _workflow(
                checkpoint, prompt.strip(), negative_prompt,
                width=width, height=height, seed=actual_seed, steps=steps, cfg=float(cfg),
            ),
            "client_id": client_id,
        },
        timeout=30,
    )
    prompt_id = queued.get("prompt_id")
    if not isinstance(prompt_id, str) or not prompt_id:
        raise ComfyLocalError(f"ComfyUI did not queue the workflow: {queued}")

    deadline = time.monotonic() + timeout_seconds
    entry: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        history = _request_json(f"{base_url}/api/history/{urllib.parse.quote(prompt_id)}", timeout=15)
        candidate = history.get(prompt_id)
        if candidate:
            entry = candidate
            status_data = candidate.get("status", {})
            if status_data.get("status_str") == "error":
                raise ComfyLocalError(f"ComfyUI generation failed: {status_data.get('messages', [])}")
            if status_data.get("completed") or status_data.get("status_str") == "success":
                break
        time.sleep(1)
    else:
        raise ComfyLocalError(
            f"Timed out waiting for local ComfyUI prompt {prompt_id}; it may still be running"
        )

    if entry is None:
        raise ComfyLocalError("ComfyUI completed without a history record")
    images: list[dict[str, Any]] = []
    for node_output in entry.get("outputs", {}).values():
        images.extend(node_output.get("images", []))
    if not images:
        raise ComfyLocalError("ComfyUI completed but returned no saved images")
    image_info = images[0]
    query = urllib.parse.urlencode({
        "filename": image_info.get("filename", ""),
        "subfolder": image_info.get("subfolder", ""),
        "type": image_info.get("type", "output"),
    })
    request = urllib.request.Request(f"{base_url}/api/view?{query}")
    try:
        # base_url is normalized to the fixed loopback URL at function entry.
        with urllib.request.urlopen(request, timeout=60) as response:  # nosec B310
            image_bytes = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ComfyLocalError(f"Could not retrieve generated image from local ComfyUI: {exc}") from exc
    if not image_bytes.startswith(PNG_SIGNATURE):
        raise ComfyLocalError("ComfyUI output was not a valid PNG image")

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(image_bytes)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    image_hash = hashlib.sha256(image_bytes).hexdigest()
    model_hash = _checkpoint_sha256(checkpoint)

    metadata = {
        "provider": "comfyui-local",
        "incremental_cost": 0,
        "hosted_fallback": False,
        "comfyui_version": status.get("comfyui_version"),
        "checkpoint": checkpoint,
        "checkpoint_sha256": model_hash,
        "model_license": MODEL_LICENSE,
        "model_license_url": MODEL_LICENSE_URL,
        "prompt": prompt.strip(),
        "negative_prompt": negative_prompt,
        "seed": actual_seed,
        "steps": steps,
        "cfg": float(cfg),
        "width": width,
        "height": height,
        "generated_at": datetime.now(UTC).isoformat(),
        "image_sha256": image_hash,
        "human_review_required": True,
        "rights_confirmed": False,
        "note": "Locally generated asset. Check model license restrictions and review output before commercial use.",
    }
    sidecar = output.with_suffix(".asset.json")
    sidecar.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(output),
        "metadata": str(sidecar),
        "prompt_id": prompt_id,
        "checkpoint": checkpoint,
        "checkpoint_sha256": model_hash,
        "model_license": MODEL_LICENSE,
        "seed": actual_seed,
        "width": width,
        "height": height,
        "image_sha256": image_hash,
        "incremental_cost": 0,
        "hosted_fallback": False,
        "rights_confirmed": False,
        "human_review_required": True,
    }


def generate_manifest_scene_image(
    *, project_path: str | Path, scene_index: int, prompt: str = "",
    checkpoint: str = DEFAULT_CHECKPOINT, negative_prompt: str = (
        "text, watermark, logo, subtitles, low quality, blurry, distorted anatomy"
    ),
    width: int | None = None, height: int | None = None, seed: int = -1,
    steps: int = 20, cfg: float = 7.0, timeout_seconds: int = 600,
) -> dict[str, Any]:
    """Generate one scene image, then update its project manifest and provenance."""
    manifest_path = Path(project_path).expanduser().resolve()
    if not manifest_path.is_file() or manifest_path.suffix.lower() != ".json":
        raise ComfyLocalError("project_path must point to an existing JSON manifest")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ComfyLocalError(f"Could not read project manifest: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("scenes"), list):
        raise ComfyLocalError("Project manifest must contain a scenes array")
    if isinstance(scene_index, bool) or not isinstance(scene_index, int):
        raise ComfyLocalError("scene_index must be a 1-based integer")
    if not 1 <= scene_index <= len(manifest["scenes"]):
        raise ComfyLocalError("scene_index is outside the manifest scene range")
    scene = manifest["scenes"][scene_index - 1]
    if not isinstance(scene, dict):
        raise ComfyLocalError("Selected manifest scene must be an object")

    actual_prompt = prompt.strip() if isinstance(prompt, str) else ""
    if not actual_prompt:
        actual_prompt = scene.get("visual_prompt", "")
    if not isinstance(actual_prompt, str) or not actual_prompt.strip():
        raise ComfyLocalError("Supply a prompt or ensure the selected scene has visual_prompt")

    aspect_ratio = manifest.get("aspect_ratio", "16:9")
    dimensions = {"16:9": (768, 432), "9:16": (432, 768), "1:1": (512, 512)}
    if aspect_ratio not in dimensions:
        raise ComfyLocalError("Manifest aspect_ratio must be 16:9, 9:16 or 1:1")
    if width is None and height is None:
        width, height = dimensions[aspect_ratio]
    elif width is None or height is None:
        raise ComfyLocalError("Specify both width and height, or leave both unset for aspect-ratio defaults")

    current_image = scene.get("image") or f"assets/scene_{scene_index:03d}.png"
    if not isinstance(current_image, str):
        raise ComfyLocalError("Selected scene image path must be text")
    relative_output = Path(current_image)
    if relative_output.is_absolute() or ".." in relative_output.parts:
        raise ComfyLocalError("Existing scene image path must remain inside the project directory")
    relative_output = relative_output.with_suffix(".png")
    output_path = relative_output.as_posix()

    result = generate_local_image(
        project_root=manifest_path.parent,
        output_path=output_path,
        prompt=actual_prompt,
        checkpoint=checkpoint,
        negative_prompt=negative_prompt,
        width=width,
        height=height,
        seed=seed,
        steps=steps,
        cfg=cfg,
        timeout_seconds=timeout_seconds,
    )

    scene["image"] = output_path
    scene["asset_status"] = "generated_local_review_required"
    # Adding a new visual asset invalidates any earlier project-wide rights attestation.
    manifest["rights_confirmed"] = False
    scene["asset_metadata"] = str(Path(result["metadata"]).relative_to(manifest_path.parent).as_posix())
    scene["source_note"] = (
        f"AI-generated locally with ComfyUI; checkpoint {checkpoint}; "
        f"model license {MODEL_LICENSE}; see {scene['asset_metadata']}. "
        "Human review required; rights are not confirmed."
    )
    planning = manifest.setdefault("planning", {})
    if isinstance(planning, dict):
        planning["asset_generation"] = "comfyui_local_per_scene"
        planning["operator_review_required"] = True
    temporary = manifest_path.with_name(f".{manifest_path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        temporary.replace(manifest_path)
    finally:
        temporary.unlink(missing_ok=True)

    result["manifest_path"] = str(manifest_path)
    result["scene_index"] = scene_index
    result["scene_count"] = len(manifest["scenes"])
    result["aspect_ratio"] = aspect_ratio
    result["rights_confirmed"] = False
    return result


def generate_manifest_scene_images(
    *, project_path: str | Path, scene_indices: list[int] | None = None,
    checkpoint: str = DEFAULT_CHECKPOINT, negative_prompt: str = (
        "text, watermark, logo, subtitles, low quality, blurry, distorted anatomy"
    ),
    width: int | None = None, height: int | None = None, steps: int = 20,
    cfg: float = 7.0, timeout_seconds_per_scene: int = 600,
    skip_existing: bool = True,
) -> dict[str, Any]:
    """Generate selected or all scene stills sequentially, stopping safely on error.

    Completed scenes are committed to the manifest one at a time. If a later
    scene fails, earlier completed assets remain recorded and the response
    reports the exact partial state for a safe retry.
    """
    manifest_path = Path(project_path).expanduser().resolve()
    if not manifest_path.is_file() or manifest_path.suffix.lower() != ".json":
        raise ComfyLocalError("project_path must point to an existing JSON manifest")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ComfyLocalError(f"Could not read project manifest: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("scenes"), list):
        raise ComfyLocalError("Project manifest must contain a scenes array")
    scenes = manifest["scenes"]
    if not scenes:
        raise ComfyLocalError("Project manifest contains no scenes")
    if len(scenes) > 30:
        raise ComfyLocalError("Batch generation is limited to 30 scenes per run")
    if not isinstance(skip_existing, bool):
        raise ComfyLocalError("skip_existing must be a boolean")

    if scene_indices is None:
        selected = list(range(1, len(scenes) + 1))
    else:
        if not isinstance(scene_indices, list) or not scene_indices:
            raise ComfyLocalError("scene_indices must be a non-empty list or omitted for all scenes")
        if len(scene_indices) > 30 or any(
            isinstance(index, bool) or not isinstance(index, int)
            or not 1 <= index <= len(scenes) for index in scene_indices
        ):
            raise ComfyLocalError("Every scene index must be a valid 1-based scene number")
        if len(set(scene_indices)) != len(scene_indices):
            raise ComfyLocalError("scene_indices must not contain duplicates")
        selected = list(scene_indices)

    output_paths: list[str] = []
    for index in selected:
        scene = scenes[index - 1]
        if not isinstance(scene, dict):
            raise ComfyLocalError(f"Scene {index} must be an object")
        image = scene.get("image") or f"assets/scene_{index:03d}.png"
        if not isinstance(image, str) or not image.strip():
            raise ComfyLocalError(f"Scene {index} image path must be non-empty text")
        relative = Path(image)
        if relative.is_absolute() or ".." in relative.parts:
            raise ComfyLocalError(f"Scene {index} image path escapes the project")
        normalized = relative.with_suffix(".png").as_posix().casefold()
        if normalized in output_paths:
            raise ComfyLocalError("Selected scenes must not share an image output path")
        output_paths.append(normalized)

    completed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failed: dict[str, Any] | None = None
    for index in selected:
        # Re-read the manifest because the single-scene operation atomically updates it.
        current = json.loads(manifest_path.read_text(encoding="utf-8"))
        scene = current["scenes"][index - 1]
        if not isinstance(scene, dict):
            failed = {"scene_index": index, "error": "Selected scene must be an object"}
            break
        existing = scene.get("image")
        if skip_existing and isinstance(existing, str) and existing.strip():
            existing_path = Path(existing)
            if existing_path.is_absolute() or ".." in existing_path.parts:
                failed = {"scene_index": index, "error": "Existing scene path escapes the project"}
                break
            resolved = (manifest_path.parent / existing_path).resolve()
            if not resolved.is_relative_to(manifest_path.parent):
                failed = {"scene_index": index, "error": "Existing scene path escapes the project"}
                break
            if resolved.is_file():
                skipped.append({
                    "scene_index": index,
                    "image": existing,
                    "reason": "image_file_already_exists",
                })
                continue
        try:
            result = generate_manifest_scene_image(
                project_path=manifest_path,
                scene_index=index,
                checkpoint=checkpoint,
                negative_prompt=negative_prompt,
                width=width,
                height=height,
                steps=steps,
                cfg=cfg,
                timeout_seconds=timeout_seconds_per_scene,
            )
            completed.append(result)
        except (ComfyLocalError, OSError, ValueError) as exc:
            failed = {"scene_index": index, "error": str(exc)}
            break

    final_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    total = len(selected)
    finished = len(completed) + len(skipped)
    return {
        "status": "failed" if failed and not completed else (
            "partial" if failed else "completed"
        ),
        "project_path": str(manifest_path),
        "selected_scene_indices": selected,
        "scene_count": len(final_manifest["scenes"]),
        "completed_count": len(completed),
        "skipped_count": len(skipped),
        "failed_scene": failed,
        "results": completed,
        "skipped": skipped,
        "progress": {"finished": finished, "selected": total},
        "incremental_cost": 0,
        "hosted_fallback": False,
        "rights_confirmed": final_manifest.get("rights_confirmed") is True,
        "human_review_required": True,
        "note": "Every generated asset requires operator review; image generation never confirms rights.",
    }

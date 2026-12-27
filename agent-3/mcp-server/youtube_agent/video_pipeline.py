"""Local faceless-video assembly pipeline.

Assembles operator-supplied, rights-cleared stills and narration into an MP4.
It does not generate media, download assets, or publish to YouTube.
"""
from __future__ import annotations
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SUPPORTED_ASPECT_RATIOS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}

class VideoProjectError(ValueError):
    """Invalid manifest, assets, or render environment."""

@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    def to_dict(self) -> dict[str, Any]:
        return {"valid": self.valid, "errors": list(self.errors), "warnings": list(self.warnings)}

def load_project(path: str | Path) -> dict[str, Any]:
    project_path = Path(path).expanduser().resolve()
    try:
        project = json.loads(project_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VideoProjectError(f"Cannot read project JSON: {exc}") from exc
    if not isinstance(project, dict):
        raise VideoProjectError("Project manifest must be a JSON object")
    project["_manifest_dir"] = str(project_path.parent)
    return project

def validate_project(project: dict[str, Any]) -> ValidationReport:
    errors: list[str] = []
    warnings: list[str] = []
    base = Path(project.get("_manifest_dir", ".")).resolve()
    if not isinstance(project.get("title"), str) or not project["title"].strip():
        errors.append("title must be a non-empty string")
    ratio = project.get("aspect_ratio", "16:9")
    if ratio not in SUPPORTED_ASPECT_RATIOS:
        errors.append("aspect_ratio must be one of: 16:9, 9:16, 1:1")
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        errors.append("scenes must be a non-empty array")
        scenes = []
    total = 0.0
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            errors.append(f"scene {index} must be an object")
            continue
        image = scene.get("image")
        if not isinstance(image, str) or not image.strip():
            errors.append(f"scene {index}: image path is required")
        else:
            path = (base / image).resolve()
            if not path.is_relative_to(base):
                errors.append(f"scene {index}: image path escapes the project directory")
            elif not path.is_file():
                errors.append(f"scene {index}: image file not found: {image}")
        duration = scene.get("duration_seconds")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration <= 0:
            errors.append(f"scene {index}: duration_seconds must be greater than zero")
        else:
            total += float(duration)
        audio = scene.get("audio")
        if audio:
            if not isinstance(audio, str):
                errors.append(f"scene {index}: audio must be a relative file path")
            else:
                path = (base / audio).resolve()
                if not path.is_relative_to(base):
                    errors.append(f"scene {index}: audio path escapes the project directory")
                elif not path.is_file():
                    errors.append(f"scene {index}: audio file not found: {audio}")
        if not scene.get("source_note"):
            warnings.append(f"scene {index}: add source_note / rights provenance before publishing")
    if total:
        warnings.append(f"Estimated runtime: {int(total // 60)}m {int(total % 60)}s")
    if not project.get("rights_confirmed", False):
        warnings.append("Rights are not confirmed; do not publish until every asset is cleared.")
    return ValidationReport(not errors, tuple(errors), tuple(warnings))

def render_project(project_path: str | Path, output_path: str | Path) -> dict[str, Any]:
    """Render still-image scenes with optional per-scene narration via FFmpeg."""
    project_file = Path(project_path).expanduser().resolve()
    project = load_project(project_file)
    report = validate_project(project)
    if not report.valid:
        raise VideoProjectError("; ".join(report.errors))
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise VideoProjectError("FFmpeg was not found. Install FFmpeg and retry.")
    base = Path(project["_manifest_dir"])
    width, height = SUPPORTED_ASPECT_RATIOS[project.get("aspect_ratio", "16:9")]
    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    work = output.parent / f".{output.stem}_render"
    work.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    try:
        for index, scene in enumerate(project["scenes"], start=1):
            image = (base / scene["image"]).resolve()
            duration = float(scene["duration_seconds"])
            clip = work / f"scene_{index:04d}.mp4"
            args = [ffmpeg, "-y", "-loop", "1", "-framerate", "30", "-i", str(image)]
            audio = scene.get("audio")
            if audio:
                args += ["-i", str((base / audio).resolve())]
            else:
                args += ["-f", "lavfi", "-t", str(duration), "-i",
                         "anullsrc=channel_layout=stereo:sample_rate=48000"]
            vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                  f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p")
            args += ["-vf", vf, "-t", str(duration), "-r", "30", "-c:v", "libx264"]
            args += ["-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac",
                     "-ar", "48000", "-ac", "2", "-af", "aresample=48000,apad",
                     "-movflags", "+faststart", str(clip)]
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            if result.returncode:
                raise VideoProjectError(f"FFmpeg failed on scene {index}: {result.stderr[-1200:]}")
            clips.append(clip)
        concat_file = work / "concat.txt"
        concat_file.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
        result = subprocess.run(
            [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
             "-c", "copy", "-movflags", "+faststart", str(output)],
            capture_output=True, text=True, check=False)
        if result.returncode:
            raise VideoProjectError(f"FFmpeg concat failed: {result.stderr[-1200:]}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"output": str(output), "title": project["title"], "scene_count": len(clips),
            "aspect_ratio": project.get("aspect_ratio", "16:9"),
            "rights_confirmed": bool(project.get("rights_confirmed", False)),
            "validation": report.to_dict(), "published": False}

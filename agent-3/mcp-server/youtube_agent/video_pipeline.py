"""Local faceless-video assembly pipeline.

Assembles operator-supplied, rights-cleared stills and narration into an MP4.
It does not generate media, download assets, or publish to YouTube.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from youtube_agent.claims import assess_project_claim_readiness
from youtube_agent.local_media import find_media_binary
from youtube_agent.scene_asset_qa import inspect_scene_assets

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
    narration_audio = project.get("narration_audio")
    if narration_audio is not None:
        if not isinstance(narration_audio, str) or not narration_audio.strip():
            errors.append("narration_audio must be a relative audio file path")
        else:
            narration_path = (base / narration_audio).resolve()
            if not narration_path.is_relative_to(base):
                errors.append("narration_audio path escapes the project directory")
            elif not narration_path.is_file():
                errors.append(f"narration audio file not found: {narration_audio}")
    normalization = project.get("audio_normalization", "loudnorm")
    if normalization not in {"loudnorm", "none"}:
        errors.append("audio_normalization must be 'loudnorm' or 'none'")
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        errors.append("scenes must be a non-empty array")
        scenes = []
    transition_seconds = project.get("transition_seconds", 0)
    if (not isinstance(transition_seconds, (int, float))
            or isinstance(transition_seconds, bool) or not math.isfinite(transition_seconds)
            or transition_seconds < 0):
        errors.append("transition_seconds must be a number greater than or equal to zero")
    elif transition_seconds > 0:
        if not isinstance(scenes, list) or len(scenes) < 2:
            errors.append("transition_seconds requires at least two scenes")
        else:
            scene_durations = [
                scene.get("duration_seconds") for scene in scenes if isinstance(scene, dict)
            ]
            if (len(scene_durations) == len(scenes)
                    and all(isinstance(value, (int, float)) and not isinstance(value, bool)
                            and value > 0 for value in scene_durations)
                    and any(transition_seconds >= min(scene_durations[i], scene_durations[i + 1])
                            for i in range(len(scene_durations) - 1))):
                errors.append("transition_seconds must be shorter than every adjacent scene")
    asset_qa = inspect_scene_assets(project)
    errors.extend(asset_qa["errors"])
    warnings.extend(asset_qa["warnings"])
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
    if narration_audio is not None and any(
        isinstance(scene, dict) and scene.get("audio") for scene in scenes
    ):
        errors.append("narration_audio cannot be combined with per-scene audio tracks")
    if total:
        warnings.append(f"Estimated runtime: {int(total // 60)}m {int(total % 60)}s")
    subtitles = project.get("subtitles")
    if subtitles is not None:
        if not isinstance(subtitles, str) or not subtitles.strip():
            errors.append("subtitles must be a relative SRT file path")
        else:
            subtitle_path = (base / subtitles).resolve()
            if not subtitle_path.is_relative_to(base):
                errors.append("subtitles path escapes the project directory")
            elif not subtitle_path.is_file():
                errors.append(f"subtitle file not found: {subtitles}")
            elif subtitle_path.suffix.lower() != ".srt":
                errors.append("subtitles must reference an .srt file")
    verify_captions = project.get("verify_caption_transcript", False)
    if not isinstance(verify_captions, bool):
        errors.append("verify_caption_transcript must be a boolean")
    max_caption_wer = project.get("max_caption_word_error_rate", 0.25)
    if (
        isinstance(max_caption_wer, bool)
        or not isinstance(max_caption_wer, (int, float))
        or not math.isfinite(max_caption_wer)
        or not 0.0 <= max_caption_wer <= 1.0
    ):
        errors.append("max_caption_word_error_rate must be a number from 0 to 1")
    elif verify_captions:
        narration_parts = [
            scene.get("narration_text", "").strip()
            for scene in scenes if isinstance(scene, dict)
            and isinstance(scene.get("narration_text"), str)
        ]
        if len(narration_parts) != len(scenes) or not narration_parts:
            errors.append(
                "caption transcript verification requires narration_text on every scene"
            )
        elif not isinstance(subtitles, str) or not subtitles.strip():
            errors.append("caption transcript verification requires an SRT subtitles file")
        else:
            subtitle_path = (base / subtitles).resolve()
            if subtitle_path.is_relative_to(base) and subtitle_path.is_file():
                from youtube_agent.caption_verification import (
                    CaptionVerificationError,
                    verify_caption_transcript,
                )
                try:
                    caption_report = verify_caption_transcript(
                        " ".join(narration_parts), subtitle_path,
                        max_word_error_rate=float(max_caption_wer),
                    )
                except CaptionVerificationError as exc:
                    errors.append(f"caption transcript verification failed: {exc}")
                else:
                    if not caption_report["passed"]:
                        errors.append(
                            "caption transcript word error rate "
                            f"{caption_report['word_error_rate']:.1%} exceeds "
                            f"{caption_report['maximum_word_error_rate']:.1%}"
                        )
                    else:
                        warnings.append(
                            "Caption transcript lexical check passed "
                            f"(WER {caption_report['word_error_rate']:.1%}); "
                            "semantic accuracy is not established."
                        )
    if not isinstance(project.get("burn_subtitles", False), bool):
        errors.append("burn_subtitles must be a boolean")
    if project.get("burn_subtitles", False) and not subtitles:
        errors.append("burn_subtitles requires a subtitles SRT file")
    if not isinstance(project.get("rights_confirmed", False), bool):
        errors.append("rights_confirmed must be a boolean")
    intended_use = project.get("intended_use")
    if intended_use is not None and (not isinstance(intended_use, str) or intended_use not in {"monetized_youtube", "noncommercial_youtube", "personal_only", "unknown"}):
        errors.append("intended_use must be monetized_youtube, noncommercial_youtube, personal_only or unknown")
    claim_review = project.get("claim_review")
    if claim_review is not None:
        if not isinstance(claim_review, dict):
            errors.append("claim_review must be an object")
        else:
            for field in ("channel_id", "project_id"):
                if not isinstance(claim_review.get(field), str) or not claim_review[field].strip():
                    errors.append(f"claim_review.{field} must be a non-empty string")
            claim_ids = claim_review.get("claim_ids")
            if not isinstance(claim_ids, list) or any(
                not isinstance(item, str) or not item.strip() for item in claim_ids
            ):
                errors.append("claim_review.claim_ids must be an array of non-empty strings")
            elif len(set(claim_ids)) != len(claim_ids):
                errors.append("claim_review.claim_ids must not contain duplicates")
            if "no_factual_claims_confirmed" in claim_review and not isinstance(
                claim_review["no_factual_claims_confirmed"], bool
            ):
                errors.append("claim_review.no_factual_claims_confirmed must be a boolean")
    if project.get("rights_confirmed") is not True:
        warnings.append("Rights are not confirmed; do not publish until every asset is cleared.")
    return ValidationReport(not errors, tuple(errors), tuple(warnings))

def assess_approval_readiness(
    project: dict[str, Any],
    quality_report: dict[str, Any],
    claim_review_status: dict[str, Any] | None = None,
    asset_review_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fail closed unless rights, captions, claim review and automated media QA pass."""
    blockers: list[str] = []
    if project.get("rights_confirmed") is not True:
        blockers.append("Rights have not been confirmed by the operator")
    if not project.get("subtitles"):
        blockers.append("No subtitle file is attached")
    if claim_review_status is None or not claim_review_status.get("ready", False):
        if claim_review_status and claim_review_status.get("blockers"):
            blockers.extend(claim_review_status["blockers"])
        else:
            blockers.append("Factual claims have not passed the claim-ledger review gate")
    if asset_review_status is None or not asset_review_status.get("ready", False):
        if asset_review_status and asset_review_status.get("blockers"):
            blockers.extend(asset_review_status["blockers"])
        else:
            blockers.append("Per-scene visual review and rights ledger has not passed")
    if not quality_report.get("passed", False):
        blockers.append("Automated video quality checks did not pass")
    return {"ready": not blockers, "blockers": blockers,
            "claim_review": claim_review_status,
            "asset_review": asset_review_status,
            "note": "Readiness is advisory and does not publish or approve a video automatically."}


def _subtitle_filter_path(path: Path) -> str:
    """Escape a local path for FFmpeg's subtitles filter argument."""
    value = path.as_posix()
    for char in ("\\", ":", "'", ",", "[", "]"):
        value = value.replace(char, "\\" + char)
    return value

def _build_crossfade_filter(scene_durations: list[float], transition_seconds: float) -> str:
    """Build chained video and audio crossfades for equally encoded scene clips."""
    if len(scene_durations) < 2 or transition_seconds <= 0:
        raise ValueError("Crossfades require at least two scenes and a positive duration")
    video_label = "[0:v]"
    audio_label = "[0:a]"
    graph: list[str] = []
    elapsed = 0.0
    for index, _scene_duration in enumerate(scene_durations[1:], start=1):
        elapsed += scene_durations[index - 1]
        offset = elapsed - transition_seconds * index
        next_video = f"[v{index}]"
        next_audio = f"[a{index}]"
        graph.append(
            f"{video_label}[{index}:v]xfade=transition=fade:"
            f"duration={transition_seconds:.3f}:offset={offset:.3f}{next_video}"
        )
        graph.append(
            f"{audio_label}[{index}:a]acrossfade=d={transition_seconds:.3f}:"
            f"c1=tri:c2=tri{next_audio}"
        )
        video_label, audio_label = next_video, next_audio
    pad_duration = transition_seconds * (len(scene_durations) - 1)
    graph.append(
        f"{video_label}tpad=stop_mode=clone:stop_duration={pad_duration:.3f}[vout]"
    )
    graph.append(f"{audio_label}apad=pad_dur={pad_duration:.3f}[aout]")
    return ";".join(graph)


def render_project(
    project_path: str | Path,
    output_path: str | Path,
    claim_store: Any | None = None,
    tenant_id: str = "default",
) -> dict[str, Any]:
    """Render scenes, attach or burn SRT subtitles, and run automated media QA."""
    project_file = Path(project_path).expanduser().resolve()
    project = load_project(project_file)
    report = validate_project(project)
    if not report.valid:
        raise VideoProjectError("; ".join(report.errors))
    ffmpeg = find_media_binary("ffmpeg")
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
            if audio and not project.get("narration_audio"):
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
        transition_seconds = float(project.get("transition_seconds", 0))
        if transition_seconds > 0:
            transition_args = [ffmpeg, "-y"]
            for clip in clips:
                transition_args += ["-i", str(clip)]
            durations = [float(scene["duration_seconds"]) for scene in project["scenes"]]
            transition_args += [
                "-filter_complex", _build_crossfade_filter(durations, transition_seconds),
                "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart", str(output),
            ]
            result = subprocess.run(transition_args, capture_output=True, text=True, check=False)
            if result.returncode:
                raise VideoProjectError(
                    f"FFmpeg crossfade render failed: {result.stderr[-1200:]}"
                )
        else:
            concat_file = work / "concat.txt"
            concat_file.write_text(
                "".join("file '" + p.as_posix() + "'\n" for p in clips), encoding="utf-8"
            )
            result = subprocess.run(
                [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
                 "-c", "copy", "-movflags", "+faststart", str(output)],
                capture_output=True, text=True, check=False)
            if result.returncode:
                raise VideoProjectError(f"FFmpeg concat failed: {result.stderr[-1200:]}")
        narration_audio = project.get("narration_audio")
        if narration_audio:
            total_duration = sum(float(scene["duration_seconds"]) for scene in project["scenes"])
            muxed = output.with_name(f".{output.stem}.narrated{output.suffix}")
            audio_filter = "loudnorm=I=-16:TP=-1.5:LRA=11" if project.get(
                "audio_normalization", "loudnorm"
            ) == "loudnorm" else "anull"
            try:
                mux_result = subprocess.run(
                    [ffmpeg, "-y", "-i", str(output), "-i", str((base / narration_audio).resolve()),
                     "-map", "0:v:0", "-map", "1:a:0", "-af", f"aresample=48000,{audio_filter},apad",
                     "-t", f"{total_duration:.3f}", "-c:v", "copy", "-c:a", "aac",
                     "-b:a", "192k", "-ar", "48000", "-ac", "2",
                     "-movflags", "+faststart", str(muxed)],
                    capture_output=True, text=True, check=False)
                if mux_result.returncode:
                    muxed.unlink(missing_ok=True)
                    raise VideoProjectError(
                        f"Narration mux/normalization failed: {mux_result.stderr[-1200:]}"
                    )
                muxed.replace(output)
            except Exception:
                muxed.unlink(missing_ok=True)
                raise
        subtitle_sidecar: str | None = None
        if project.get("subtitles"):
            subtitle_source = (base / project["subtitles"]).resolve()
            sidecar = output.with_suffix(".srt")
            if subtitle_source != sidecar:
                shutil.copy2(subtitle_source, sidecar)
            subtitle_sidecar = str(sidecar)
            if project.get("burn_subtitles", False):
                burned = output.with_name(f"{output.stem}.subtitled{output.suffix}")
                subtitle_filter = f"subtitles=filename='{_subtitle_filter_path(sidecar)}'"
                try:
                    burn_result = subprocess.run(
                        [ffmpeg, "-y", "-i", str(output), "-vf", subtitle_filter,
                         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                         "-c:a", "copy", "-movflags", "+faststart", str(burned)],
                        capture_output=True, text=True, check=False)
                    if burn_result.returncode:
                        raise VideoProjectError(
                            f"Subtitle burn-in failed: {burn_result.stderr[-1200:]}"
                        )
                    burned.replace(output)
                except Exception:
                    burned.unlink(missing_ok=True)
                    raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    from youtube_agent.local_media import inspect_video
    quality = (
        inspect_video(str(output), subtitle_path=subtitle_sidecar)
        if subtitle_sidecar else inspect_video(str(output))
    )
    claim_review_status = assess_project_claim_readiness(
        project.get("claim_review"), claim_store, tenant_id=tenant_id
    )
    from youtube_agent.asset_reviews import AssetReviewStore
    asset_ledger = AssetReviewStore(project_file.parent / ".agent3" / "asset_reviews.sqlite3")
    asset_review_status = asset_ledger.get_status(project_file)
    readiness = assess_approval_readiness(
        project, quality, claim_review_status, asset_review_status
    )
    return {"output": str(output), "title": project["title"], "scene_count": len(clips),
            "aspect_ratio": project.get("aspect_ratio", "16:9"),
            "rights_confirmed": bool(project.get("rights_confirmed", False)),
            "subtitle_sidecar": subtitle_sidecar if project.get("subtitles") else None,
            "subtitles_burned_in": bool(project.get("subtitles") and project.get("burn_subtitles", False)),
            "continuous_narration": bool(project.get("narration_audio")),
            "transition": "fade" if project.get("transition_seconds", 0) else "cut",
            "transition_seconds": float(project.get("transition_seconds", 0)),
            "audio_normalization": project.get("audio_normalization", "loudnorm") if project.get("narration_audio") else None,
            "validation": report.to_dict(), "quality_check": quality,
            "approval_readiness": readiness, "published": False}
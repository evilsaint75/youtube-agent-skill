"""Offline media inspection and optional whisper.cpp transcription."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any


def default_whisper_model_path() -> Path:
    """Return the platform-specific default path for the already-downloaded Whisper model."""
    if sys.platform == "win32":
        local_app_data = Path(
            os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
        )
        return local_app_data / "YouTubeAgent3" / "models" / "ggml-base.en.bin"
    return Path.home() / "Library" / "Application Support" / "YouTubeAgent3" / "models" / "ggml-base.en.bin"


DEFAULT_WHISPER_MODEL = default_whisper_model_path()


def find_whisper_binary() -> str | None:
    """Find the bundled local Windows CLI first, then a CLI already on PATH."""
    if sys.platform == "win32":
        local_app_data = Path(
            os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
        )
        bundled = local_app_data / "YouTubeAgent3" / "whisper" / "whisper-cli.exe"
        if bundled.is_file():
            return str(bundled)
    return shutil.which("whisper-cli") or shutil.which("main")

def find_media_binary(name: str) -> str | None:
    """Prefer Homebrew's full FFmpeg build (includes libass subtitles filter)."""
    full = Path("/opt/homebrew/opt/ffmpeg-full/bin") / name
    if full.is_file():
        return str(full)
    return shutil.which(name)


class LocalMediaError(RuntimeError):
    """Local media tool or input failed."""

def _run(args: list[str], *, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LocalMediaError(f"Local media command failed: {exc}") from exc
    if result.returncode:
        raise LocalMediaError(result.stderr[-1500:] or "Local media command failed")
    return result

def transcribe_audio(audio_path: str, output_srt_path: str, model_path: str,
                     language: str = "en") -> dict[str, Any]:
    """Transcribe with an already-installed whisper.cpp binary and local model; never download."""
    binary = find_whisper_binary()
    if not binary:
        raise LocalMediaError("whisper.cpp is not installed; no transcription engine available locally")
    audio = Path(audio_path).expanduser().resolve()
    model = Path(model_path).expanduser().resolve()
    output = Path(output_srt_path).expanduser().resolve()
    if not audio.is_file():
        raise LocalMediaError("Audio input file does not exist")
    if not model.is_file():
        raise LocalMediaError("Whisper model file must already exist locally; downloads are disabled")
    if not language.isalpha() or len(language) not in (2, 3):
        raise ValueError("language must be a two- or three-letter code")
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = output.with_suffix("")
    _run([binary, "-m", str(model), "-f", str(audio), "-l", language,
          "-osrt", "-of", str(prefix)], timeout=3600)
    generated = Path(str(prefix) + ".srt")
    if not generated.is_file() or generated.stat().st_size == 0:
        raise LocalMediaError("whisper.cpp completed without producing an SRT file")
    if generated != output:
        generated.replace(output)
    return {"output": str(output), "provider": "whisper.cpp-local", "incremental_cost": 0,
            "hosted_fallback": False, "language": language}

def _srt_timestamp_seconds(value: str) -> float:
    """Convert an SRT timestamp (HH:MM:SS,mmm) to seconds."""
    match = re.fullmatch(r"(\d{2,}):(\d{2}):(\d{2}),(\d{3})", value.strip())
    if not match:
        raise ValueError("invalid SRT timestamp")
    hours, minutes, seconds, milliseconds = (int(part) for part in match.groups())
    if minutes > 59 or seconds > 59:
        raise ValueError("invalid SRT timestamp range")
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000


def inspect_subtitle_timing(subtitle_path: str, video_duration_seconds: float,
                            *, duration_tolerance_seconds: float = 0.25) -> dict[str, Any]:
    """Check SRT cue syntax, ordering, overlaps and bounds against the rendered video."""
    path = Path(subtitle_path).expanduser().resolve()
    if not path.is_file():
        raise LocalMediaError("Subtitle file does not exist")
    if video_duration_seconds <= 0 or duration_tolerance_seconds < 0:
        raise ValueError("Video duration must be positive and tolerance cannot be negative")
    content = path.read_text(encoding="utf-8-sig")
    blocks = [block for block in re.split(r"\r?\n\s*\r?\n", content.strip()) if block.strip()]
    issues: list[str] = []
    warnings: list[str] = []
    cues: list[tuple[float, float, int]] = []
    timestamp_pattern = re.compile(
        r"(?P<start>\d{2,}:\d{2}:\d{2},\d{3})\s*-->\s*"
        r"(?P<end>\d{2,}:\d{2}:\d{2},\d{3})(?:\s+.*)?$"
    )
    for block_index, block in enumerate(blocks, start=1):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing_line = next((line for line in lines if "-->" in line), None)
        match = timestamp_pattern.fullmatch(timing_line or "")
        if not match:
            issues.append(f"Subtitle block {block_index} has an invalid or missing timing line")
            continue
        try:
            start = _srt_timestamp_seconds(match.group("start"))
            end = _srt_timestamp_seconds(match.group("end"))
        except ValueError:
            issues.append(f"Subtitle block {block_index} has an invalid timestamp")
            continue
        if end <= start:
            issues.append(f"Subtitle block {block_index} ends at or before it starts")
            continue
        cues.append((start, end, block_index))
        if end > video_duration_seconds + duration_tolerance_seconds:
            issues.append(f"Subtitle block {block_index} ends after the video duration")
        if end - start > 10:
            warnings.append(f"Subtitle block {block_index} remains on screen for over 10 seconds")
    if not cues:
        issues.append("Subtitle file contains no valid cues")
    for previous, current in pairwise(cues):
        if current[0] < previous[0]:
            issues.append(f"Subtitle block {current[2]} starts before the previous cue")
        if current[0] < previous[1]:
            issues.append(f"Subtitle blocks {previous[2]} and {current[2]} overlap")
    return {"file": str(path), "cue_count": len(cues), "video_duration_seconds": video_duration_seconds,
            "issues": issues, "warnings": warnings, "passed": not issues}


def _parse_audio_metrics(stderr: str) -> dict[str, Any]:
    """Extract clipping, sample peak and EBU R128 measurements from FFmpeg filters."""
    clipped_values = [int(value) for value in re.findall(
        r"Number of samples clipped:\s*(\d+)", stderr, flags=re.IGNORECASE
    )]
    peak_values = [float(value) for value in re.findall(
        r"Peak level dB:\s*(-?\d+(?:\.\d+)?)", stderr, flags=re.IGNORECASE
    )]
    integrated = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr)
    if not integrated:
        integrated = re.findall(r"Integrated loudness:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr)
    true_peak = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBTP", stderr)
    ebur_sample_peak = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", stderr)
    loudness_range = re.findall(r"LRA:\s*(\d+(?:\.\d+)?)\s*LU", stderr)
    return {
        "clipped_samples": max(clipped_values) if clipped_values else None,
        "sample_peak_dbfs": max(peak_values + [float(value) for value in ebur_sample_peak])
        if peak_values or ebur_sample_peak else None,
        "integrated_loudness_lufs": float(integrated[-1]) if integrated else None,
        "true_peak_dbtp": float(true_peak[-1]) if true_peak else None,
        "loudness_range_lu": float(loudness_range[-1]) if loudness_range else None,
    }


def inspect_video(video_path: str, *, black_threshold: float = 0.10,
                  black_min_duration: float = 1.0, silence_threshold_db: int = -45,
                  silence_min_duration: float = 2.0, target_lufs: float = -16.0,
                  loudness_tolerance_lu: float = 2.0, max_peak_db: float = -1.5,
                  subtitle_path: str | None = None) -> dict[str, Any]:
    """Probe streams, picture/audio faults, loudness and optional subtitle timing locally."""
    video = Path(video_path).expanduser().resolve()
    ffprobe, ffmpeg = find_media_binary("ffprobe"), find_media_binary("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise LocalMediaError("FFmpeg and FFprobe are required for local video QA")
    if not video.is_file():
        raise LocalMediaError("Video file does not exist")
    if (not 0 < black_threshold <= 1 or black_min_duration <= 0 or silence_min_duration <= 0
            or loudness_tolerance_lu < 0):
        raise ValueError("QA thresholds must be positive; black_threshold must be <= 1")
    probe = _run([ffprobe, "-v", "error", "-show_streams", "-show_format",
                  "-of", "json", str(video)])
    try:
        data = json.loads(probe.stdout)
    except json.JSONDecodeError as exc:
        raise LocalMediaError("FFprobe returned invalid JSON") from exc
    streams = data.get("streams", [])
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not video_streams:
        raise LocalMediaError("Input has no video stream")
    v = video_streams[0]
    duration = float(data.get("format", {}).get("duration", 0) or 0)
    black = _run([ffmpeg, "-hide_banner", "-i", str(video), "-vf",
                  f"blackdetect=d={black_min_duration}:pix_th={black_threshold}",
                  "-an", "-f", "null", "-"])
    silence_text = ""
    audio_metrics: dict[str, Any] = {
        "clipped_samples": None, "sample_peak_dbfs": None,
        "integrated_loudness_lufs": None, "true_peak_dbtp": None,
        "loudness_range_lu": None,
    }
    if audio_streams:
        silence_text = _run([ffmpeg, "-hide_banner", "-i", str(video), "-af",
                             f"silencedetect=noise={silence_threshold_db}dB:d={silence_min_duration}",
                             "-vn", "-f", "null", "-"]).stderr
        audio_result = _run([ffmpeg, "-hide_banner", "-i", str(video), "-af",
                             "astats=metadata=0:reset=0,ebur128=peak=true",
                             "-vn", "-f", "null", "-"])
        audio_metrics = _parse_audio_metrics(audio_result.stderr)
    black_events = [line.strip() for line in black.stderr.splitlines() if "black_start:" in line]
    silence_events = [line.strip() for line in silence_text.splitlines()
                      if "silence_start:" in line or "silence_end:" in line]
    issues: list[str] = []
    warnings: list[str] = []
    if not audio_streams:
        issues.append("No audio stream detected")
    if black_events:
        issues.append("Sustained black-frame intervals detected; review timeline")
    if any("silence_start:" in line for line in silence_events):
        issues.append("Sustained silence detected; review audio timeline")
    if audio_streams:
        clipped = audio_metrics["clipped_samples"]
        integrated = audio_metrics["integrated_loudness_lufs"]
        true_peak = audio_metrics["true_peak_dbtp"]
        sample_peak = audio_metrics["sample_peak_dbfs"]
        peak_for_ceiling = true_peak if true_peak is not None else sample_peak
        if integrated is None or peak_for_ceiling is None or (clipped is None and sample_peak is None):
            issues.append("Audio loudness/clipping measurements were unavailable; review FFmpeg QA output")
        clipping_detected = (clipped is not None and clipped > 0) or (
            sample_peak is not None and sample_peak >= -0.1
        )
        if clipping_detected:
            if clipped is not None and clipped > 0:
                issues.append(f"Audio clipping detected ({clipped} clipped samples)")
            else:
                issues.append(f"Audio sample peak {sample_peak:.1f} dBFS is at the clipping threshold")
        if integrated is not None and abs(integrated - target_lufs) > loudness_tolerance_lu:
            issues.append(
                f"Integrated loudness {integrated:.1f} LUFS is outside target "
                f"{target_lufs:.1f} ± {loudness_tolerance_lu:.1f} LU"
            )
        if peak_for_ceiling is not None and peak_for_ceiling > max_peak_db:
            peak_label = "True peak" if true_peak is not None else "Sample peak"
            peak_unit = "dBTP" if true_peak is not None else "dBFS"
            issues.append(
                f"{peak_label} {peak_for_ceiling:.1f} {peak_unit} exceeds the "
                f"{max_peak_db:.1f} dB ceiling"
            )
    subtitle_timing = None
    if subtitle_path:
        subtitle_timing = inspect_subtitle_timing(subtitle_path, duration)
        issues.extend(subtitle_timing["issues"])
        warnings.extend(subtitle_timing["warnings"])
    return {"file": str(video), "duration_seconds": duration,
            "width": int(v.get("width", 0)), "height": int(v.get("height", 0)),
            "has_video": True, "has_audio": bool(audio_streams),
            "video_codec": v.get("codec_name"),
            "audio_codec": audio_streams[0].get("codec_name") if audio_streams else None,
            "black_intervals": black_events, "silence_events": silence_events,
            "audio_metrics": audio_metrics,
            "audio_targets": {"integrated_loudness_lufs": target_lufs,
                              "tolerance_lu": loudness_tolerance_lu,
                              "max_peak_db": max_peak_db},
            "subtitle_timing": subtitle_timing, "warnings": warnings,
            "issues": issues, "passed": not issues,
            "note": "Automated signals are advisory; they do not assess factual accuracy, rights, or creative quality."}
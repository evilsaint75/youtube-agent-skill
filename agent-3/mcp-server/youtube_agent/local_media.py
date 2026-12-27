"""Offline media inspection and optional whisper.cpp transcription."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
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

def inspect_video(video_path: str, *, black_threshold: float = 0.10,
                  black_min_duration: float = 1.0, silence_threshold_db: int = -45,
                  silence_min_duration: float = 2.0) -> dict[str, Any]:
    """Probe streams and detect sustained black frames/silence; findings require human review."""
    video = Path(video_path).expanduser().resolve()
    ffprobe, ffmpeg = find_media_binary("ffprobe"), find_media_binary("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise LocalMediaError("FFmpeg and FFprobe are required for local video QA")
    if not video.is_file():
        raise LocalMediaError("Video file does not exist")
    if not 0 < black_threshold <= 1 or black_min_duration <= 0 or silence_min_duration <= 0:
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
    silence = ""
    if audio_streams:
        silence = _run([ffmpeg, "-hide_banner", "-i", str(video), "-af",
                        f"silencedetect=noise={silence_threshold_db}dB:d={silence_min_duration}",
                        "-vn", "-f", "null", "-"]).stderr
    black_text = black.stderr
    black_events = [line.strip() for line in black_text.splitlines() if "black_start:" in line]
    silence_events = [line.strip() for line in silence.splitlines()
                      if "silence_start:" in line or "silence_end:" in line]
    issues = []
    if not audio_streams:
        issues.append("No audio stream detected")
    if black_events:
        issues.append("Sustained black-frame intervals detected; review timeline")
    if any("silence_start:" in line for line in silence_events):
        issues.append("Sustained silence detected; review audio timeline")
    return {"file": str(video), "duration_seconds": duration,
            "width": int(v.get("width", 0)), "height": int(v.get("height", 0)),
            "has_video": True, "has_audio": bool(audio_streams),
            "video_codec": v.get("codec_name"),
            "audio_codec": audio_streams[0].get("codec_name") if audio_streams else None,
            "black_intervals": black_events, "silence_events": silence_events,
            "issues": issues, "passed": not issues,
            "note": "Automated signals are advisory; they do not assess factual accuracy, rights, or creative quality."}

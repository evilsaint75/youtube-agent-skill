"""Local chapter and thumbnail helpers for Agent 3.0."""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

from youtube_agent.local_media import find_media_binary

_TIMESTAMP = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$")


def _seconds(value: str) -> float:
    match = _TIMESTAMP.match(value.strip())
    if not match:
        raise ValueError(f"Invalid SRT timestamp: {value!r}")
    hours, minutes, seconds, millis = map(int, match.groups())
    if minutes > 59 or seconds > 59:
        raise ValueError(f"Invalid SRT timestamp: {value!r}")
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def _stamp(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def generate_chapters(
    srt_path: str | Path,
    output_path: str | Path,
    min_interval_seconds: float = 30.0,
    max_title_chars: int = 80,
) -> dict[str, Any]:
    """Create editable YouTube chapter text from SRT cue text; titles are heuristic."""
    source = Path(srt_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"SRT file not found: {source}")
    if not math.isfinite(min_interval_seconds) or min_interval_seconds < 10:
        raise ValueError("min_interval_seconds must be finite and at least 10")
    if not isinstance(max_title_chars, int) or not 10 <= max_title_chars <= 100:
        raise ValueError("max_title_chars must be an integer from 10 to 100")
    raw = source.read_text(encoding="utf-8-sig")
    cues: list[tuple[float, str]] = []
    for block in re.split(r"\r?\n\s*\r?\n", raw.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        start_text = lines[timing_index].split("-->", 1)[0].strip()
        start = _seconds(start_text)
        text = re.sub(r"<[^>]+>", "", " ".join(lines[timing_index + 1:]))
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"^[-–—\s]+|[-–—\s]+$", "", text)
        if text:
            cues.append((start, text))
    if not cues:
        raise ValueError("No readable subtitle cues found in SRT")
    selected: list[tuple[float, str]] = []
    for start, text in cues:
        if not selected or start - selected[-1][0] >= min_interval_seconds:
            title = text[:max_title_chars].rstrip(" ,.;:-")
            selected.append((start, title or "Chapter"))
    if selected:
        # YouTube requires the first chapter to start at 00:00:00; anchor the
        # first observed section there rather than inventing a duplicate intro.
        selected[0] = (0.0, selected[0][1])
    lines = [f"{_stamp(start)} {title}" for start, title in selected]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "output": str(output),
        "chapter_count": len(lines),
        "chapters": [{"timestamp": _stamp(start), "title": title} for start, title in selected],
        "editable": True,
        "note": "Chapter titles are heuristic excerpts from subtitles. Review and edit before publishing; YouTube requires a 00:00:00 first chapter and at least three chapters of 10 seconds or longer.",
    }


def create_thumbnail(
    video_path: str | Path,
    output_path: str | Path,
    timestamp_seconds: float = 1.0,
) -> dict[str, Any]:
    """Extract a 1280x720 JPEG frame locally; this is a draft, not designed artwork."""
    source = Path(video_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Video file not found: {source}")
    if not isinstance(timestamp_seconds, (int, float)) or isinstance(timestamp_seconds, bool) or not math.isfinite(timestamp_seconds) or timestamp_seconds < 0:
        raise ValueError("timestamp_seconds must be a finite non-negative number")
    ffmpeg = find_media_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg and retry.")
    output.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [ffmpeg, "-y", "-ss", str(timestamp_seconds), "-i", str(source),
         "-frames:v", "1", "-vf",
         "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
         "-q:v", "2", str(output)],
        capture_output=True, text=True, check=False,
    )
    if result.returncode or not output.is_file() or output.stat().st_size == 0:
        output.unlink(missing_ok=True)
        raise RuntimeError(f"Thumbnail extraction failed: {result.stderr[-1000:]}")
    return {
        "output": str(output), "width": 1280, "height": 720,
        "timestamp_seconds": float(timestamp_seconds), "format": "jpeg",
        "draft_only": True,
        "note": "This is an extracted video frame, not a composed or text-designed thumbnail. Review legibility, subject placement and platform requirements before use.",
    }

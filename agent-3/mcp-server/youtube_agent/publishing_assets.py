"""Local chapter and thumbnail helpers for Agent 3.0."""
from __future__ import annotations

import math
import re
import subprocess
import textwrap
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


def compose_thumbnail(
    image_path: str | Path,
    output_path: str | Path,
    title: str,
    *,
    kicker: str = "",
    font_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compose a legible 1280x720 JPEG thumbnail using FFmpeg's local drawtext filter."""
    source = Path(image_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Thumbnail image not found: {source}")
    if source == output:
        raise ValueError("image_path and output_path must be different files")
    if output.suffix.lower() not in {".jpg", ".jpeg"}:
        raise ValueError("output_path must use a .jpg or .jpeg extension")
    if not isinstance(title, str) or not title.strip() or len(title) > 100:
        raise ValueError("title must contain 1 to 100 characters")
    if any(ord(char) < 32 and char not in "\n\t" for char in title):
        raise ValueError("title contains unsupported control characters")
    if not isinstance(kicker, str) or len(kicker) > 40 or any(
        ord(char) < 32 for char in kicker
    ):
        raise ValueError("kicker must be at most 40 printable characters")
    font = Path(font_path).expanduser().resolve() if font_path else None
    if font is not None and not font.is_file():
        raise ValueError(f"Font file not found: {font}")

    ffmpeg = find_media_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg and retry.")
    output.parent.mkdir(parents=True, exist_ok=True)
    text_dir = output.parent
    title_file = text_dir / f".{output.stem}.title.txt"
    kicker_file = text_dir / f".{output.stem}.kicker.txt"
    def filter_path(path: Path) -> str:
        return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")

    font_option = f":fontfile='{filter_path(font)}'" if font else ""
    title_filter = (
        f"drawtext=textfile='{filter_path(title_file)}'{font_option}"
        ":fontcolor=white:fontsize=76:line_spacing=8:borderw=4:"
        "bordercolor=black@0.85:box=1:boxcolor=black@0.58:boxborderw=28:"
        "x=72:y=h-text_h-90"
    )
    kicker_filter = (
        f"drawtext=textfile='{filter_path(kicker_file)}'{font_option}"
        ":fontcolor=yellow:fontsize=30:borderw=2:bordercolor=black@0.8:"
        "x=82:y=70"
    )
    filters = (
        "scale=1280:720:force_original_aspect_ratio=increase,"
        "crop=1280:720,"
        f"{kicker_filter},{title_filter}"
    )
    try:
        wrapped_title = "\\n".join(textwrap.wrap(title.strip(), width=24, break_long_words=True, break_on_hyphens=False))
        title_file.write_text(wrapped_title, encoding="utf-8")
        kicker_file.write_text(kicker.strip(), encoding="utf-8")
        result = subprocess.run(
            [ffmpeg, "-y", "-i", str(source), "-frames:v", "1", "-vf", filters,
             "-q:v", "2", str(output)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode or not output.is_file() or output.stat().st_size == 0:
            output.unlink(missing_ok=True)
            detail = result.stderr[-1000:] if result.stderr else "no FFmpeg diagnostic"
            raise RuntimeError(f"Thumbnail composition failed: {detail}")
    finally:
        title_file.unlink(missing_ok=True)
        kicker_file.unlink(missing_ok=True)
    return {
        "output": str(output), "width": 1280, "height": 720,
        "format": "jpeg", "composed": True, "draft_only": True,
        "title": title.strip(), "kicker": kicker.strip(),
        "note": "Review text fit, image rights and visual accuracy before publishing.",
    }

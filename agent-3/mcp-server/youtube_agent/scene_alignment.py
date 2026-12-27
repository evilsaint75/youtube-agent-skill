"""Align planned scene boundaries to locally transcribed narration timestamps."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_TIMESTAMP = re.compile(
    r"(?P<h>\d{2}):(?P<m>\d{2}):(?P<s>\d{2}),(?P<ms>\d{3})"
)
_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?")


class SceneAlignmentError(ValueError):
    """Invalid scene plan or subtitle timing data."""


def _seconds(value: str) -> float:
    match = _TIMESTAMP.fullmatch(value.strip())
    if not match:
        raise SceneAlignmentError(f"Invalid SRT timestamp: {value}")
    parts = {key: int(number) for key, number in match.groupdict().items()}
    return parts['h'] * 3600 + parts['m'] * 60 + parts['s'] + parts['ms'] / 1000


def parse_srt(path: str | Path) -> list[dict[str, Any]]:
    """Parse SRT cue start/end/text; reject malformed or non-monotonic cues."""
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise SceneAlignmentError("SRT transcript file does not exist")
    raw = source.read_text(encoding="utf-8-sig")
    cues: list[dict[str, Any]] = []
    for block in re.split(r"\r?\n\s*\r?\n", raw.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None or timing_index + 1 >= len(lines):
            raise SceneAlignmentError("SRT contains a cue without timing or caption text")
        timing = lines[timing_index].split("-->", 1)
        start, end = _seconds(timing[0]), _seconds(timing[1].split()[0])
        text = " ".join(lines[timing_index + 1:])
        if end <= start:
            raise SceneAlignmentError("SRT cue end must be after its start")
        if cues and start < cues[-1]["start_seconds"]:
            raise SceneAlignmentError("SRT cues must be ordered by start time")
        tokens = _TOKEN.findall(text.lower())
        if tokens:
            cues.append({"start_seconds": start, "end_seconds": end,
                         "text": text, "word_count": len(tokens)})
    if not cues:
        raise SceneAlignmentError("SRT contains no caption words")
    return cues


def align_scene_plan_to_srt(plan: dict[str, Any], srt_path: str | Path) -> dict[str, Any]:
    """Map script word progress to real SRT cue timestamps using deterministic proportional alignment.

    This is an approximate alignment: it does not perform forced alignment or
    verify transcript correctness. Operators should review scene cuts against audio.
    """
    scenes = plan.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise SceneAlignmentError("Scene plan must contain a non-empty scenes array")
    script_counts = []
    for scene in scenes:
        text = scene.get("narration_text") if isinstance(scene, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise SceneAlignmentError("Every scene needs narration_text for alignment")
        script_counts.append(len(_TOKEN.findall(text.lower())))
    if sum(script_counts) == 0:
        raise SceneAlignmentError("Scene plan contains no narration words")
    cues = parse_srt(srt_path)
    transcript_words = sum(cue["word_count"] for cue in cues)
    cue_edges: list[tuple[int, float]] = [(0, cues[0]["start_seconds"])]
    cumulative = 0
    for cue in cues:
        cumulative += cue["word_count"]
        cue_edges.append((cumulative, cue["end_seconds"]))

    def timestamp_at_word(target: float) -> float:
        target = max(0.0, min(float(transcript_words), target))
        previous_words, previous_time = cue_edges[0]
        for next_words, next_time in cue_edges[1:]:
            if target <= next_words:
                span = next_words - previous_words
                fraction = (target - previous_words) / span if span else 1.0
                return round(previous_time + fraction * (next_time - previous_time), 3)
            previous_words, previous_time = next_words, next_time
        return round(cues[-1]["end_seconds"], 3)

    total_script_words = sum(script_counts)
    consumed = 0
    boundaries = [round(cues[0]["start_seconds"], 3)]
    for count in script_counts[:-1]:
        consumed += count
        boundaries.append(timestamp_at_word(consumed / total_script_words * transcript_words))
    boundaries.append(round(cues[-1]["end_seconds"], 3))

    aligned = json.loads(json.dumps(plan))
    for index, scene in enumerate(aligned["scenes"]):
        start, end = boundaries[index], boundaries[index + 1]
        if end <= start:
            raise SceneAlignmentError("Alignment produced a zero-length scene; review the script/transcript")
        scene["start_seconds"] = start
        scene["end_seconds"] = end
        scene["duration_seconds"] = round(end - start, 3)
        scene["timing_source"] = "local_whisper_srt_approximate_word_alignment"
    aligned["planning"]["timing_alignment"] = {
        "method": "proportional_script_to_srt_word_progress",
        "transcript_cues": len(cues),
        "transcript_word_count": transcript_words,
        "script_word_count": total_script_words,
        "audio_runtime_seconds": round(cues[-1]["end_seconds"] - cues[0]["start_seconds"], 3),
        "exact_forced_alignment": False,
        "operator_review_required": True,
    }
    aligned["planning"]["estimated_runtime_seconds"] = round(boundaries[-1] - boundaries[0], 3)
    return aligned


def write_aligned_scene_plan(plan_path: str | Path, srt_path: str | Path,
                             output_path: str | Path) -> dict[str, Any]:
    source = Path(plan_path).expanduser().resolve()
    if not source.is_file():
        raise SceneAlignmentError("Scene plan JSON file does not exist")
    try:
        plan = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SceneAlignmentError("Scene plan is not valid JSON") from exc
    if not isinstance(plan, dict):
        raise SceneAlignmentError("Scene plan must be a JSON object")
    aligned = align_scene_plan_to_srt(plan, srt_path)
    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(aligned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"plan_path": str(output), "scene_count": len(aligned["scenes"]),
            "audio_runtime_seconds": aligned["planning"]["estimated_runtime_seconds"],
            "alignment": "approximate_srt_word_progress", "operator_review_required": True,
            "published": False}

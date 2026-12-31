"""Deterministic, local script-to-scene planning. No media generation or network calls."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from youtube_agent.production_profiles import resolve_format_preset, validate_channel_style


def _extract_spoken_text(script: str) -> str:
    """Extract narration from the structured Agent 3 draft, excluding production notes."""
    lines = script.splitlines()
    spoken: list[str] = []
    section: str | None = None
    collecting_narration = False
    recognized_structured_section = False

    for raw_line in lines:
        line = raw_line.strip()
        heading = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading:
            name = heading.group(1).strip().casefold()
            if name in {"opening hook", "closing"}:
                section = name
                collecting_narration = True
                recognized_structured_section = True
            elif re.match(r"scene\s+\d+\b", name):
                section = "scene"
                collecting_narration = True
                recognized_structured_section = True
            else:
                section = None
                collecting_narration = False
            continue

        if section is None or not line:
            continue
        if re.match(r"^\*\*?(?:visual suggestion|visual)\s*:?\*?\*?\s*", line, re.IGNORECASE):
            collecting_narration = False
            continue
        narration = re.match(r"^\*\*?narration\s*:?\*?\*?\s*(.*)$", line, re.IGNORECASE)
        if narration:
            collecting_narration = True
            if narration.group(1).strip():
                spoken.append(narration.group(1).strip())
            continue
        if re.match(r"^#{1,6}\s+", line):
            section = None
            collecting_narration = False
            continue
        if collecting_narration:
            spoken.append(line)

    extracted = "\n".join(spoken).strip()
    # Preserve compatibility only for genuinely legacy free-form scripts.
    # Never turn production notes into narration when a structured draft is malformed.
    return extracted if recognized_structured_section else script


def _sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", cleaned) if part.strip()]


def plan_script_scenes(
    script: str, *, title: str = "Untitled video", aspect_ratio: str = "16:9",
    target_scene_seconds: int = 8, words_per_minute: int = 150,
    format_preset: str = "custom", channel_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Split a reviewed script into timed narration beats and human-reviewed visual prompts."""
    if format_preset != "custom":
        preset = resolve_format_preset(format_preset)
        aspect_ratio = preset["aspect_ratio"]
        target_scene_seconds = preset["target_scene_seconds"]
        words_per_minute = preset["words_per_minute"]
    style = validate_channel_style(channel_style or {})
    if not isinstance(script, str) or not script.strip():
        raise ValueError("script must be a non-empty string")
    if aspect_ratio not in {"16:9", "9:16", "1:1"}:
        raise ValueError("aspect_ratio must be 16:9, 9:16, or 1:1")
    if isinstance(target_scene_seconds, bool) or not 4 <= target_scene_seconds <= 30:
        raise ValueError("target_scene_seconds must be between 4 and 30")
    if isinstance(words_per_minute, bool) or not 80 <= words_per_minute <= 240:
        raise ValueError("words_per_minute must be between 80 and 240")

    spoken_text = _extract_spoken_text(script)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", spoken_text) if p.strip()]
    sentences = [sentence for paragraph in paragraphs for sentence in _sentences(paragraph)]
    if not sentences:
        raise ValueError("script contains no usable sentences")
    target_words = max(10, round(target_scene_seconds * words_per_minute / 60))
    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and count + words > target_words:
            chunks.append(" ".join(current))
            current, count = [], 0
        current.append(sentence)
        count += words
    if current:
        chunks.append(" ".join(current))

    scenes = []
    elapsed = 0.0
    for index, narration in enumerate(chunks, start=1):
        words = len(narration.split())
        duration = round(max(3.0, words * 60 / words_per_minute), 2)
        start = round(elapsed, 2)
        end = round(elapsed + duration, 2)
        scenes.append({
            "scene_id": f"scene_{index:03d}",
            "start_seconds": start,
            "end_seconds": end,
            "duration_seconds": duration,
            "narration_text": narration,
            "image": f"assets/scene_{index:03d}.jpg",
            "visual_prompt": (
                f"Create a rights-cleared visual illustrating this narration: {narration}. "
                "Use a clear focal subject, documentary composition, no embedded text, "
                "and avoid implying unverified facts. "
                f"Channel visual identity: {style['visual_style']}; palette: {style['palette']}; "
                f"composition: {style['composition']}; avoid: {style['avoid']}. "
                + ("Do not include any text in the image." if style["no_text"] else "")
            ),
            "asset_status": "operator_asset_required",
            "source_note": "",
        })
        elapsed = end

    return {
        "title": title,
        "aspect_ratio": aspect_ratio,
        "rights_confirmed": False,
        "burn_subtitles": False,
        "scenes": scenes,
        "planning": {
            "method": "deterministic_sentence_grouping_and_word_count_timing",
            "words_per_minute": words_per_minute,
            "target_scene_seconds": target_scene_seconds,
            "format_preset": format_preset,
            "channel_style": style,
            "word_count": len(spoken_text.split()),
            "estimated_runtime_seconds": round(elapsed, 2),
            "asset_generation": "not_performed",
            "operator_review_required": True,
        },
    }


def write_scene_plan(script: str, output_path: str | Path, **options: Any) -> dict[str, Any]:
    """Write a plan JSON file without creating assets or touching files outside its target."""
    output = Path(output_path).expanduser().resolve()
    plan = plan_script_scenes(script, **options)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"plan_path": str(output), "scene_count": len(plan["scenes"]),
            "estimated_runtime_seconds": plan["planning"]["estimated_runtime_seconds"],
            "asset_generation": "not_performed", "published": False}

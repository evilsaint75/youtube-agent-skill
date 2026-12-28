"""Reusable local production presets and channel visual-style profiles."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

FORMAT_PRESETS: dict[str, dict[str, Any]] = {
    "long_form": {"aspect_ratio": "16:9", "target_scene_seconds": 8, "words_per_minute": 150},
    "shorts": {"aspect_ratio": "9:16", "target_scene_seconds": 4, "words_per_minute": 165},
    "square": {"aspect_ratio": "1:1", "target_scene_seconds": 6, "words_per_minute": 150},
}

_STYLE_FIELDS = {"visual_style", "palette", "composition", "avoid", "no_text"}
_DEFAULT_STYLE = {
    "visual_style": "cinematic documentary photography",
    "palette": "natural muted colours",
    "composition": "clear focal subject, balanced negative space, coherent series look",
    "avoid": "watermarks, logos, embedded text, misleading depictions",
    "no_text": True,
}


def resolve_format_preset(name: str) -> dict[str, Any]:
    if name not in FORMAT_PRESETS:
        raise ValueError(f"Unknown format_preset {name!r}; choose: {', '.join(FORMAT_PRESETS)}")
    return dict(FORMAT_PRESETS[name])


def validate_channel_style(profile: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(profile, dict):
        raise ValueError("channel style profile must be a JSON object")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    unknown = set(profile) - _STYLE_FIELDS
    if unknown:
        raise ValueError(f"Unsupported channel style fields: {', '.join(sorted(unknown))}")
    result = {**_DEFAULT_STYLE, **profile}
    for key in _STYLE_FIELDS - {"no_text"}:
        value = result[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError(f"{key} must be a non-empty string up to 500 characters")
    if not isinstance(result["no_text"], bool):
        raise ValueError("no_text must be a boolean")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    return result


def _profile_dir(project_path: str | Path) -> Path:
    project = Path(project_path).expanduser().resolve()
    root = project if project.is_dir() else project.parent
    return root / ".agent3" / "channel_styles"


def save_channel_style_profile(
    project_path: str | Path, profile_name: str, profile: dict[str, Any]
) -> dict[str, Any]:
    slug = re.sub(r"[^a-z0-9]+", "-", profile_name.lower()).strip("-")
    if not slug or len(slug) > 48:
        raise ValueError("profile_name must contain 1-48 usable characters")
    clean = validate_channel_style(profile)
    folder = _profile_dir(project_path)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{slug}.json"
    target.write_text(json.dumps({"name": profile_name.strip(), **clean}, indent=2) + "\n", encoding="utf-8")
    return {"profile_name": profile_name.strip(), "profile_path": str(target), "profile": clean}


def load_channel_style_profile(profile_path: str | Path) -> dict[str, Any]:
    path = Path(profile_path).expanduser().resolve()
    if path.suffix.lower() != ".json" or not path.is_file():
        raise ValueError("channel style profile must be an existing JSON file")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read channel style profile: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("channel style profile must be a JSON object")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    name = data.get("name", path.stem)
    clean = validate_channel_style({key: value for key, value in data.items() if key != "name"})
    return {"name": name, **clean}


def list_channel_style_profiles(project_path: str | Path) -> list[dict[str, str]]:
    folder = _profile_dir(project_path)
    if not folder.is_dir():
        return []
    return [{"name": path.stem, "path": str(path)} for path in sorted(folder.glob("*.json")) if path.is_file()]

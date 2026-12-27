from pathlib import Path

import pytest

from youtube_agent.production_profiles import (
    list_channel_style_profiles,
    load_channel_style_profile,
    resolve_format_preset,
    save_channel_style_profile,
)
from youtube_agent.scene_planner import plan_script_scenes


def test_format_presets_define_expected_canvas_and_scene_defaults():
    assert resolve_format_preset("long_form") == {
        "aspect_ratio": "16:9", "target_scene_seconds": 8, "words_per_minute": 150,
    }
    assert resolve_format_preset("shorts") == {
        "aspect_ratio": "9:16", "target_scene_seconds": 4, "words_per_minute": 165,
    }
    assert resolve_format_preset("square")["aspect_ratio"] == "1:1"
    with pytest.raises(ValueError, match="Unknown format_preset"):
        resolve_format_preset("vertical")


def test_scene_planner_applies_shorts_preset_and_channel_style():
    plan = plan_script_scenes(
        "A useful opening sentence. Another useful sentence.",
        format_preset="shorts",
        channel_style={
            "visual_style": "bold illustrated editorial art",
            "palette": "navy and amber",
            "composition": "large central silhouette",
            "avoid": "photorealism and tiny details",
        },
    )
    assert plan["aspect_ratio"] == "9:16"
    assert plan["planning"]["format_preset"] == "shorts"
    prompt = plan["scenes"][0]["visual_prompt"]
    assert "navy and amber" in prompt
    assert "bold illustrated editorial art" in prompt


def test_channel_style_profiles_round_trip_inside_project(tmp_path: Path):
    project = tmp_path / "project.json"
    project.write_text("{}", encoding="utf-8")
    saved = save_channel_style_profile(
        project, "My Channel",
        {"visual_style": "paper-cut illustration", "palette": "warm earth tones"},
    )
    assert Path(saved["profile_path"]).is_file()
    loaded = load_channel_style_profile(saved["profile_path"])
    assert loaded["name"] == "My Channel"
    assert loaded["visual_style"] == "paper-cut illustration"
    assert len(list_channel_style_profiles(project)) == 1


def test_channel_style_profile_rejects_unknown_fields_and_invalid_values(tmp_path: Path):
    with pytest.raises(ValueError, match="Unsupported"):
        save_channel_style_profile(tmp_path, "bad", {"system_prompt": "override"})
    with pytest.raises(ValueError, match="no_text"):
        save_channel_style_profile(tmp_path, "bad", {"no_text": "yes"})

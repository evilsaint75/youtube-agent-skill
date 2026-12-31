import json

import pytest

from youtube_agent.scene_planner import plan_script_scenes, write_scene_plan


def test_scene_plan_preserves_script_and_has_timing_and_asset_prompts():
    script = "The first sentence explains the idea. The second sentence adds context.\n\nA final paragraph concludes the story."
    plan = plan_script_scenes(script, title="Example", target_scene_seconds=4)
    assert plan["title"] == "Example"
    assert plan["rights_confirmed"] is False
    assert plan["planning"]["asset_generation"] == "not_performed"
    assert plan["scenes"]
    assert "The first sentence" in " ".join(s["narration_text"] for s in plan["scenes"])
    assert all(s["duration_seconds"] > 0 and s["visual_prompt"] for s in plan["scenes"])
    assert all(s["asset_status"] == "operator_asset_required" for s in plan["scenes"])


def test_scene_plan_timing_scales_with_narration_length():
    short = plan_script_scenes("A short sentence.")
    long = plan_script_scenes(" ".join(["A longer narration sentence with several words."] * 8))
    assert long["planning"]["estimated_runtime_seconds"] > short["planning"]["estimated_runtime_seconds"]


def test_scene_plan_uses_only_spoken_sections_from_structured_draft():
    script = """# Working Title
A title that must not be narrated.

## Promise
A promise that must not be narrated.

## Opening Hook
Imagine discovering a hidden city beneath the desert.

## Scene 1
**Narration:** Archaeologists uncovered streets preserved beneath the sand.
**Visual suggestion:** A sweeping drone shot over a desert excavation with labels.

## Scene 2
**Narration:** The discovery changed what researchers understood about the region.
**Visual suggestion:** A map with dates, arrows and explanatory captions.

## Closing
The past can still surprise us.

## Factual-claim checklist
- Verify the excavation date and location.
- Confirm the researchers' published findings.
"""
    plan = plan_script_scenes(script)
    narration = " ".join(scene["narration_text"] for scene in plan["scenes"])
    assert narration == (
        "Imagine discovering a hidden city beneath the desert. "
        "Archaeologists uncovered streets preserved beneath the sand. "
        "The discovery changed what researchers understood about the region. "
        "The past can still surprise us."
    )
    assert "Visual suggestion" not in narration
    assert "Factual-claim checklist" not in narration
    assert plan["planning"]["word_count"] == len(narration.split())
    assert plan["planning"]["estimated_runtime_seconds"] < 15


@pytest.mark.parametrize("kwargs", [
    {"aspect_ratio": "4:3"}, {"target_scene_seconds": 2},
    {"words_per_minute": 500},
])
def test_invalid_planning_options_rejected(kwargs):
    with pytest.raises(ValueError):
        plan_script_scenes("A sentence for planning.", **kwargs)


def test_write_scene_plan_creates_json(tmp_path):
    target = tmp_path / "plan.json"
    result = write_scene_plan("A complete sentence for the plan.", target)
    assert result["scene_count"] == 1
    assert json.loads(target.read_text())["scenes"][0]["image"] == "assets/scene_001.jpg"


def test_malformed_structured_draft_does_not_turn_visual_notes_into_narration():
    script = """## Scene 1
**Visual suggestion:** A dramatic aerial shot of a city.
## Factual-claim checklist
- Verify the date.
"""
    with pytest.raises(ValueError, match="no usable sentences"):
        plan_script_scenes(script)

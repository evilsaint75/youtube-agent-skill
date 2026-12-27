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

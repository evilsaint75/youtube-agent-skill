import json

import pytest

from youtube_agent.scene_alignment import (
    SceneAlignmentError,
    align_scene_plan_to_srt,
    write_aligned_scene_plan,
)


def _plan():
    return {
        "title": "Test", "planning": {"estimated_runtime_seconds": 8},
        "scenes": [
            {"scene_id": "one", "narration_text": "The ocean shapes our climate."},
            {"scene_id": "two", "narration_text": "Warm currents move energy around."},
        ],
    }


def _srt(path):
    path.write_text(
        "1\n00:00:00,500 --> 00:00:02,000\nThe ocean shapes our climate.\n\n"
        "2\n00:00:02,000 --> 00:00:04,500\nWarm currents move energy around.\n",
        encoding="utf-8",
    )
    return path


def test_aligns_scene_boundaries_to_real_srt_runtime(tmp_path):
    srt = _srt(tmp_path / "voice.srt")
    aligned = align_scene_plan_to_srt(_plan(), srt)
    assert aligned["scenes"][0]["start_seconds"] == 0.5
    assert aligned["scenes"][-1]["end_seconds"] == 4.5
    assert aligned["scenes"][0]["end_seconds"] <= aligned["scenes"][1]["start_seconds"]
    assert aligned["planning"]["timing_alignment"]["exact_forced_alignment"] is False
    assert all(scene["timing_source"].startswith("local_whisper") for scene in aligned["scenes"])


def test_write_aligned_plan_outputs_json(tmp_path):
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(_plan()))
    result = write_aligned_scene_plan(plan_path, _srt(tmp_path / "voice.srt"), tmp_path / "aligned.json")
    assert result["scene_count"] == 2
    assert json.loads((tmp_path / "aligned.json").read_text())["planning"]["timing_alignment"]


def test_rejects_missing_srt(tmp_path):
    with pytest.raises(SceneAlignmentError, match="does not exist"):
        align_scene_plan_to_srt(_plan(), tmp_path / "missing.srt")


def test_rejects_scene_without_narration_text(tmp_path):
    with pytest.raises(SceneAlignmentError, match="narration_text"):
        align_scene_plan_to_srt({"scenes": [{"scene_id": "one"}]}, _srt(tmp_path / "voice.srt"))


def test_rejects_malformed_srt(tmp_path):
    bad = tmp_path / "bad.srt"
    bad.write_text("1\nnot a timestamp\ncaption")
    with pytest.raises(SceneAlignmentError, match="without timing"):
        align_scene_plan_to_srt(_plan(), bad)

import pytest

from youtube_agent.experiments import ExperimentRegistry


def test_experiment_lifecycle_and_append_only_notes(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.sqlite3")
    created = registry.create(
        channel_id="channel-a", title="New thumbnail",
        hypothesis="A clearer thumbnail may improve click interest",
        change_description="Replace the current thumbnail with a simpler design",
        success_metric="views per impression", baseline={"impressions": 100, "views": 4},
    )
    assert created["status"] == "planned"
    running = registry.add_note(created["id"], note="Variant published", status="running")
    completed = registry.add_note(
        created["id"], note="Review after seven days", status="completed",
        metrics={"impressions": 120, "views": 8},
    )
    assert running["status"] == "running"
    assert completed["status"] == "completed"
    assert [event["event_type"] for event in completed["events"]] == [
        "created", "note", "note"
    ]
    assert completed["events"][-1]["metrics"]["views"] == 8
    assert registry.list("channel-a")[0]["id"] == created["id"]
    assert registry.list("channel-b") == []


def test_experiment_validation_and_missing_id(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.sqlite3")
    with pytest.raises(ValueError):
        registry.create(channel_id="", title="x", hypothesis="x",
                        change_description="x", success_metric="x")
    with pytest.raises(ValueError):
        registry.list("channel-a", limit=101)
    with pytest.raises(KeyError):
        registry.add_note("missing", note="no record")

import pytest

from youtube_agent.experiments import ExperimentRegistry


def test_experiment_lifecycle_and_append_only_notes(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.sqlite3")
    created = registry.create(
        tenant_id="tenant-a", channel_id="channel-a", title="New thumbnail",
        hypothesis="A clearer thumbnail may improve click interest",
        change_description="Replace the current thumbnail with a simpler design",
        success_metric="views per impression", baseline={"impressions": 100, "views": 4},
    )
    assert created["status"] == "planned"
    running = registry.add_note(created["id"], tenant_id="tenant-a", note="Variant published", status="running")
    completed = registry.add_note(
        created["id"], tenant_id="tenant-a", note="Review after seven days", status="completed",
        metrics={"impressions": 120, "views": 8},
    )
    assert running["status"] == "running"
    assert completed["status"] == "completed"
    assert [event["event_type"] for event in completed["events"]] == [
        "created", "note", "note"
    ]
    assert completed["events"][-1]["metrics"]["views"] == 8
    assert registry.list("tenant-a", "channel-a")[0]["id"] == created["id"]
    assert registry.list("tenant-a", "channel-b") == []


def test_experiment_validation_and_missing_id(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.sqlite3")
    with pytest.raises(ValueError):
        registry.create(tenant_id="tenant-a", channel_id="", title="x", hypothesis="x",
                        change_description="x", success_metric="x")
    with pytest.raises(ValueError):
        registry.list("tenant-a", "channel-a", limit=101)
    with pytest.raises(KeyError):
        registry.add_note("missing", tenant_id="tenant-a", note="no record")

 
def test_experiment_records_are_isolated_by_tenant(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.sqlite3")
    created = registry.create(
        tenant_id="tenant-a", channel_id="shared-channel", title="Tenant A",
        hypothesis="A", change_description="A", success_metric="A",
    )
    assert registry.list("tenant-b", "shared-channel") == []
    with pytest.raises(KeyError):
        registry.get(created["id"], tenant_id="tenant-b")
    with pytest.raises(KeyError):
        registry.add_note(created["id"], tenant_id="tenant-b", note="unauthorised")
    assert registry.get(created["id"], tenant_id="tenant-a")["events"][0]["event_type"] == "created"


def test_existing_experiment_rows_migrate_to_default_tenant(tmp_path):
    import sqlite3

    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("""CREATE TABLE experiments (
            id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, title TEXT NOT NULL,
            hypothesis TEXT NOT NULL, change_description TEXT NOT NULL,
            success_metric TEXT NOT NULL, baseline_json TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")
        db.execute("""INSERT INTO experiments VALUES
            ('legacy-id', 'channel-a', 'Old', 'H', 'C', 'M', '{}', 'planned', '2025', '2025')""")
    registry = ExperimentRegistry(database)
    assert registry.get("legacy-id", tenant_id="default")["channel_id"] == "channel-a"
    with pytest.raises(KeyError):
        registry.get("legacy-id", tenant_id="tenant-a")


@pytest.mark.parametrize("tenant_id", ["", "   ", "x" * 129, None, 42, "tenant\nother"])
def test_experiment_registry_rejects_invalid_tenant_scope(tmp_path, tenant_id):
    registry = ExperimentRegistry(tmp_path / "invalid-tenant.sqlite3")
    with pytest.raises((ValueError, TypeError), match="tenant_id"):
        registry.create(
            tenant_id=tenant_id, channel_id="channel-a", title="A",
            hypothesis="A", change_description="A", success_metric="A",
        )

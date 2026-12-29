import sqlite3
import time

import pytest

from youtube_agent.runtime import LocalJobRuntime
from youtube_agent.store import JobStore


def make_job(db, kind="draft_script", payload=None):
    return JobStore(db).create_job(
        channel_id="channel-1", kind=kind, payload=payload or {"topic": "Ancient maps", "audience": "curious adults"},
        tenant_id="default", idempotency_key=f"{kind}-one",
    )


def test_runtime_executes_allowlisted_handler_and_persists_result(tmp_path):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db)
    runtime = LocalJobRuntime(
        db, "worker-test",
        handlers={"draft_script": lambda payload: {"script": f"About {payload['topic']}"}},
    )

    result = runtime.run_once()

    assert result == {
        "job_id": job.id, "status": "succeeded",
        "result": {"script": "About Ancient maps"}, "audit_recorded": True,
    }
    assert runtime.get_result(job.id) == {"script": "About Ancient maps"}
    assert JobStore(db).get_job(job.id).status.value == "succeeded"
    from youtube_agent.audit import AuditApprovalStore
    events = AuditApprovalStore(db).list_events(
        tenant_id="default", channel_id="channel-1", job_id=job.id
    )
    assert len(events) == 1
    assert events[0]["action"] == "worker_job_attempt"
    assert events[0]["outcome"] == "succeeded"
    assert events[0]["details"] == {
        "job_kind": "draft_script", "worker_id": "worker-test",
        "result_persisted": True,
    }


def test_runtime_does_not_execute_unknown_job_kind(tmp_path):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db, kind="publish_public")
    called = []
    runtime = LocalJobRuntime(db, "worker-test", handlers={"draft_script": lambda p: called.append(p) or {}})

    result = runtime.run_once()

    assert result["status"] == "failed"
    assert result["error"] == "unsupported_job_kind"
    assert result["audit_recorded"] is True
    assert called == []
    assert runtime.get_result(job.id) is None


def test_runtime_retries_handler_failure_without_exposing_exception(tmp_path):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db)
    def fail(_payload):
        raise RuntimeError("private prompt content must not be returned")
    runtime = LocalJobRuntime(
        db, "worker-test", handlers={"draft_script": fail},
        max_attempts=2, retry_delay_seconds=0,
    )

    result = runtime.run_once()

    assert result == {
        "job_id": job.id, "status": "queued", "error": "handler_runtimeerror",
        "audit_recorded": True,
    }
    assert "private prompt" not in str(result)
    assert runtime.get_result(job.id) is None


def test_runtime_returns_none_when_queue_empty(tmp_path):
    db = tmp_path / "agent.sqlite3"
    runtime = LocalJobRuntime(db, "worker-test", handlers={})
    assert runtime.run_once() is None

def test_worker_cli_processes_at_most_one_job(tmp_path, capsys):
    from youtube_agent.cli import main

    code = main([
        "--db", str(tmp_path / "cli.sqlite3"),
        "--once", "worker",
    ])

    assert code == 0
    assert capsys.readouterr().out == ""


def test_runtime_dispatches_scene_plan_job_to_local_planner(tmp_path):
    import json

    db = tmp_path / "agent.sqlite3"
    output = tmp_path / "project.json"
    job = JobStore(db).create_job(
        channel_id="channel-1", kind="plan_scenes",
        payload={
            "script": "A clear opening sentence. A second sentence explains the subject.",
            "output_path": str(output), "title": "Local workflow test",
        },
        tenant_id="default", idempotency_key="plan-scenes-1",
    )
    runtime = LocalJobRuntime(db, "worker-test")

    result = runtime.run_once()

    assert result["status"] == "succeeded"
    assert result["result"]["plan_path"] == str(output)
    manifest = json.loads(output.read_text(encoding="utf-8"))
    assert manifest["title"] == "Local workflow test"
    assert manifest["scenes"]
    assert runtime.get_result(job.id)["scene_count"] == len(manifest["scenes"])


def test_default_runtime_exposes_only_local_pipeline_handlers():
    from youtube_agent.runtime import DEFAULT_HANDLERS

    assert set(DEFAULT_HANDLERS) == {
        "draft_script", "plan_scenes", "generate_local_scene_images", "generate_local_narration",
        "transcribe_local_audio", "render_local_video", "inspect_local_video",
    }
    assert not {"upload_private", "publish_public", "schedule_publication"} & set(DEFAULT_HANDLERS)



def test_runtime_does_not_persist_result_when_worker_lease_is_lost(tmp_path):
    from youtube_agent.store import JobConflictError

    db = tmp_path / "agent.sqlite3"
    job = make_job(db)

    def lose_lease(_payload):
        with sqlite3.connect(db) as connection:
            connection.execute(
                "UPDATE worker_leases SET expires_at='2000-01-01T00:00:00+00:00' WHERE job_id=?",
                (job.id,),
            )
        return {"script": "This result must not be committed."}

    runtime = LocalJobRuntime(db, "worker-test", handlers={"draft_script": lose_lease})

    with pytest.raises(JobConflictError):
        runtime.run_once()

    assert runtime.get_result(job.id) is None
    assert JobStore(db).get_job(job.id).status.value == "running"
    from youtube_agent.audit import AuditApprovalStore
    events = AuditApprovalStore(db).list_events(
        tenant_id="default", channel_id="channel-1", job_id=job.id
    )
    assert len(events) == 1
    assert events[0]["outcome"] == "lease_lost"
    assert events[0]["details"]["error_code"] == "worker_lease_conflict"


def test_runtime_renews_lease_during_long_running_handler(tmp_path):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db)

    def slow_handler(_payload):
        time.sleep(1.4)
        return {"script": "finished after the original lease window"}

    runtime = LocalJobRuntime(
        db, "worker-test", handlers={"draft_script": slow_handler},
        lease_seconds=1,
    )

    result = runtime.run_once()

    assert result["status"] == "succeeded"
    assert runtime.get_result(job.id) == {
        "script": "finished after the original lease window"
    }


def test_worker_audit_does_not_include_job_payload(tmp_path):
    from youtube_agent.audit import AuditApprovalStore

    db = tmp_path / "agent.sqlite3"
    secret = "operator-private-prompt-marker"
    job = make_job(db, payload={"topic": secret, "audience": "test"})
    runtime = LocalJobRuntime(
        db, "worker-test", handlers={"draft_script": lambda _payload: {"ok": True}},
    )

    result = runtime.run_once()

    events = AuditApprovalStore(db).list_events(
        tenant_id="default", channel_id="channel-1", job_id=job.id
    )
    assert result["audit_recorded"] is True
    assert secret not in str(events)
    assert events[0]["details"]["job_kind"] == "draft_script"


def test_runtime_surfaces_audit_write_failure_without_losing_job_result(tmp_path):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db)
    runtime = LocalJobRuntime(
        db, "worker-test", handlers={"draft_script": lambda _payload: {"script": "ready"}},
    )
    with sqlite3.connect(db) as connection:
        connection.execute(
            """CREATE TRIGGER reject_worker_audit BEFORE INSERT ON audit_events
               WHEN NEW.action='worker_job_attempt'
               BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"""
        )

    result = runtime.run_once()

    assert result["status"] == "succeeded"
    assert result["audit_recorded"] is False
    assert runtime.get_result(job.id) == {"script": "ready"}
    assert JobStore(db).get_job(job.id).status.value == "succeeded"



def test_runtime_rejects_oversized_result_without_persisting_content(tmp_path):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db)
    runtime = LocalJobRuntime(
        db, "worker-test",
        handlers={"draft_script": lambda _payload: {"script": "x" * 2048}},
        max_result_bytes=1024,
        max_attempts=1,
    )

    result = runtime.run_once()

    assert result == {
        "job_id": job.id,
        "status": "failed",
        "error": "handler_valueerror",
        "audit_recorded": True,
    }
    assert runtime.get_result(job.id) is None
    assert "x" * 100 not in str(result)


@pytest.mark.parametrize("limit", [True, 0, 1023, 50 * 1024 * 1024 + 1, "4096"])
def test_runtime_rejects_invalid_result_size_limit(tmp_path, limit):
    with pytest.raises(ValueError, match="max_result_bytes"):
        LocalJobRuntime(tmp_path / "agent.sqlite3", "worker-test", max_result_bytes=limit)


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("lease_seconds", True),
        ("lease_seconds", 1.5),
        ("lease_seconds", 0),
        ("max_attempts", False),
        ("max_attempts", 2.5),
        ("max_attempts", 0),
        ("retry_delay_seconds", True),
        ("retry_delay_seconds", 0.5),
        ("retry_delay_seconds", -1),
    ],
)
def test_runtime_rejects_invalid_worker_limits(tmp_path, option, value):
    with pytest.raises(ValueError, match=option):
        LocalJobRuntime(tmp_path / "agent.sqlite3", "worker-test", **{option: value})

@pytest.mark.parametrize(
    "handler_result",
    [
        {1: "numeric key"}, {True: "boolean key"},
        {"nested": (1, 2)}, {"nested": b"bytes"},
        {"nested": float("inf")}, {"nested": 1e9999},
    ],
)
def test_runtime_rejects_non_json_handler_results(tmp_path, handler_result):
    db = tmp_path / "agent.sqlite3"
    job = make_job(db)
    runtime = LocalJobRuntime(
        db, "worker-test",
        handlers={"draft_script": lambda _payload: handler_result},
        max_attempts=1,
    )

    result = runtime.run_once()

    assert result["status"] == "failed"
    assert result["error"] in {"handler_typeerror", "handler_valueerror"}
    assert runtime.get_result(job.id) is None

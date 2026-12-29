import json

from youtube_agent.runtime import LocalJobRuntime
from youtube_agent.workflow import LocalWorkflowController


def test_workflow_waits_for_script_review_then_queues_scene_plan(tmp_path):
    db = tmp_path / "agent.sqlite3"
    output = tmp_path / "project.json"
    controller = LocalWorkflowController(db)
    workflow = controller.create(
        channel_id="channel-1", topic="Ancient maps", audience="curious adults",
        output_path=str(output), idempotency_key="workflow-1",
    )
    assert workflow["state"] == "drafting_script"
    assert workflow["draft_job"]["kind"] == "draft_script"

    worker = LocalJobRuntime(
        db, "test-worker",
        handlers={"draft_script": lambda payload: {
            "script": "Ancient maps reveal how people understood their world.",
            "fact_check_required": True,
        }},
    )
    worker.run_once()
    waiting = controller.sync(workflow["workflow_id"])
    assert waiting["state"] == "awaiting_script_review"
    assert waiting["script_approval_required"] is True
    assert waiting["scene_plan_job"] is None

    approved = controller.approve_script(
        workflow["workflow_id"], reviewer="operator", rationale="Reviewed the draft and its factual claims.",
    )
    assert approved["state"] == "planning_scenes"
    assert approved["scene_plan_job"]["kind"] == "plan_scenes"

    scene_worker = LocalJobRuntime(db, "scene-worker")
    scene_worker.run_once()
    finished = controller.sync(workflow["workflow_id"])
    assert finished["state"] == "awaiting_scene_review"
    assert finished["asset_and_scene_review_required"] is True
    assert finished["public_actions_enabled"] is False
    manifest = json.loads(output.read_text(encoding="utf-8"))
    assert manifest["scenes"]


def test_workflow_creation_is_idempotent(tmp_path):
    controller = LocalWorkflowController(tmp_path / "agent.sqlite3")
    args = {
        "channel_id": "channel-1", "topic": "Topic", "audience": "Audience",
        "output_path": str(tmp_path / "project.json"), "idempotency_key": "same-request",
    }
    first = controller.create(**args)
    second = controller.create(**args)
    assert first["workflow_id"] == second["workflow_id"]
    assert first["draft_job"]["id"] == second["draft_job"]["id"]


def test_workflow_cannot_approve_before_script_job_succeeds(tmp_path):
    controller = LocalWorkflowController(tmp_path / "agent.sqlite3")
    workflow = controller.create(
        channel_id="channel-1", topic="Topic", audience="Audience",
        output_path=str(tmp_path / "project.json"), idempotency_key="not-ready",
    )
    try:
        controller.approve_script(
            workflow["workflow_id"], reviewer="operator", rationale="Not ready yet",
        )
    except ValueError as exc:
        assert "not awaiting script review" in str(exc).lower()
    else:
        raise AssertionError("approval must be rejected before the draft job completes")

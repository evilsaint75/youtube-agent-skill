import json

import pytest

from youtube_agent.asset_reviews import AssetReviewStore
from youtube_agent.runtime import LocalJobRuntime
from youtube_agent.workflow import LocalWorkflowController


def test_workflow_waits_for_script_review_then_queues_scene_plan(tmp_path):
    db = tmp_path / "agent.sqlite3"
    output = tmp_path / "project.json"
    controller = LocalWorkflowController(db)
    workflow = controller.create(
        channel_id="channel-1", topic="Ancient maps", audience="curious adults",
        output_path=str(output), idempotency_key="workflow-1", intended_use="monetized_youtube",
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
    waiting = controller.sync_active()[0]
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
        "output_path": str(tmp_path / "project.json"), "idempotency_key": "same-request", "intended_use": "monetized_youtube",
    }
    first = controller.create(**args)
    second = controller.create(**args)
    assert first["workflow_id"] == second["workflow_id"]
    assert first["draft_job"]["id"] == second["draft_job"]["id"]


def test_workflow_cannot_approve_before_script_job_succeeds(tmp_path):
    controller = LocalWorkflowController(tmp_path / "agent.sqlite3")
    workflow = controller.create(
        channel_id="channel-1", topic="Topic", audience="Audience",
        output_path=str(tmp_path / "project.json"), idempotency_key="not-ready", intended_use="monetized_youtube",
    )
    try:
        controller.approve_script(
            workflow["workflow_id"], reviewer="operator", rationale="Not ready yet",
        )
    except ValueError as exc:
        assert "not awaiting script review" in str(exc).lower()
    else:
        raise AssertionError("approval must be rejected before the draft job completes")


def test_workflow_runs_reviewed_assets_through_narration_subtitles_render_and_qa(tmp_path):
    db = tmp_path / "agent.sqlite3"
    manifest_path = tmp_path / "project.json"
    controller = LocalWorkflowController(db)
    workflow = controller.create(
        channel_id="channel-1", topic="Ancient maps", audience="curious adults",
        output_path=str(manifest_path), idempotency_key="full-local-flow", intended_use="monetized_youtube",
    )
    draft_worker = LocalJobRuntime(
        db, "draft-worker",
        handlers={"draft_script": lambda payload: {
            "script": "Ancient maps reveal how people understood their world.",
        }},
    )
    draft_worker.run_once()
    controller.sync(workflow["workflow_id"])
    controller.approve_script(
        workflow["workflow_id"], reviewer="operator", rationale="Claims reviewed against supplied sources.",
    )
    scene_worker = LocalJobRuntime(db, "scene-worker")
    scene_worker.run_once()
    controller.sync(workflow["workflow_id"])

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for scene in manifest["scenes"]:
        asset = manifest_path.parent / scene["image"]
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(b"reviewed-image-placeholder")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    manifest["intended_use"] = "monetized_youtube"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    ledger = AssetReviewStore(tmp_path / ".agent3" / "asset_reviews.sqlite3")
    for index in range(1, len(manifest["scenes"]) + 1):
        ledger.record_visual_review(
            project_path=manifest_path, scene_index=index, decision="approved",
            reviewer="operator", rationale="Reviewed scene visual",
        )
        ledger.record_rights(
            project_path=manifest_path, scene_index=index, decision="cleared",
            rights_basis="Original artwork", permitted_use="monetized_youtube",
            evidence_description="Created by the channel operator", reviewer="operator",
        )
    waiting = controller.approve_scene_assets(
        workflow["workflow_id"], reviewer="operator",
        rationale="Every scene visual and rights record reviewed",
    )
    assert waiting["state"] == "narrating"

    narration_path = tmp_path / "voice.wav"
    def make_audio(payload):
        narration_path.write_bytes(b"audio")
        return {"output": str(narration_path), "provider": "test-local"}
    LocalJobRuntime(
        db, "narration-worker",
        handlers={"generate_local_narration": make_audio},
    ).run_once()
    assert controller.sync(workflow["workflow_id"])["state"] == "transcribing"

    subtitle_path = tmp_path / "captions.srt"
    def make_srt(payload):
        subtitle_path.write_text("1\\n00:00:00,000 --> 00:00:01,000\\nAncient maps.\\n", encoding="utf-8")
        return {"output": str(subtitle_path)}
    LocalJobRuntime(
        db, "transcription-worker",
        handlers={"transcribe_local_audio": make_srt},
    ).run_once()
    assert controller.sync(workflow["workflow_id"])["state"] == "rendering"

    video_path = tmp_path / "finished.mp4"
    def make_video(payload):
        video_path.write_bytes(b"video")
        return {"output": str(video_path)}
    LocalJobRuntime(
        db, "render-worker",
        handlers={"render_local_video": make_video},
    ).run_once()
    assert controller.sync(workflow["workflow_id"])["state"] == "inspecting"

    def inspect(payload):
        return {"passed": True, "video_path": payload["video_path"]}
    LocalJobRuntime(
        db, "qa-worker",
        handlers={"inspect_local_video": inspect},
    ).run_once()
    final = controller.sync(workflow["workflow_id"])
    assert final["state"] == "awaiting_final_review"
    assert final["final_review_required"] is True
    assert final["public_actions_enabled"] is False
    completed = controller.approve_final_review(
        workflow["workflow_id"], reviewer="operator", rationale="Reviewed final render and technical QA.",
    )
    assert completed["state"] == "completed_local_reviewed"
    assert completed["public_actions_enabled"] is False


def test_workflow_asset_gate_rejects_missing_scene_files(tmp_path):
    db = tmp_path / "agent.sqlite3"
    manifest_path = tmp_path / "project.json"
    controller = LocalWorkflowController(db)
    workflow = controller.create(
        channel_id="channel-1", topic="Topic", audience="Audience",
        output_path=str(manifest_path), idempotency_key="missing-assets", intended_use="monetized_youtube",
    )
    worker = LocalJobRuntime(
        db, "draft-worker",
        handlers={"draft_script": lambda payload: {"script": "A reviewed sentence."}},
    )
    worker.run_once()
    controller.sync(workflow["workflow_id"])
    controller.approve_script(
        workflow["workflow_id"], reviewer="operator", rationale="Reviewed",
    )
    LocalJobRuntime(db, "scene-worker").run_once()
    controller.sync(workflow["workflow_id"])

    try:
        controller.approve_scene_assets(
            workflow["workflow_id"], reviewer="operator", rationale="Reviewed",
            
        )
    except ValueError as exc:
        assert "missing or empty" in str(exc).lower()
    else:
        raise AssertionError("asset approval must fail when scene files are absent")



def test_workflow_can_generate_scene_assets_locally_before_human_review(tmp_path):
    db = tmp_path / "agent.sqlite3"
    controller = LocalWorkflowController(db)
    workflow = controller.create(
        channel_id="channel-1", topic="Ancient maps", audience="curious adults",
        output_path=str(tmp_path / "project.json"), idempotency_key="local-generation",
        intended_use="monetized_youtube", generate_images=True,
    )
    LocalJobRuntime(db, "draft-worker", handlers={"draft_script": lambda payload: {"script": "A short reviewed script."}}).run_once()
    controller.sync(workflow["workflow_id"])
    controller.approve_script(workflow["workflow_id"], reviewer="operator", rationale="Reviewed")
    LocalJobRuntime(db, "scene-worker").run_once()
    generating = controller.sync(workflow["workflow_id"])
    assert generating["state"] == "generating_assets"
    assert generating["asset_generation_job"]
    assert generating["asset_generation_job"]["kind"] == "generate_local_scene_images"
    image_worker = LocalJobRuntime(
        db, "image-worker",
        handlers={"generate_local_scene_images": lambda payload: {"status": "completed", "completed_count": 1}},
    )
    while image_worker.run_once() is not None:
        generating = controller.sync(workflow["workflow_id"])
        if generating["state"] != "generating_assets":
            break
    waiting = generating
    assert waiting["state"] == "awaiting_scene_review"
    assert waiting["asset_and_scene_review_required"] is True
    assert waiting["public_actions_enabled"] is False



def test_workflow_preserves_selected_editorial_context_for_review(tmp_path):
    controller = LocalWorkflowController(tmp_path / "agent.sqlite3")
    workflow = controller.create(
        channel_id="channel-editorial",
        topic="Ancient Roman roads",
        audience="History enthusiasts",
        output_path=str(tmp_path / "roman-roads.json"),
        idempotency_key="editorial-topic-001",
        intended_use="noncommercial_youtube",
        editorial_context={
            "selected_score": 7.5,
            "source": {"source_id": "feed-article-42", "publisher": "History Journal"},
            "analytics_adjustment": 0.5,
            "selection_method": "explicit_operator_selection_from_ranked_topic",
        },
    )
    assert workflow["config"]["topic"] == "Ancient Roman roads"
    assert workflow["config"]["editorial_context"]["selected_score"] == 7.5
    assert workflow["config"]["editorial_context"]["source"]["source_id"] == "feed-article-42"
    assert workflow["config"]["editorial_context"]["analytics_adjustment"] == 0.5


def test_workflow_rejects_oversized_editorial_context(tmp_path):
    controller = LocalWorkflowController(tmp_path / "agent.sqlite3")
    with pytest.raises(ValueError, match="16 KiB"):
        controller.create(
            channel_id="channel-editorial",
            topic="Topic",
            audience="Audience",
            output_path=str(tmp_path / "topic.json"),
            idempotency_key="editorial-topic-too-large",
            intended_use="noncommercial_youtube",
            editorial_context={"evidence": "x" * 17000},
        )

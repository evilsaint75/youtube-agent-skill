from youtube_agent.policy import Decision, evaluate_action


def test_read_and_draft_actions_are_allowed():
    assert evaluate_action("research").decision == Decision.ALLOW
    assert evaluate_action("draft_script").decision == Decision.ALLOW


def test_local_narration_is_allowed_without_quota_or_network():
    result = evaluate_action("generate_local_narration")
    assert result.decision == Decision.ALLOW
    assert "Local processing" in result.reason


def test_publication_requires_exact_approval():
    assert evaluate_action("publish_public").decision == Decision.REQUIRE_APPROVAL
    assert evaluate_action("publish_public", has_exact_approval=True).decision == Decision.ALLOW


def test_paid_generation_is_always_denied():
    assert evaluate_action("generate_media", has_exact_approval=True).decision == Decision.DENY
    assert evaluate_action("generate_media", within_budget=True, has_exact_approval=True).decision == Decision.DENY


def test_free_generation_requires_verified_allowance():
    assert evaluate_action("generate_free_media").decision == Decision.DENY
    assert evaluate_action("generate_free_media", free_quota_available=True).decision == Decision.ALLOW


def test_unknown_and_sensitive_actions_fail_closed():
    assert evaluate_action("invent_action").decision == Decision.DENY
    assert evaluate_action("delete_video", has_exact_approval=True).decision == Decision.DENY


def test_local_production_pipeline_actions_are_allowed_without_paid_quota():
    for action in (
        "plan_scenes",
        "generate_local_narration",
        "transcribe_local_audio",
        "render_local_video",
        "inspect_local_video",
    ):
        assert evaluate_action(action).decision == Decision.ALLOW

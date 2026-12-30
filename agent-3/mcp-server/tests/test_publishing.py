from datetime import UTC, datetime, timedelta

import pytest

from youtube_agent.audit import AuditApprovalStore
from youtube_agent.publishing import (
    PublishingPreconditionError,
    build_publish_approval_scope,
    build_status_update_body,
    classify_publish_reconciliation,
    execute_approved_publish_transition,
    execute_publish_transition,
    normalize_publish_at,
    request_publish_approval,
    require_trusted_schedule_provenance,
    reserve_publish_approval,
    validate_publish_precondition,
    video_resource_fingerprint,
)

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


def private_video(**changes):
    video = {
        "video_id": "abcdefghijk",
        "channel_id": "UC123",
        "title": "Approved title",
        "description": "Approved description",
        "tags": ["one", "two"],
        "category_id": "22",
        "privacy_status": "private",
        "embeddable": True,
        "license": "youtube",
        "public_stats_viewable": False,
        "made_for_kids": False,
        "self_declared_made_for_kids": False,
        "published_at": "2026-12-30T11:00:00Z",
        "publish_at": None,
    }
    video.update(changes)
    return video


def test_normalize_publish_at_converts_timezone_to_utc():
    assert normalize_publish_at(
        "2026-12-30T14:30:00+02:00", now=NOW
    ) == "2026-12-30T12:30:00Z"


@pytest.mark.parametrize("value", [
    "2026-12-30T13:00:00",
    "not-a-date",
    "",
    "2026-12-30T12:05:00Z",
    "2026-12-30T11:59:00Z",
])
def test_normalize_publish_at_rejects_naive_invalid_past_and_too_soon(value):
    with pytest.raises(PublishingPreconditionError):
        normalize_publish_at(value, now=NOW)


def test_normalize_publish_at_rejects_naive_clock():
    with pytest.raises(PublishingPreconditionError, match="current time"):
        normalize_publish_at(
            "2026-12-30T13:00:00Z",
            now=datetime(2026, 12, 30, 12, 0),
        )


def test_build_immediate_public_body_preserves_writable_status_fields():
    body = build_status_update_body(private_video(), target_privacy="public", now=NOW)
    assert body == {
        "id": "abcdefghijk",
        "status": {
            "privacyStatus": "public",
            "embeddable": True,
            "license": "youtube",
            "publicStatsViewable": False,
            "selfDeclaredMadeForKids": False,
        },
    }


def test_build_scheduled_private_body_explicitly_keeps_private():
    body = build_status_update_body(
        private_video(), target_privacy="private",
        publish_at="2026-12-30T14:30:00+02:00", now=NOW,
    )
    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["publishAt"] == "2026-12-30T12:30:00Z"


@pytest.mark.parametrize("changes", [
    {"privacy_status": "unlisted"},
    {"privacy_status": "public"},
    {"publish_at": "2027-01-01T00:00:00Z"},
    {"embeddable": "yes"},
    {"license": "unknown"},
])
def test_build_status_update_body_rejects_unsafe_current_state(changes):
    with pytest.raises(PublishingPreconditionError):
        build_status_update_body(
            private_video(**changes), target_privacy="public", now=NOW,
        )


def test_build_status_update_body_fails_closed_if_a_writable_status_field_is_missing():
    video = private_video()
    del video["embeddable"]
    with pytest.raises(PublishingPreconditionError, match="embeddable value is missing"):
        build_status_update_body(video, target_privacy="public", now=NOW)


def test_build_status_update_body_rejects_invalid_targets_and_schedule_combinations():
    video = private_video()
    with pytest.raises(PublishingPreconditionError):
        build_status_update_body(video, target_privacy="unlisted", now=NOW)
    with pytest.raises(PublishingPreconditionError):
        build_status_update_body(video, target_privacy="public", publish_at="2027-01-01T00:00:00Z", now=NOW)
    with pytest.raises(PublishingPreconditionError):
        build_status_update_body(video, target_privacy="private", now=NOW)


def test_fingerprint_changes_when_approved_resource_field_changes():
    baseline = video_resource_fingerprint(private_video())
    assert baseline == video_resource_fingerprint(private_video())
    assert baseline != video_resource_fingerprint(private_video(title="Externally edited"))
    assert baseline != video_resource_fingerprint(private_video(privacy_status="unlisted"))


def test_fingerprint_ignores_unprojected_provider_fields():
    video = private_video(untrusted_extra_field="ignored")
    assert video_resource_fingerprint(video) == video_resource_fingerprint(private_video())



def test_publish_approval_scope_binds_identity_resource_and_exact_target():
    scope = build_publish_approval_scope(
        private_video(), account_subject="google-subject-123",
        job_id="job-123", operation_id="op-123",
        target_privacy="private",
        publish_at="2026-12-30T14:30:00+02:00", now=NOW,
    )
    assert scope == {
        "account_subject_hash": __import__("hashlib").sha256(
            b"google-subject-123"
        ).hexdigest(),
        "channel_id": "UC123",
        "video_id": "abcdefghijk",
        "job_id": "job-123",
        "operation_id": "op-123",
        "action": "publish_video",
        "expected_privacy_status": "private",
        "resource_fingerprint": video_resource_fingerprint(private_video()),
        "target_privacy_status": "private",
        "publish_at": "2026-12-30T12:30:00Z",
    }
    assert "google-subject-123" not in str(scope)


def test_publish_approval_scope_changes_for_every_transition_dimension():
    baseline = build_publish_approval_scope(
        private_video(), account_subject="subject-a",
        job_id="job-a", operation_id="op-a",
        target_privacy="public", now=NOW,
    )
    variants = [
        build_publish_approval_scope(
            private_video(title="Edited"), account_subject="subject-a",
            job_id="job-a", operation_id="op-a",
            target_privacy="public", now=NOW,
        ),
        build_publish_approval_scope(
            private_video(), account_subject="subject-b",
            job_id="job-a", operation_id="op-a",
            target_privacy="public", now=NOW,
        ),
        build_publish_approval_scope(
            private_video(), account_subject="subject-a",
            job_id="job-b", operation_id="op-a",
            target_privacy="public", now=NOW,
        ),
        build_publish_approval_scope(
            private_video(), account_subject="subject-a",
            job_id="job-a", operation_id="op-b",
            target_privacy="public", now=NOW,
        ),
    ]
    assert all(variant != baseline for variant in variants)


def test_publish_approval_scope_rejects_invalid_transition_before_approval():
    with pytest.raises(PublishingPreconditionError):
        build_publish_approval_scope(
            private_video(privacy_status="unlisted"),
            account_subject="subject-a", job_id="job-a",
            operation_id="op-a", target_privacy="public", now=NOW,
        )
    with pytest.raises(PublishingPreconditionError):
        build_publish_approval_scope(
            private_video(), account_subject="subject-a",
            job_id="job-a", operation_id="op-a",
            target_privacy="private", publish_at="2026-12-30T12:01:00Z",
            now=NOW,
        )


def test_publish_approval_request_is_reserved_only_for_exact_publication_scope(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    result = request_publish_approval(
        store, private_video(), tenant_id="tenant-a",
        account_subject="subject-a", job_id="job-publish",
        operation_id="publish-op-1", target_privacy="public",
        requested_by="operator", now=NOW,
    )
    request, scope = result["request"], result["scope"]
    assert request["action"] == "publish_video"
    assert request["scope_hash"]
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved",
        decided_by="operator",
    )

    reservation = reserve_publish_approval(
        store, tenant_id="tenant-a", scope=scope, reserved_by="publisher",
    )
    assert reservation
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=scope, reserved_by="publisher-replay",
    ) is None
    assert store.finalize_approval_reservation(
        reservation, consumed_by="publisher",
    )
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=scope, reserved_by="publisher-replay",
    ) is None


def test_publish_approval_reservation_rejects_tampered_scope_shape(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(PublishingPreconditionError, match="scope is incomplete"):
        reserve_publish_approval(
            store, tenant_id="tenant-a",
            scope={"action": "upload_private"}, reserved_by="publisher",
        )
    with pytest.raises(PublishingPreconditionError, match="target is invalid"):
        reserve_publish_approval(
            store, tenant_id="tenant-a",
            scope={
                "account_subject_hash": "a" * 64, "channel_id": "UC123",
                "video_id": "abcdefghijk", "job_id": "job-publish",
                "operation_id": "op-1", "action": "upload_private",
                "expected_privacy_status": "private",
                "resource_fingerprint": "b" * 64,
                "target_privacy_status": "public", "publish_at": None,
            },
            reserved_by="publisher",
        )


@pytest.mark.parametrize("schedule", [
    "2027-01-01T12:00:00",
    "2027-01-01T12:00:00+01:00",
    "2020-01-01T00:00:00Z",
])
def test_publish_approval_reservation_rejects_noncanonical_or_invalid_schedule(tmp_path, schedule):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    now = datetime.now(UTC)
    future = (now.replace(microsecond=0) + timedelta(minutes=30))
    scope = build_publish_approval_scope(
        private_video(), account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="private",
        publish_at=future.isoformat().replace("+00:00", "Z"), now=now,
    )
    scope["publish_at"] = schedule
    with pytest.raises(PublishingPreconditionError):
        reserve_publish_approval(
            store, tenant_id="tenant-a", scope=scope, reserved_by="publisher",
        )


def test_publish_approval_reservation_rejects_schedule_that_is_too_soon(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    now = datetime.now(UTC)
    too_soon = (now.replace(microsecond=0) + __import__("datetime").timedelta(minutes=2))
    scope = build_publish_approval_scope(
        private_video(), account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="private",
        publish_at=(now.replace(microsecond=0) + __import__("datetime").timedelta(minutes=30)).isoformat().replace("+00:00", "Z"),
        now=now,
    )
    scope["publish_at"] = too_soon.isoformat().replace("+00:00", "Z")
    with pytest.raises(PublishingPreconditionError, match="future"):
        reserve_publish_approval(
            store, tenant_id="tenant-a", scope=scope, reserved_by="publisher",
        )


def test_validate_publish_precondition_returns_body_for_exact_approved_state():
    video = private_video()
    scope = build_publish_approval_scope(
        video, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    body = validate_publish_precondition(
        video, scope=scope, account_subject="subject-a", now=NOW,
    )
    assert body["id"] == video["video_id"]
    assert body["status"]["privacyStatus"] == "public"


@pytest.mark.parametrize("changes", [
    {"video_id": "different-video"},
    {"channel_id": "UC-other"},
    {"title": "Externally edited"},
    {"privacy_status": "unlisted"},
    {"publish_at": "2027-01-01T00:00:00Z"},
])
def test_validate_publish_precondition_rejects_changed_resource(changes):
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    with pytest.raises(PublishingPreconditionError):
        validate_publish_precondition(
            private_video(**changes), scope=scope,
            account_subject="subject-a", now=NOW,
        )


def test_validate_publish_precondition_rejects_wrong_account():
    video = private_video()
    scope = build_publish_approval_scope(
        video, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    with pytest.raises(PublishingPreconditionError, match="account"):
        validate_publish_precondition(
            video, scope=scope, account_subject="subject-b", now=NOW,
        )


def test_validate_publish_precondition_rejects_expired_schedule():
    video = private_video()
    scope = build_publish_approval_scope(
        video, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="private",
        publish_at="2026-12-30T12:30:00Z", now=NOW,
    )
    with pytest.raises(PublishingPreconditionError, match="future"):
        validate_publish_precondition(
            video, scope=scope, account_subject="subject-a",
            now=datetime(2026, 12, 30, 12, 25, tzinfo=UTC),
        )


def test_schedule_requires_exact_immutable_upload_provenance(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    video = private_video()
    event = store.append_event(
        tenant_id="tenant-a", actor="uploader", channel_id=video["channel_id"],
        job_id="upload-job", action="youtube.upload.private_unlisted",
        outcome="uploaded_verified", details={"video_id": video["video_id"]},
    )
    store.record_upload_provenance(
        tenant_id="tenant-a", account_subject="subject-a",
        channel_id=video["channel_id"], video_id=video["video_id"],
        job_id="upload-job", published_at=video["published_at"],
        operation_id="upload-operation", audit_reference=event["id"],
    )
    provenance = require_trusted_schedule_provenance(
        store, video, tenant_id="tenant-a", account_subject="subject-a",
    )
    assert provenance["operation_id"] == "upload-operation"


@pytest.mark.parametrize("tenant_id,account_subject,changes", [
    ("tenant-b", "subject-a", {}),
    ("tenant-a", "subject-b", {}),
    ("tenant-a", "subject-a", {"published_at": "2026-12-30T11:01:00Z"}),
    ("tenant-a", "subject-a", {"privacy_status": "unlisted"}),
    ("tenant-a", "subject-a", {"publish_at": "2027-01-01T00:00:00Z"}),
])
def test_schedule_provenance_rejects_missing_or_mismatched_baseline(
    tmp_path, tenant_id, account_subject, changes,
):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    video = private_video()
    event = store.append_event(
        tenant_id="tenant-a", actor="uploader", channel_id=video["channel_id"],
        job_id="upload-job", action="youtube.upload.private_unlisted",
        outcome="uploaded_verified", details={"video_id": video["video_id"]},
    )
    store.record_upload_provenance(
        tenant_id="tenant-a", account_subject="subject-a",
        channel_id=video["channel_id"], video_id=video["video_id"],
        job_id="upload-job", published_at=video["published_at"],
        operation_id="upload-operation", audit_reference=event["id"],
    )
    with pytest.raises(PublishingPreconditionError):
        require_trusted_schedule_provenance(
            store, private_video(**changes), tenant_id=tenant_id,
            account_subject=account_subject,
        )


def test_reconciliation_recognizes_exact_immediate_public_target():
    video = private_video()
    scope = build_publish_approval_scope(
        video, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    observed = private_video(privacy_status="public")
    assert classify_publish_reconciliation(observed, scope=scope) == "completed"


def test_reconciliation_recognizes_exact_scheduled_target():
    video = private_video()
    schedule = "2026-12-30T12:30:00Z"
    scope = build_publish_approval_scope(
        video, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="private",
        publish_at=schedule, now=NOW,
    )
    observed = private_video(publish_at=schedule)
    assert classify_publish_reconciliation(observed, scope=scope) == "completed"


def test_reconciliation_allows_only_precondition_classification_not_retry_authority():
    video = private_video()
    scope = build_publish_approval_scope(
        video, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    assert classify_publish_reconciliation(video, scope=scope) == "precondition_unchanged"


@pytest.mark.parametrize("observed", [
    None,
    private_video(privacy_status="unlisted"),
    private_video(privacy_status="public", title="Different title"),
    private_video(publish_at="2027-01-01T00:00:00Z"),
    private_video(channel_id="UC-other"),
    private_video(video_id="lmnopqrstuv"),
])
def test_reconciliation_fails_closed_for_ambiguous_or_third_state(observed):
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    assert classify_publish_reconciliation(observed, scope=scope) == "manual_intervention"


def test_execute_publish_transition_updates_once_and_verifies_readback():
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    reads = iter([original, private_video(privacy_status="public")])
    updates = []
    result = execute_publish_transition(
        scope=scope, account_subject="subject-a",
        read_video=lambda video_id: next(reads),
        update_video=updates.append, now=NOW,
    )
    assert result == {"outcome": "completed", "reason": "verified_readback"}
    assert len(updates) == 1
    assert updates[0]["id"] == original["video_id"]


def test_execute_publish_transition_reconciles_ambiguous_update_without_retry():
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    reads = iter([original, private_video(privacy_status="public")])
    calls = []

    def update(body):
        calls.append(body)
        raise TimeoutError("ambiguous network failure")

    result = execute_publish_transition(
        scope=scope, account_subject="subject-a",
        read_video=lambda video_id: next(reads),
        update_video=update, now=NOW,
    )
    assert result == {"outcome": "completed", "reason": "verified_readback"}
    assert len(calls) == 1


def test_execute_publish_transition_never_retries_unchanged_state():
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    reads = iter([original, original])
    calls = []

    def update(body):
        calls.append(body)
        raise TimeoutError("update outcome unknown")

    result = execute_publish_transition(
        scope=scope, account_subject="subject-a",
        read_video=lambda video_id: next(reads),
        update_video=update, now=NOW,
    )
    assert result == {"outcome": "manual_intervention", "reason": "update_failed"}
    assert len(calls) == 1


def test_execute_publish_transition_blocks_write_on_precondition_drift():
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    calls = []
    result = execute_publish_transition(
        scope=scope, account_subject="subject-a",
        read_video=lambda video_id: private_video(title="changed"),
        update_video=calls.append, now=NOW,
    )
    assert result == {"outcome": "manual_intervention", "reason": "precondition_mismatch"}
    assert calls == []


def test_execute_publish_transition_requires_successful_readback():
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    calls = []

    def read(video_id):
        if not calls:
            return original
        raise TimeoutError("readback unavailable")

    result = execute_publish_transition(
        scope=scope, account_subject="subject-a",
        read_video=read, update_video=calls.append, now=NOW,
    )
    assert result == {"outcome": "manual_intervention", "reason": "readback_failed"}
    assert len(calls) == 1


def test_publish_reconciliation_fails_closed_on_malformed_readback():
    original = private_video()
    scope = build_publish_approval_scope(
        original, account_subject="subject-a", job_id="job-a",
        operation_id="op-a", target_privacy="public", now=NOW,
    )
    malformed = private_video(description=float("nan"), privacy_status="public")
    assert classify_publish_reconciliation(malformed, scope=scope) == "manual_intervention"


def test_approved_publish_orchestrator_consumes_exact_approval_after_readback(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    original = private_video()
    requested = request_publish_approval(
        store, original, tenant_id="tenant-a", account_subject="subject-a",
        job_id="job-a", operation_id="op-a", target_privacy="public",
        requested_by="operator", now=NOW,
    )
    store.decide_approval(
        requested["request"]["id"], tenant_id="tenant-a",
        decision="approved", decided_by="operator",
    )
    states = [original, original, private_video(privacy_status="public")]
    updates = []

    def read_video(video_id):
        assert video_id == original["video_id"]
        return states.pop(0)

    def update_video(body):
        updates.append(body)

    result = execute_approved_publish_transition(
        store, tenant_id="tenant-a", scope=requested["scope"],
        account_subject="subject-a", reserved_by="publisher",
        granted_scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
        read_video=read_video, update_video=update_video, now=NOW,
    )
    assert result == {"outcome": "completed", "reason": "verified_readback"}
    assert len(updates) == 1
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=requested["scope"],
        reserved_by="replay",
    ) is None


def test_approved_publish_orchestrator_releases_reservation_on_preflight_drift(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    original = private_video()
    requested = request_publish_approval(
        store, original, tenant_id="tenant-a", account_subject="subject-a",
        job_id="job-a", operation_id="op-a", target_privacy="public",
        requested_by="operator", now=NOW,
    )
    store.decide_approval(
        requested["request"]["id"], tenant_id="tenant-a",
        decision="approved", decided_by="operator",
    )
    updates = []
    result = execute_approved_publish_transition(
        store, tenant_id="tenant-a", scope=requested["scope"],
        account_subject="subject-a", reserved_by="publisher",
        granted_scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
        read_video=lambda video_id: private_video(title="Changed after approval"),
        update_video=lambda body: updates.append(body), now=NOW,
    )
    assert result == {
        "outcome": "manual_intervention",
        "reason": "preflight_failed",
    }
    assert updates == []
    # A proven pre-write failure releases the reservation, so a fresh review
    # or corrected operation can proceed without leaving a false ambiguity lock.
    reservation = reserve_publish_approval(
        store, tenant_id="tenant-a", scope=requested["scope"],
        reserved_by="operator-reconciliation",
    )
    assert reservation


def test_approved_publish_orchestrator_keeps_reservation_if_consumption_fails(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    original = private_video()
    requested = request_publish_approval(
        store, original, tenant_id="tenant-a", account_subject="subject-a",
        job_id="job-a", operation_id="op-a", target_privacy="public",
        requested_by="operator", now=NOW,
    )
    store.decide_approval(
        requested["request"]["id"], tenant_id="tenant-a",
        decision="approved", decided_by="operator",
    )

    class FinalizationFailureStore:
        def __getattr__(self, name):
            return getattr(store, name)

        def finalize_approval_reservation(self, reservation, *, consumed_by):
            return False

    reads = [original, original, private_video(privacy_status="public")]
    updates = []
    result = execute_approved_publish_transition(
        FinalizationFailureStore(), tenant_id="tenant-a", scope=requested["scope"],
        account_subject="subject-a", reserved_by="publisher",
        granted_scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
        read_video=lambda video_id: reads.pop(0),
        update_video=lambda body: updates.append(body), now=NOW,
    )
    assert result == {
        "outcome": "manual_intervention",
        "reason": "approval_finalization_failed",
    }
    assert len(updates) == 1
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=requested["scope"],
        reserved_by="replay",
    ) is None


def test_approved_publish_orchestrator_keeps_ambiguous_approval_reserved(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    original = private_video()
    requested = request_publish_approval(
        store, original, tenant_id="tenant-a", account_subject="subject-a",
        job_id="job-a", operation_id="op-a", target_privacy="public",
        requested_by="operator", now=NOW,
    )
    store.decide_approval(
        requested["request"]["id"], tenant_id="tenant-a",
        decision="approved", decided_by="operator",
    )
    reads = [original, original, original]
    calls = []

    def update_video(body):
        calls.append(body)
        raise TimeoutError("unknown remote outcome")

    result = execute_approved_publish_transition(
        store, tenant_id="tenant-a", scope=requested["scope"],
        account_subject="subject-a", reserved_by="publisher",
        granted_scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
        read_video=lambda video_id: reads.pop(0),
        update_video=update_video, now=NOW,
    )
    assert result == {"outcome": "manual_intervention", "reason": "update_failed"}
    assert len(calls) == 1
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=requested["scope"],
        reserved_by="replay",
    ) is None


def test_approved_publish_orchestrator_requires_explicit_oauth_scope(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(PublishingPreconditionError, match="youtube.force-ssl"):
        execute_approved_publish_transition(
            store, tenant_id="tenant-a", scope={},
            account_subject="subject-a", reserved_by="publisher",
            granted_scopes=["https://www.googleapis.com/auth/youtube.upload"],
            read_video=lambda video_id: None, update_video=lambda body: None,
            now=NOW,
        )



def test_approved_scheduled_publish_requires_and_uses_trusted_upload_provenance(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    original = private_video()
    upload_event = store.append_event(
        tenant_id="tenant-a", actor="uploader", channel_id=original["channel_id"],
        job_id="upload-job", action="youtube.upload.private_unlisted",
        outcome="uploaded_verified", details={"video_id": original["video_id"]},
    )
    store.record_upload_provenance(
        tenant_id="tenant-a", account_subject="subject-a",
        channel_id=original["channel_id"], video_id=original["video_id"],
        job_id="upload-job", published_at=original["published_at"],
        operation_id="upload-operation", audit_reference=upload_event["id"],
    )
    schedule = "2026-12-30T13:30:00Z"
    requested = request_publish_approval(
        store, original, tenant_id="tenant-a", account_subject="subject-a",
        job_id="publish-job", operation_id="publish-operation",
        target_privacy="private", publish_at=schedule,
        requested_by="operator", now=NOW,
    )
    store.decide_approval(
        requested["request"]["id"], tenant_id="tenant-a",
        decision="approved", decided_by="operator",
    )
    states = [
        original,
        original,
        private_video(publish_at=schedule),
    ]
    updates = []

    result = execute_approved_publish_transition(
        store, tenant_id="tenant-a", scope=requested["scope"],
        account_subject="subject-a", reserved_by="publisher",
        granted_scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
        read_video=lambda video_id: states.pop(0),
        update_video=lambda body: updates.append(body), now=NOW,
    )

    assert result == {"outcome": "completed", "reason": "verified_readback"}
    assert len(updates) == 1
    assert updates[0]["status"]["privacyStatus"] == "private"
    assert updates[0]["status"]["publishAt"] == schedule
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=requested["scope"],
        reserved_by="replay",
    ) is None


def test_approved_scheduled_publish_fails_closed_without_trusted_provenance(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    original = private_video()
    schedule = "2026-12-30T13:30:00Z"
    requested = request_publish_approval(
        store, original, tenant_id="tenant-a", account_subject="subject-a",
        job_id="publish-job", operation_id="publish-operation",
        target_privacy="private", publish_at=schedule,
        requested_by="operator", now=NOW,
    )
    store.decide_approval(
        requested["request"]["id"], tenant_id="tenant-a",
        decision="approved", decided_by="operator",
    )
    updates = []

    result = execute_approved_publish_transition(
        store, tenant_id="tenant-a", scope=requested["scope"],
        account_subject="subject-a", reserved_by="publisher",
        granted_scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
        read_video=lambda video_id: original,
        update_video=lambda body: updates.append(body), now=NOW,
    )

    assert result == {
        "outcome": "manual_intervention",
        "reason": "preflight_failed",
    }
    assert updates == []
    assert reserve_publish_approval(
        store, tenant_id="tenant-a", scope=requested["scope"],
        reserved_by="operator-reconciliation",
    )

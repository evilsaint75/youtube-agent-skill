import sqlite3
import time

import pytest

from youtube_agent.audit import AuditApprovalStore, canonical_scope_hash


def test_scope_hash_is_canonical():
    assert canonical_scope_hash({"video": "v1", "privacy": "private"}) == canonical_scope_hash(
        {"privacy": "private", "video": "v1"}
    )
    assert canonical_scope_hash({"video": "v1"}) != canonical_scope_hash({"video": "v2"})


def test_audit_events_are_channel_scoped_and_append_only(tmp_path):
    path = tmp_path / "audit.sqlite3"
    store = AuditApprovalStore(path)
    event = store.append_event(
        tenant_id="tenant-a",
        actor="operator", channel_id="channel-a", job_id="job-1",
        action="render", outcome="succeeded", details={"artifact": "video.mp4"},
    )
    assert store.list_events(tenant_id="tenant-a", channel_id="channel-a", job_id="job-1")[0]["id"] == event["id"]
    assert store.list_events(tenant_id="tenant-a", channel_id="channel-b") == []

    with sqlite3.connect(path) as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM audit_events WHERE id = ?", (event["id"],))


def test_exact_approval_is_bound_to_action_job_and_scope(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {"video_id": "draft-1", "privacy": "private", "scheduled_at": None}
    request = store.request_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="upload_private",
        scope=scope, requested_by="operator",
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="upload_private", scope=scope
    )
    store.decide_approval(request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator")
    assert store.has_exact_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="upload_private", scope=scope
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="publish_public", scope=scope
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1",
        action="upload_private", scope={**scope, "privacy": "public"},
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a",
        channel_id="channel-b", job_id="job-1", action="upload_private", scope=scope
    )


def test_rejected_approval_does_not_authorize_and_decision_is_immutable(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    request = store.request_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="publish_public",
        scope={"video_id": "v1"}, requested_by="operator",
    )
    store.decide_approval(request["id"], tenant_id="tenant-a", decision="rejected", decided_by="operator")
    assert not store.has_exact_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1",
        action="publish_public", scope={"video_id": "v1"},
    )
    with pytest.raises(ValueError, match="already has a decision"):
        store.decide_approval(request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator")


def test_approval_requests_are_append_only(tmp_path):
    path = tmp_path / "audit.sqlite3"
    store = AuditApprovalStore(path)
    request = store.request_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="upload_private",
        scope={"file_sha256": "abc"}, requested_by="operator",
    )
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="approval requests are append-only"):
            db.execute("UPDATE approval_requests SET action = 'publish_public' WHERE id = ?", (request["id"],))
        with pytest.raises(sqlite3.IntegrityError, match="approval requests are append-only"):
            db.execute("DELETE FROM approval_requests WHERE id = ?", (request["id"],))


def test_expired_approval_cannot_be_decided(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    request = store.request_approval(
        tenant_id="tenant-a",
        channel_id="channel-a", job_id="job-1", action="publish_public",
        scope={"video_id": "v1"}, requested_by="operator", ttl_seconds=1,
    )
    time.sleep(1.05)
    with pytest.raises(ValueError, match="expired"):
        store.decide_approval(request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator")


def test_audit_events_and_approval_records_are_tenant_isolated(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    event = store.append_event(
        tenant_id="tenant-a", actor="operator", channel_id="shared-channel",
        action="test", outcome="recorded",
    )
    assert store.list_events(tenant_id="tenant-a", channel_id="shared-channel")[0]["id"] == event["id"]
    assert store.list_events(tenant_id="tenant-b", channel_id="shared-channel") == []

    scope = {"video_id": "tenant-a-video"}
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, requested_by="operator",
    )
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator",
    )
    assert store.has_exact_approval(
        tenant_id="tenant-a", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope,
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-b", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope,
    )
    assert not store.claim_exact_approval(
        tenant_id="tenant-b", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, consumed_by="other-tenant",
    )
    assert store.claim_exact_approval(
        tenant_id="tenant-a", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, consumed_by="operator",
    )


def test_legacy_audit_records_migrate_to_default_tenant(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    store = AuditApprovalStore(path)
    event = store.append_event(
        tenant_id="default", actor="operator", channel_id="channel-a",
        action="legacy", outcome="recorded",
    )
    assert store.list_events(tenant_id="default", channel_id="channel-a")[0]["id"] == event["id"]
    assert store.list_events(tenant_id="tenant-a", channel_id="channel-a") == []


@pytest.mark.parametrize("tenant_id", ["", "   ", "x" * 129, None, 42, "tenant\nother"])
def test_audit_rejects_invalid_tenant_scope(tmp_path, tenant_id):
    store = AuditApprovalStore(tmp_path / "invalid-tenant.sqlite3")
    with pytest.raises((ValueError, TypeError), match="tenant_id"):
        store.append_event(
            tenant_id=tenant_id, actor="operator", channel_id="channel-a",
            action="test", outcome="recorded",
        )


def test_other_tenant_cannot_decide_or_consume_approval(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {"video_id": "tenant-a-video", "privacy": "private"}
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, requested_by="operator",
    )

    with pytest.raises(KeyError):
        store.decide_approval(
            request["id"], tenant_id="tenant-b", decision="approved", decided_by="other-tenant",
        )
    assert not store.has_exact_approval(
        tenant_id="tenant-b", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope,
    )
    assert not store.claim_exact_approval(
        tenant_id="tenant-b", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, consumed_by="other-tenant",
    )

    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator",
    )
    assert store.claim_exact_approval(
        tenant_id="tenant-a", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, consumed_by="operator",
    )
    assert not store.claim_exact_approval(
        tenant_id="tenant-a", channel_id="shared-channel", job_id="job-1",
        action="upload_private", scope=scope, consumed_by="operator",
    )

def test_approval_reservation_blocks_race_and_can_be_released_for_retry(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {"file_sha256": "abc", "privacy": "private"}
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope=scope, requested_by="operator",
    )
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator",
    )

    reservation = store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope=scope, reserved_by="upload-1",
    )
    assert reservation
    assert store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope=scope, reserved_by="upload-2",
    ) is None

    assert store.release_approval_reservation(reservation)
    retry = store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope=scope, reserved_by="upload-retry",
    )
    assert retry
    assert store.finalize_approval_reservation(retry, consumed_by="upload-retry")
    assert not store.finalize_approval_reservation(retry, consumed_by="upload-retry")
    assert store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope=scope, reserved_by="upload-3",
    ) is None

@pytest.mark.parametrize(
    "scope",
    [
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": -float("inf")},
        {"value": object()},
    ],
)
def test_scope_hash_rejects_non_finite_or_non_json_values(scope):
    with pytest.raises(ValueError, match="finite JSON"):
        canonical_scope_hash(scope)


@pytest.mark.parametrize("scope", [[], "scope", None, 1])
def test_scope_hash_requires_json_object(scope):
    with pytest.raises(TypeError, match="JSON object"):
        canonical_scope_hash(scope)

@pytest.mark.parametrize("ttl_seconds", [True, 0, -1, 1.5, "900"])
def test_approval_request_rejects_invalid_expiry_limits(tmp_path, ttl_seconds):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="ttl_seconds"):
        store.request_approval(
            tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
            action="upload_private", scope={"video_id": "v1"},
            requested_by="operator", ttl_seconds=ttl_seconds,
        )


@pytest.mark.parametrize("lease_seconds", [True, 0, -1, 1.5, "900"])
def test_approval_reservation_rejects_invalid_lease_limits(tmp_path, lease_seconds):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {"video_id": "v1"}
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope=scope, requested_by="operator",
    )
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved", decided_by="operator",
    )
    with pytest.raises(ValueError, match="lease_seconds"):
        store.reserve_exact_approval(
            tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
            action="upload_private", scope=scope, reserved_by="worker",
            lease_seconds=lease_seconds,
        )

@pytest.mark.parametrize(
    "scope",
    [
        {"nested": {"value": float("nan")}},
        {"nested": [float("inf")]},
        {1: "numeric key"},
        {"nested": {False: "boolean key"}},
        {"value": ("tuple", "is not JSON")},
        {"value": b"bytes are not JSON"},
        {"value": "\ud800"},
    ],
)
def test_scope_hash_rejects_nonstandard_json_types(scope):
    with pytest.raises((ValueError, TypeError)):
        canonical_scope_hash(scope)


@pytest.mark.parametrize("decision", [None, 1, [], {}])
def test_approval_decision_rejects_non_string_decision(tmp_path, decision):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope={}, requested_by="operator",
    )
    with pytest.raises(ValueError, match="decision"):
        store.decide_approval(
            request["id"], tenant_id="tenant-a", decision=decision, decided_by="operator",
        )


@pytest.mark.parametrize("decided_by", [None, 1, [], "   "])
def test_approval_decision_rejects_invalid_actor(tmp_path, decided_by):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope={}, requested_by="operator",
    )
    with pytest.raises(ValueError, match="decided_by"):
        store.decide_approval(
            request["id"], tenant_id="tenant-a", decision="approved", decided_by=decided_by,
        )


@pytest.mark.parametrize("consumed_by", [None, 1, [], "   "])
def test_approval_claim_rejects_invalid_consumer(tmp_path, consumed_by):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="consumed_by"):
        store.claim_exact_approval(
            tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
            action="upload_private", scope={}, consumed_by=consumed_by,
        )


@pytest.mark.parametrize("reservation_id,consumed_by", [("   ", "worker"), ("id", None), ("id", 1), ("id", "   ")])
def test_finalize_reservation_rejects_invalid_identity(tmp_path, reservation_id, consumed_by):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="reservation_id and consumed_by"):
        store.finalize_approval_reservation(reservation_id, consumed_by=consumed_by)


@pytest.mark.parametrize("reservation_id", [None, 1, [], "   "])
def test_release_reservation_rejects_invalid_identity(tmp_path, reservation_id):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="reservation_id"):
        store.release_approval_reservation(reservation_id)


@pytest.mark.parametrize("details", [[], "text", 1])
def test_audit_event_rejects_non_object_details(tmp_path, details):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="details"):
        store.append_event(
            tenant_id="tenant-a", actor="operator", channel_id="channel-a",
            action="test", outcome="recorded", details=details,
        )

@pytest.mark.parametrize("note", [None, 1, [], {}])
def test_approval_decision_rejects_non_string_note(tmp_path, note):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="channel-a", job_id="job-1",
        action="upload_private", scope={}, requested_by="operator",
    )
    with pytest.raises(TypeError, match="note"):
        store.decide_approval(
            request["id"], tenant_id="tenant-a", decision="approved",
            decided_by="operator", note=note,
        )

@pytest.mark.parametrize(
    "details",
    [{"nested": float("nan")}, {"nested": [float("inf")]}, {"bad": object()}, {1: "bad key"}],
)
def test_audit_event_rejects_non_finite_or_non_json_details(tmp_path, details):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises((ValueError, TypeError)):
        store.append_event(
            tenant_id="tenant-a", actor="operator", channel_id="channel-a",
            action="test", outcome="recorded", details=details,
        )

@pytest.mark.parametrize("limit", [True, False, 1.5, "10", 0, -1, 1001])
def test_list_events_rejects_invalid_limits(tmp_path, limit):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="limit"):
        store.list_events(tenant_id="tenant-a", channel_id="channel-a", limit=limit)


@pytest.mark.parametrize("channel_id", [None, 1, [], "   "])
def test_list_events_rejects_invalid_channel_id(tmp_path, channel_id):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="channel_id"):
        store.list_events(tenant_id="tenant-a", channel_id=channel_id)


@pytest.mark.parametrize("job_id", [1, [], "   "])
def test_list_events_rejects_invalid_job_id(tmp_path, job_id):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="job_id"):
        store.list_events(tenant_id="tenant-a", channel_id="channel-a", job_id=job_id)

@pytest.mark.parametrize(
    "field,value",
    [("channel_id", None), ("channel_id", " "), ("job_id", 1), ("job_id", []), ("action", None), ("action", " ")],
)
def test_exact_approval_lookup_rejects_invalid_identity(tmp_path, field, value):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    args = {
        "tenant_id": "tenant-a", "channel_id": "channel-a", "job_id": "job-1",
        "action": "upload_private", "scope": {},
    }
    args[field] = value
    with pytest.raises(ValueError, match="channel_id, job_id and action"):
        store.has_exact_approval(**args)

@pytest.mark.parametrize(
    "field,value",
    [("channel_id", None), ("channel_id", " "), ("job_id", 1), ("job_id", []), ("action", None), ("action", " ")],
)
@pytest.mark.parametrize("method", ["claim_exact_approval", "reserve_exact_approval"])
def test_exact_approval_claim_and_reservation_reject_invalid_scope_identity(
    tmp_path, field, value, method
):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    args = {
        "tenant_id": "tenant-a", "channel_id": "channel-a", "job_id": "job-1",
        "action": "upload_private", "scope": {},
    }
    args[field] = value
    if method == "claim_exact_approval":
        args["consumed_by"] = "worker"
    else:
        args["reserved_by"] = "worker"
    with pytest.raises(ValueError, match="channel_id, job_id and action"):
        getattr(store, method)(**args)


def test_upload_provenance_is_immutable_account_scoped_and_persistent(tmp_path):
    path = tmp_path / "audit.sqlite3"
    store = AuditApprovalStore(path)
    audit_event = store.append_event(
        tenant_id="tenant-a", actor="operator", channel_id="UC123",
        job_id="job-1", action="youtube.upload.private_unlisted",
        outcome="uploaded_verified", details={"video_id": "abcdefghijk"},
    )
    record = store.record_upload_provenance(
        tenant_id="tenant-a", account_subject="google-subject",
        channel_id="UC123", video_id="abcdefghijk", job_id="job-1",
        published_at="2026-12-30T12:00:00Z",
        operation_id="upload-operation-1", audit_reference=audit_event["id"],
    )
    reopened = AuditApprovalStore(path)
    assert record["account_subject_hash"] != "google-subject"
    assert len(record["account_subject_hash"]) == 64
    assert reopened.get_upload_provenance(
        tenant_id="tenant-a", account_subject="google-subject",
        channel_id="UC123", video_id="abcdefghijk",
    ) == record
    assert reopened.get_upload_provenance(
        tenant_id="tenant-a", account_subject="google-subject",
        channel_id="UC-other", video_id="abcdefghijk",
    ) is None
    assert reopened.get_upload_provenance(
        tenant_id="tenant-a", account_subject="google-subject",
        channel_id="UC123", video_id="other-video",
    ) is None
    assert reopened.get_upload_provenance(
        tenant_id="tenant-b", account_subject="google-subject",
        channel_id="UC123", video_id="abcdefghijk",
    ) is None
    assert reopened.get_upload_provenance(
        tenant_id="tenant-a", account_subject="other-subject",
        channel_id="UC123", video_id="abcdefghijk",
    ) is None
    assert reopened.record_upload_provenance(
        tenant_id="tenant-a", account_subject="google-subject",
        channel_id="UC123", video_id="abcdefghijk", job_id="job-1",
        published_at="2026-12-30T12:00:00Z",
        operation_id="upload-operation-1", audit_reference=audit_event["id"],
    ) == record
    conflicting_event = reopened.append_event(
        tenant_id="tenant-a", actor="operator", channel_id="UC123",
        job_id="job-2", action="youtube.upload.private_unlisted",
        outcome="uploaded_verified", details={"video_id": "abcdefghijk"},
    )
    with pytest.raises(ValueError, match="conflicting"):
        reopened.record_upload_provenance(
            tenant_id="tenant-a", account_subject="google-subject",
            channel_id="UC123", video_id="abcdefghijk", job_id="job-2",
            published_at="2026-12-30T12:00:00Z",
            operation_id="upload-operation-2", audit_reference=conflicting_event["id"],
        )
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                "UPDATE upload_provenance SET job_id = 'tampered' WHERE video_id = ?",
                ("abcdefghijk",),
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(
                "DELETE FROM upload_provenance WHERE video_id = ?",
                ("abcdefghijk",),
            )


def test_upload_provenance_rejects_unrelated_or_unverified_audit_reference(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    wrong_event = store.append_event(
        tenant_id="tenant-a", actor="operator", channel_id="UC123",
        job_id="job-1", action="youtube.upload.private_unlisted",
        outcome="uploaded_unverified",
    )
    with pytest.raises(ValueError, match="matching verified upload audit event"):
        store.record_upload_provenance(
            tenant_id="tenant-a", account_subject="subject",
            channel_id="UC123", video_id="abcdefghijk", job_id="job-1",
            published_at="2026-12-30T12:00:00Z",
            operation_id="op-1", audit_reference=wrong_event["id"],
        )


def test_upload_provenance_rejects_audit_event_for_another_video(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    event = store.append_event(
        tenant_id="tenant-a", actor="operator", channel_id="UC123",
        job_id="job-1", action="youtube.upload.private_unlisted",
        outcome="uploaded_verified", details={"video_id": "different-video"},
    )
    with pytest.raises(ValueError, match="matching verified upload audit event"):
        store.record_upload_provenance(
            tenant_id="tenant-a", account_subject="subject",
            channel_id="UC123", video_id="abcdefghijk", job_id="job-1",
            published_at="2026-12-30T12:00:00Z",
            operation_id="op-1", audit_reference=event["id"],
        )


@pytest.mark.parametrize("published_at", ["", "not-a-date", "2026-12-30T12:00:00"])
def test_upload_provenance_rejects_missing_or_timezone_free_timestamp(tmp_path, published_at):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    with pytest.raises(ValueError, match="published_at"):
        store.record_upload_provenance(
            tenant_id="tenant-a", account_subject="subject",
            channel_id="UC123", video_id="abcdefghijk", job_id="job-1",
            published_at=published_at, operation_id="op-1", audit_reference="event-1",
        )


def test_publish_approval_isolated_from_upload_and_consumed_once(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {
        "account_subject_hash": "a" * 64,
        "channel_id": "UC123",
        "video_id": "abcdefghijk",
        "job_id": "job-publish",
        "operation_id": "publish-op-1",
        "action": "publish_video",
        "expected_privacy_status": "private",
        "resource_fingerprint": "b" * 64,
        "target_privacy_status": "private",
        "publish_at": "2027-01-02T12:00:00Z",
    }
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="UC123", job_id="job-publish",
        action="publish_video", scope=scope, requested_by="operator",
    )
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved",
        decided_by="operator",
    )

    assert store.has_exact_approval(
        tenant_id="tenant-a", channel_id="UC123", job_id="job-publish",
        action="publish_video", scope=scope,
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a", channel_id="UC123", job_id="job-publish",
        action="upload_private", scope=scope,
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-b", channel_id="UC123", job_id="job-publish",
        action="publish_video", scope=scope,
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a", channel_id="UC-other", job_id="job-publish",
        action="publish_video", scope=scope,
    )
    assert not store.has_exact_approval(
        tenant_id="tenant-a", channel_id="UC123", job_id="job-publish",
        action="publish_video", scope={**scope, "publish_at": "2027-01-03T12:00:00Z"},
    )
    assert store.claim_exact_approval(
        tenant_id="tenant-a", channel_id="UC123", job_id="job-publish",
        action="publish_video", scope=scope, consumed_by="publisher-test",
    )
    assert not store.claim_exact_approval(
        tenant_id="tenant-a", channel_id="UC123", job_id="job-publish",
        action="publish_video", scope=scope, consumed_by="publisher-test-replay",
    )


def test_publish_approval_reservation_is_exclusive_and_finalizes_once(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {
        "account_subject_hash": "c" * 64,
        "channel_id": "UC123",
        "video_id": "abcdefghijk",
        "job_id": "job-publish-reserved",
        "operation_id": "publish-op-reserved",
        "action": "publish_video",
        "expected_privacy_status": "private",
        "resource_fingerprint": "d" * 64,
        "target_privacy_status": "public",
        "publish_at": None,
    }
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="UC123",
        job_id="job-publish-reserved", action="publish_video",
        scope=scope, requested_by="operator",
    )
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved",
        decided_by="operator",
    )

    reservation = store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="UC123",
        job_id="job-publish-reserved", action="publish_video",
        scope=scope, reserved_by="publisher-1",
    )
    assert reservation
    assert store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="UC123",
        job_id="job-publish-reserved", action="publish_video",
        scope=scope, reserved_by="publisher-2",
    ) is None
    assert store.finalize_approval_reservation(
        reservation, consumed_by="publisher-1",
    )
    assert not store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="UC123",
        job_id="job-publish-reserved", action="publish_video",
        scope=scope, reserved_by="publisher-replay",
    )



def test_expired_approval_cannot_be_finalized_with_live_reservation(tmp_path):
    store = AuditApprovalStore(tmp_path / "audit.sqlite3")
    scope = {
        "account_subject_hash": "e" * 64,
        "channel_id": "UC123",
        "video_id": "abcdefghijk",
        "job_id": "job-expiring-approval",
        "operation_id": "publish-op-expiring",
        "action": "publish_video",
        "expected_privacy_status": "private",
        "resource_fingerprint": "f" * 64,
        "target_privacy_status": "public",
        "publish_at": None,
    }
    request = store.request_approval(
        tenant_id="tenant-a", channel_id="UC123",
        job_id="job-expiring-approval", action="publish_video",
        scope=scope, requested_by="operator", ttl_seconds=1,
    )
    store.decide_approval(
        request["id"], tenant_id="tenant-a", decision="approved",
        decided_by="operator",
    )
    reservation = store.reserve_exact_approval(
        tenant_id="tenant-a", channel_id="UC123",
        job_id="job-expiring-approval", action="publish_video",
        scope=scope, reserved_by="publisher", lease_seconds=3600,
    )
    assert reservation

    time.sleep(1.1)

    assert not store.finalize_approval_reservation(
        reservation, consumed_by="publisher",
    )
    with sqlite3.connect(tmp_path / "audit.sqlite3") as db:
        assert db.execute(
            "SELECT COUNT(*) FROM approval_consumptions WHERE request_id = ?",
            (request["id"],),
        ).fetchone()[0] == 0

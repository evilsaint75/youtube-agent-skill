"""Fail-closed, side-effect-free primitives for future YouTube state transitions.

This module deliberately does not call YouTube or enable publishing. It builds
validated status payloads and stable fingerprints for a separately approved
future transition implementation.
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any


class PublishingPreconditionError(ValueError):
    """Raised when a proposed transition cannot be proven safe."""


_STATUS_PRESERVE_FIELDS = {
    "embeddable": bool,
    "license": str,
    "public_stats_viewable": bool,
    "self_declared_made_for_kids": bool,
}
_FINGERPRINT_FIELDS = (
    "video_id", "channel_id", "title", "description", "tags", "category_id",
    "privacy_status", "embeddable", "license", "public_stats_viewable",
    "made_for_kids", "self_declared_made_for_kids", "published_at", "publish_at",
)


def normalize_publish_at(
    value: str, *, now: datetime | None = None, minimum_lead: timedelta = timedelta(minutes=10),
) -> str:
    """Return canonical UTC RFC3339 time; reject naive, past, or too-soon values."""
    if not isinstance(value, str) or not value or len(value) > 64:
        raise PublishingPreconditionError("publishAt must be a timezone-qualified timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise PublishingPreconditionError("publishAt timestamp is invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PublishingPreconditionError("publishAt must include a timezone")
    if not isinstance(minimum_lead, timedelta) or minimum_lead < timedelta(minutes=1):
        raise PublishingPreconditionError("minimum schedule lead time is invalid")
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise PublishingPreconditionError("current time must include a timezone")
    target = parsed.astimezone(UTC)
    if target < current.astimezone(UTC) + minimum_lead:
        raise PublishingPreconditionError("publishAt must be sufficiently far in the future")
    return target.isoformat(timespec="seconds").replace("+00:00", "Z")


def video_resource_fingerprint(video: dict[str, Any]) -> str:
    """Hash only the explicitly projected fields used for transition preconditions."""
    if not isinstance(video, dict):
        raise PublishingPreconditionError("video resource is invalid")
    projection = {key: video.get(key) for key in _FINGERPRINT_FIELDS}
    try:
        encoded = json.dumps(
            projection, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise PublishingPreconditionError("video resource contains invalid fingerprint data") from None
    return hashlib.sha256(encoded).hexdigest()


def build_status_update_body(
    video: dict[str, Any], *, target_privacy: str, publish_at: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a narrow videos.update body while preserving writable status fields.

    Only private-to-public and private-to-private-with-future-publishAt are
    accepted. This helper is not wired to an API write or publishing tool.
    """
    if not isinstance(video, dict):
        raise PublishingPreconditionError("video resource is invalid")
    video_id = video.get("video_id")
    channel_id = video.get("channel_id")
    if not isinstance(video_id, str) or not video_id or not isinstance(channel_id, str) or not channel_id:
        raise PublishingPreconditionError("video and channel identity are required")
    if video.get("privacy_status") != "private":
        raise PublishingPreconditionError("only a currently private video can transition")
    if video.get("publish_at") not in (None, ""):
        raise PublishingPreconditionError("video already has a scheduled publication")
    if target_privacy == "public":
        if publish_at is not None:
            raise PublishingPreconditionError("immediate publication cannot include publishAt")
    elif target_privacy == "private":
        if publish_at is None:
            raise PublishingPreconditionError("scheduled publication requires publishAt")
        publish_at = normalize_publish_at(publish_at, now=now)
    else:
        raise PublishingPreconditionError("target privacy must be public or scheduled private")

    status: dict[str, Any] = {"privacyStatus": target_privacy}
    if publish_at is not None:
        status["publishAt"] = publish_at
    for field, expected_type in _STATUS_PRESERVE_FIELDS.items():
        if field not in video:
            raise PublishingPreconditionError(f"current {field} value is missing")
        value = video[field]
        if not isinstance(value, expected_type) or (
            field == "license" and value not in {"youtube", "creativeCommon"}
        ):
            raise PublishingPreconditionError(f"current {field} value is invalid")
        status_key = {
            "public_stats_viewable": "publicStatsViewable",
            "self_declared_made_for_kids": "selfDeclaredMadeForKids",
        }.get(field, field)
        status[status_key] = value
    return {"id": video_id, "status": status}



def build_publish_approval_scope(
    video: dict[str, Any], *, account_subject: str, job_id: str,
    operation_id: str, target_privacy: str, publish_at: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build the immutable exact scope for a separately approved video transition.

    The scope binds the account, channel, video, job, unique operation, complete
    projected pre-transition resource fingerprint, target state and exact UTC
    schedule. It does not create or consume an approval and performs no API call.
    """
    if not isinstance(video, dict):
        raise PublishingPreconditionError("video resource is invalid")
    for field, value in (
        ("account_subject", account_subject),
        ("job_id", job_id),
        ("operation_id", operation_id),
    ):
        if not isinstance(value, str) or not value.strip() or len(value) > 1024:
            raise PublishingPreconditionError(f"{field} is required")
    # Reuse the transition validator so approval cannot be requested for a
    # state that the eventual narrow update-body builder would reject.
    build_status_update_body(
        video, target_privacy=target_privacy, publish_at=publish_at, now=now,
    )
    normalized_schedule = (
        normalize_publish_at(publish_at, now=now)
        if publish_at is not None else None
    )
    subject_hash = hashlib.sha256(account_subject.encode("utf-8")).hexdigest()
    return {
        "account_subject_hash": subject_hash,
        "channel_id": video["channel_id"],
        "video_id": video["video_id"],
        "job_id": job_id,
        "operation_id": operation_id,
        "action": "publish_video",
        "expected_privacy_status": "private",
        "resource_fingerprint": video_resource_fingerprint(video),
        "target_privacy_status": target_privacy,
        "publish_at": normalized_schedule,
    }




def classify_publish_reconciliation(
    video: dict[str, Any] | None, *, scope: dict[str, Any],
) -> str:
    """Classify a fresh read after an ambiguous update outcome without retrying.

    Returns 'completed' only for the exact approved target, 'precondition_unchanged'
    only when the complete projected resource is still identical to the approved
    pre-state, and 'manual_intervention' for every other or unavailable state.
    The unchanged result is not retry authorization: the caller must separately
    prove the approval is still live and its reservation is valid before retry.
    """
    if not isinstance(scope, dict) or set(scope) != _PUBLISH_SCOPE_FIELDS:
        return "manual_intervention"
    if not isinstance(video, dict):
        return "manual_intervention"
    if (
        video.get("video_id") != scope.get("video_id")
        or video.get("channel_id") != scope.get("channel_id")
    ):
        return "manual_intervention"
    approved_baseline = dict(video)
    approved_baseline["privacy_status"] = "private"
    approved_baseline["publish_at"] = None
    try:
        observed_fingerprint = video_resource_fingerprint(approved_baseline)
    except PublishingPreconditionError:
        return "manual_intervention"
    if observed_fingerprint != scope.get("resource_fingerprint"):
        return "manual_intervention"
    target = scope.get("target_privacy_status")
    schedule = scope.get("publish_at")
    if target == "public" and schedule is None:
        if video.get("privacy_status") == "public" and video.get("publish_at") in (None, ""):
            return "completed"
    elif target == "private" and isinstance(schedule, str):
        if (
            video.get("privacy_status") == "private"
            and video.get("publish_at") == schedule
        ):
            return "completed"
    else:
        return "manual_intervention"
    if (
        video.get("privacy_status") == "private"
        and video.get("publish_at") in (None, "")
        and video_resource_fingerprint(video) == scope.get("resource_fingerprint")
    ):
        return "precondition_unchanged"
    return "manual_intervention"


def execute_publish_transition(
    *, scope: dict[str, Any], account_subject: str,
    read_video: Any, update_video: Any, now: datetime | None = None,
) -> dict[str, Any]:
    """Run one injected/mockable update attempt with mandatory read-back.

    The caller must already have obtained explicit operator approval, reserved
    that exact approval, checked the OAuth grant and (for schedules) validated
    trusted upload provenance. This coordinator never retries an update. It is
    deliberately not connected to the YouTube client or any user-facing tool.
    """
    if not callable(read_video) or not callable(update_video):
        raise PublishingPreconditionError("read and update callbacks are required")
    try:
        current = read_video(scope.get("video_id"))
    except Exception:  # noqa: BLE001 - external read boundary
        return {"outcome": "manual_intervention", "reason": "precondition_read_failed"}
    try:
        body = validate_publish_precondition(
            current, scope=scope, account_subject=account_subject, now=now,
        )
    except PublishingPreconditionError:
        return {"outcome": "manual_intervention", "reason": "precondition_mismatch"}
    update_error = False
    try:
        update_video(body)
    except Exception:  # noqa: BLE001 - update may have an ambiguous remote outcome
        update_error = True
    try:
        observed = read_video(scope.get("video_id"))
    except Exception:  # noqa: BLE001 - read-back is mandatory
        return {"outcome": "manual_intervention", "reason": "readback_failed"}
    classification = classify_publish_reconciliation(observed, scope=scope)
    if classification == "completed":
        return {"outcome": "completed", "reason": "verified_readback"}
    if classification == "precondition_unchanged":
        return {
            "outcome": "manual_intervention",
            "reason": "update_failed" if update_error else "target_not_applied",
        }
    return {"outcome": "manual_intervention", "reason": "unexpected_readback_state"}

def require_trusted_schedule_provenance(
    store: Any, video: dict[str, Any], *, tenant_id: str,
    account_subject: str,
) -> dict[str, Any]:
    """Require the agent's immutable upload baseline before scheduling a video."""
    if not isinstance(video, dict):
        raise PublishingPreconditionError("current video resource is invalid")
    channel_id, video_id = video.get("channel_id"), video.get("video_id")
    current_published_at = video.get("published_at")
    if (
        not isinstance(channel_id, str) or not channel_id
        or not isinstance(video_id, str) or not video_id
        or not isinstance(current_published_at, str) or not current_published_at
    ):
        raise PublishingPreconditionError("video identity and original publication timestamp are required")
    if video.get("privacy_status") != "private" or video.get("publish_at") not in (None, ""):
        raise PublishingPreconditionError("scheduling requires an unscheduled private video")
    try:
        current_timestamp = datetime.fromisoformat(current_published_at)
    except ValueError:
        raise PublishingPreconditionError("video publication timestamp is invalid") from None
    if current_timestamp.tzinfo is None or current_timestamp.utcoffset() is None:
        raise PublishingPreconditionError("video publication timestamp must include a timezone")
    provenance = store.get_upload_provenance(
        tenant_id=tenant_id, account_subject=account_subject,
        channel_id=channel_id, video_id=video_id,
    )
    if not isinstance(provenance, dict):
        raise PublishingPreconditionError("trusted private-upload provenance is missing")
    if (
        provenance.get("channel_id") != channel_id
        or provenance.get("video_id") != video_id
        or provenance.get("published_at") != current_published_at
        or not isinstance(provenance.get("operation_id"), str)
        or not provenance["operation_id"].strip()
        or not isinstance(provenance.get("audit_reference"), str)
        or not provenance["audit_reference"].strip()
    ):
        raise PublishingPreconditionError("video does not match trusted private-upload provenance")
    return provenance

def validate_publish_precondition(
    video: dict[str, Any], *, scope: dict[str, Any],
    account_subject: str, now: datetime | None = None,
) -> dict[str, Any]:
    """Revalidate the exact approved resource immediately before a future API write.

    Returns the narrow status update body only when account, video/channel
    identity, complete projected resource fingerprint, private state and target
    schedule still match the approved scope. This function performs no I/O.
    """
    if not isinstance(scope, dict) or set(scope) != _PUBLISH_SCOPE_FIELDS:
        raise PublishingPreconditionError("publication approval scope is incomplete or contains unknown fields")
    if not isinstance(account_subject, str) or not account_subject.strip():
        raise PublishingPreconditionError("authenticated account subject is required")
    subject_hash = hashlib.sha256(account_subject.encode("utf-8")).hexdigest()
    if scope.get("account_subject_hash") != subject_hash:
        raise PublishingPreconditionError("authenticated account does not match approved publication scope")
    if not isinstance(video, dict):
        raise PublishingPreconditionError("current video resource is invalid")
    if video.get("channel_id") != scope.get("channel_id") or video.get("video_id") != scope.get("video_id"):
        raise PublishingPreconditionError("current video or channel identity does not match approval")
    if video_resource_fingerprint(video) != scope.get("resource_fingerprint"):
        raise PublishingPreconditionError("current video resource changed after approval")
    if scope.get("action") != "publish_video" or scope.get("expected_privacy_status") != "private":
        raise PublishingPreconditionError("publication approval action or expected state is invalid")
    target = scope.get("target_privacy_status")
    publish_at = scope.get("publish_at")
    if target == "public":
        if publish_at is not None:
            raise PublishingPreconditionError("immediate publication cannot include publishAt")
    elif target == "private":
        if not isinstance(publish_at, str) or normalize_publish_at(publish_at, now=now) != publish_at:
            raise PublishingPreconditionError("approved publication schedule is invalid or no longer sufficiently future")
    else:
        raise PublishingPreconditionError("publication approval target is invalid")
    return build_status_update_body(
        video, target_privacy=target, publish_at=publish_at, now=now,
    )



_PUBLISH_SCOPE_FIELDS = {
    "account_subject_hash", "channel_id", "video_id", "job_id", "operation_id",
    "action", "expected_privacy_status", "resource_fingerprint",
    "target_privacy_status", "publish_at",
}


def request_publish_approval(
    store: Any, video: dict[str, Any], *, tenant_id: str,
    account_subject: str, job_id: str, operation_id: str,
    target_privacy: str, requested_by: str, publish_at: str | None = None,
    ttl_seconds: int = 900, now: datetime | None = None,
) -> dict[str, Any]:
    """Create a distinct, exact-scope publication approval request in the local store.

    This records an approval request only. It does not decide the request,
    contact YouTube, or perform a video state transition.
    """
    scope = build_publish_approval_scope(
        video, account_subject=account_subject, job_id=job_id,
        operation_id=operation_id, target_privacy=target_privacy,
        publish_at=publish_at, now=now,
    )
    request = store.request_approval(
        tenant_id=tenant_id, channel_id=scope["channel_id"],
        job_id=scope["job_id"], action="publish_video", scope=scope,
        requested_by=requested_by, ttl_seconds=ttl_seconds,
    )
    return {"request": request, "scope": scope}


def reserve_publish_approval(
    store: Any, *, tenant_id: str, scope: dict[str, Any],
    reserved_by: str, lease_seconds: int = 900,
) -> str | None:
    """Reserve only a structurally valid publication scope approved in the store."""
    if not isinstance(scope, dict) or set(scope) != _PUBLISH_SCOPE_FIELDS:
        raise PublishingPreconditionError("publication approval scope is incomplete or contains unknown fields")
    for field in ("account_subject_hash", "resource_fingerprint"):
        value = scope[field]
        if (
            not isinstance(value, str) or len(value) != 64
            or any(char not in "0123456789abcdef" for char in value)
        ):
            raise PublishingPreconditionError(f"publication approval {field} is invalid")
    for field in ("channel_id", "video_id", "job_id", "operation_id"):
        value = scope[field]
        if not isinstance(value, str) or not value.strip() or len(value) > 1024:
            raise PublishingPreconditionError(f"publication approval {field} is invalid")
    if (
        scope["action"] != "publish_video"
        or scope["expected_privacy_status"] != "private"
        or scope["target_privacy_status"] not in {"public", "private"}
    ):
        raise PublishingPreconditionError("publication approval target is invalid")
    if scope["target_privacy_status"] == "public":
        if scope["publish_at"] is not None:
            raise PublishingPreconditionError("immediate publication cannot include publishAt")
    else:
        if not isinstance(scope["publish_at"], str):
            raise PublishingPreconditionError("scheduled publication requires publishAt")
        normalized = normalize_publish_at(scope["publish_at"])
        if normalized != scope["publish_at"]:
            raise PublishingPreconditionError("publication approval publishAt must be canonical UTC")
    return store.reserve_exact_approval(
        tenant_id=tenant_id, channel_id=scope["channel_id"],
        job_id=scope["job_id"], action="publish_video", scope=scope,
        reserved_by=reserved_by, lease_seconds=lease_seconds,
    )


def execute_approved_publish_transition(
    store: Any, *, tenant_id: str, scope: dict[str, Any],
    account_subject: str, reserved_by: str, granted_scopes: tuple[str, ...] | list[str],
    read_video: Any, update_video: Any, now: datetime | None = None,
) -> dict[str, Any]:
    """Execute one exact approved transition through reservation and verified read-back.

    This is an injected, testable orchestration boundary, not a user-facing tool.
    The caller must supply an authenticated identity, the actual OAuth grant,
    and transport callbacks bound to that same account. Ambiguous outcomes keep
    the approval reservation locked for manual reconciliation; only failures
    proven to occur before a write release it.
    """
    if not isinstance(granted_scopes, (tuple, list)) or "https://www.googleapis.com/auth/youtube.force-ssl" not in granted_scopes:
        raise PublishingPreconditionError("explicit youtube.force-ssl OAuth grant is required")
    if not callable(read_video) or not callable(update_video):
        raise PublishingPreconditionError("read and update callbacks are required")
    reservation = reserve_publish_approval(
        store, tenant_id=tenant_id, scope=scope, reserved_by=reserved_by,
    )
    if not reservation:
        return {"outcome": "not_authorized", "reason": "exact_approval_unavailable"}
    try:
        baseline = read_video(scope["video_id"])
        validate_publish_precondition(
            baseline, scope=scope, account_subject=account_subject, now=now,
        )
        if scope["target_privacy_status"] == "private":
            require_trusted_schedule_provenance(
                store, baseline, tenant_id=tenant_id, account_subject=account_subject,
            )
    except Exception:  # noqa: BLE001 - preflight is before any remote write
        store.release_approval_reservation(reservation)
        return {"outcome": "manual_intervention", "reason": "preflight_failed"}
    result = execute_publish_transition(
        scope=scope, account_subject=account_subject,
        read_video=read_video, update_video=update_video, now=now,
    )
    if result.get("outcome") == "completed":
        if store.finalize_approval_reservation(reservation, consumed_by=reserved_by):
            return result
        return {"outcome": "manual_intervention", "reason": "approval_finalization_failed"}
    if result.get("reason") in {"precondition_read_failed", "precondition_mismatch"}:
        store.release_approval_reservation(reservation)
    # After the update callback might have run, never release: the remote
    # outcome may be ambiguous and a second attempt could publish twice.
    return result

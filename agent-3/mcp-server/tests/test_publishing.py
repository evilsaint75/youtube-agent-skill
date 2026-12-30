from datetime import UTC, datetime, timedelta

import pytest

from youtube_agent.publishing import (
    PublishingPreconditionError,
    build_status_update_body,
    normalize_publish_at,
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
        publish_at="2026-12-30T14:00:00+02:00", now=NOW,
    )
    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["publishAt"] == "2026-12-30T12:00:00Z"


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

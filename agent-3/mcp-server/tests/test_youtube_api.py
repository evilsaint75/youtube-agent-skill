import io
import json
import urllib.parse
from datetime import UTC, datetime

import pytest

from youtube_agent.youtube_api import (
    YouTubeReadError,
    get_channel_details,
    list_recent_channel_videos,
    update_video_status,
)


class Response(io.BytesIO):
    status = 200


def opener_for(payload):
    calls = []

    def opener(request, timeout):
        calls.append((request, timeout))
        return Response(json.dumps(payload).encode("utf-8"))

    return opener, calls


def test_get_channel_details_projects_expected_fields_and_uses_bearer_auth():
    opener, calls = opener_for({
        "items": [{
            "id": "UC123",
            "snippet": {
                "title": "Example Channel",
                "description": "About",
                "publishedAt": "2020-01-01T00:00:00Z",
                "customUrl": "@example",
                "unexpected": "discard",
            },
            "statistics": {"viewCount": "99", "subscriberCount": "12", "videoCount": "4"},
        }]
    })
    result = get_channel_details("UC123", "access-secret", opener=opener)
    assert result["title"] == "Example Channel"
    assert result["statistics"]["subscriberCount"] == "12"
    assert "unexpected" not in result
    request, timeout = calls[0]
    assert request.full_url.startswith("https://www.googleapis.com/youtube/v3/channels?")
    assert request.get_header("Authorization") == "Bearer access-secret"
    assert timeout == 15


def test_get_channel_details_rejects_identity_mismatch_and_handles_missing_channel():
    opener, _ = opener_for({"items": [{"id": "UC-other"}]})
    with pytest.raises(YouTubeReadError, match="identity"):
        get_channel_details("UC123", "token", opener=opener)
    opener, _ = opener_for({"items": []})
    assert get_channel_details("UC123", "token", opener=opener) == {
        "found": False, "channel_id": "UC123"
    }


def test_recent_videos_are_bounded_and_channel_scoped():
    opener, calls = opener_for({
        "items": [{
            "id": {"videoId": "vid123"},
            "snippet": {
                "channelId": "UC123",
                "title": "Recent upload",
                "description": "Description",
                "publishedAt": "2026-01-01T00:00:00Z",
                "thumbnails": {"medium": {"url": "https://i.ytimg.com/example.jpg"}},
            },
        }]
    })
    result = list_recent_channel_videos("UC123", "token", limit=5, opener=opener)
    assert result[0]["video_id"] == "vid123"
    assert result[0]["title"] == "Recent upload"
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0][0].full_url).query)
    assert query["channelId"] == ["UC123"]
    assert query["maxResults"] == ["5"]


def test_recent_videos_reject_invalid_limits_and_cross_channel_entries():
    with pytest.raises(YouTubeReadError, match="between 1 and 25"):
        list_recent_channel_videos("UC123", "token", limit=26, opener=lambda *a, **k: None)
    opener, _ = opener_for({
        "items": [{"id": {"videoId": "vid123"}, "snippet": {"channelId": "UC-other"}}]
    })
    with pytest.raises(YouTubeReadError, match="identity"):
        list_recent_channel_videos("UC123", "token", opener=opener)


def test_read_rejects_oversized_response_and_redirect_or_http_failure():
    class HugeResponse(io.BytesIO):
        status = 200

    def huge(request, timeout):
        return HugeResponse(b" " * (256 * 1024 + 1))

    with pytest.raises(YouTubeReadError, match="too large"):
        get_channel_details("UC123", "token", opener=huge)

    class FailedResponse(io.BytesIO):
        status = 302

    with pytest.raises(YouTubeReadError, match="invalid or too large"):
        get_channel_details("UC123", "token", opener=lambda *a, **k: FailedResponse(b"{}"))

def test_get_video_details_is_bounded_and_projects_statistics():
    opener, calls = opener_for({
        "items": [{
            "id": "abcdefghijk",
            "snippet": {
                "channelId": "UC123", "title": "Example video",
                "description": "Description", "tags": ["one", "two"],
                "categoryId": "22", "publishedAt": "2026-12-01T00:00:00Z",
            },
            "contentDetails": {"duration": "PT1M23S"},
            "statistics": {"viewCount": "123", "likeCount": "8", "commentCount": "2", "secret": "discard"},
            "status": {
                "uploadStatus": "processed", "privacyStatus": "private",
                "embeddable": True, "license": "youtube", "publicStatsViewable": False,
                "madeForKids": False, "selfDeclaredMadeForKids": False,
                "publishAt": "2027-01-01T12:00:00Z",
                "failureReason": "none", "rejectionReason": "none",
            },
            "processingDetails": {"processingStatus": "succeeded", "processingFailureReason": "none"},
        }]
    })
    from youtube_agent.youtube_api import get_video_details
    result = get_video_details(("abcdefghijk",), "token", opener=opener)
    assert result == [{
        "video_id": "abcdefghijk",
        "channel_id": "UC123",
        "title": "Example video",
        "description": "Description",
        "tags": ["one", "two"],
        "category_id": "22",
        "published_at": "2026-12-01T00:00:00Z",
        "duration_seconds": 83,
        "view_count": "123",
        "like_count": "8",
        "comment_count": "2",
        "upload_status": "processed",
        "privacy_status": "private",
        "embeddable": True,
        "license": "youtube",
        "public_stats_viewable": False,
        "made_for_kids": False,
        "self_declared_made_for_kids": False,
        "publish_at": "2027-01-01T12:00:00Z",
        "failure_reason": "none",
        "rejection_reason": "none",
        "processing_status": "succeeded",
        "processing_failure_reason": "none",
    }]
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0][0].full_url).query)
    assert calls[0][0].full_url.startswith("https://www.googleapis.com/youtube/v3/videos?")
    assert query["id"] == ["abcdefghijk"]


def test_get_video_details_rejects_invalid_ids_and_cross_id_response():
    from youtube_agent.youtube_api import get_video_details
    with pytest.raises(YouTubeReadError, match="valid IDs"):
        get_video_details(("bad/id",), "token", opener=lambda *a, **k: None)
    opener, _ = opener_for({"items": [{"id": "lmnopqrstuv", "snippet": {}}]})
    with pytest.raises(YouTubeReadError, match="identity"):
        get_video_details(("abcdefghijk",), "token", opener=opener)


_FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"
_STATUS_BODY = {
    "id": "abcdefghijk",
    "status": {
        "privacyStatus": "public",
        "embeddable": True,
        "license": "youtube",
        "publicStatsViewable": False,
        "selfDeclaredMadeForKids": False,
    },
}


def test_update_video_status_uses_fixed_put_and_exact_scope():
    opener, calls = opener_for({"id": "abcdefghijk", "status": {"privacyStatus": "public"}})
    result = update_video_status(
        _STATUS_BODY, "access-secret", (_FORCE_SSL,), opener=opener,
    )
    assert result == {"video_id": "abcdefghijk", "status": {"privacyStatus": "public"}}
    request, timeout = calls[0]
    assert request.full_url == "https://www.googleapis.com/youtube/v3/videos?part=status"
    assert request.get_method() == "PUT"
    assert request.get_header("Authorization") == "Bearer access-secret"
    assert request.get_header("Content-type") == "application/json; charset=utf-8"
    assert json.loads(request.data.decode("utf-8")) == _STATUS_BODY
    assert timeout == 15


def test_update_video_status_rejects_upload_only_scope_before_network():
    called = []
    with pytest.raises(YouTubeReadError, match="force-SSL"):
        update_video_status(
            _STATUS_BODY, "token",
            ("https://www.googleapis.com/auth/youtube.upload",),
            opener=lambda *args, **kwargs: called.append(True),
        )
    assert called == []


@pytest.mark.parametrize("bad_body", [
    {"id": "abcdefghijk", "status": {"privacyStatus": "public"}},
    {"id": "abcdefghijk", "status": {
        "privacyStatus": "public", "embeddable": True, "license": "youtube",
        "publicStatsViewable": False, "selfDeclaredMadeForKids": False,
        "unexpected": "field",
    }},
    {"id": "bad/id", "status": _STATUS_BODY["status"]},
    {"id": "abcdefghijk", "status": {
        **_STATUS_BODY["status"], "privacyStatus": "public",
        "publishAt": "2027-01-01T12:00:00Z",
    }},
])
def test_update_video_status_rejects_unapproved_body_shapes(bad_body):
    called = []
    with pytest.raises(YouTubeReadError, match="body|Immediate"):
        update_video_status(
            bad_body, "token", (_FORCE_SSL,),
            opener=lambda *args, **kwargs: called.append(True),
        )
    assert called == []


def test_update_video_status_rejects_bad_readback_and_sanitizes_transport_error():
    opener, _ = opener_for({"id": "lmnopqrstuv", "status": {}})
    with pytest.raises(YouTubeReadError, match="identity"):
        update_video_status(_STATUS_BODY, "token", (_FORCE_SSL,), opener=opener)

    def failed(request, timeout):
        raise RuntimeError("Bearer token leaked in provider error")
    with pytest.raises(YouTubeReadError, match="status update failed") as error:
        update_video_status(_STATUS_BODY, "token", (_FORCE_SSL,), opener=failed)
    assert "Bearer token" not in str(error.value)


def test_update_video_status_requires_valid_schedule_for_private_state():
    scheduled = {
        "id": "abcdefghijk",
        "status": {
            "privacyStatus": "private",
            "publishAt": "2027-01-01T12:00:00Z",
            "embeddable": True,
            "license": "youtube",
            "publicStatsViewable": False,
            "selfDeclaredMadeForKids": False,
        },
    }
    opener, calls = opener_for({"id": "abcdefghijk", "status": scheduled["status"]})
    update_video_status(scheduled, "token", (_FORCE_SSL,), opener=opener)
    assert len(calls) == 1

    for invalid_timestamp in (None, "2027-02-30T12:00:00Z", "2027-01-01T12:00:00+00:00"):
        invalid = {
            "id": "abcdefghijk",
            "status": {**scheduled["status"], "publishAt": invalid_timestamp},
        }
        called = []

        def record_call(*args, _called=called, **kwargs):
            _called.append(True)

        with pytest.raises(YouTubeReadError, match="Scheduled private|timestamp"):
            update_video_status(
                invalid, "token", (_FORCE_SSL,), opener=record_call,
            )
        assert called == []



@pytest.mark.parametrize("timestamp", [
    "2026-12-30T14:20:00Z",
    "2026-12-30T14:35:00Z",
])
def test_update_video_status_rejects_expired_or_too_soon_schedule(timestamp):
    scheduled = {
        "id": "abcdefghijk",
        "status": {
            "privacyStatus": "private",
            "publishAt": timestamp,
            "embeddable": True,
            "license": "youtube",
            "publicStatsViewable": False,
            "selfDeclaredMadeForKids": False,
        },
    }
    called = []
    with pytest.raises(YouTubeReadError, match="10 minutes in the future"):
        update_video_status(
            scheduled, "token", (_FORCE_SSL,),
            opener=lambda *args, **kwargs: called.append(True),
            now=datetime(
                2026, 12, 30, 14, 30, tzinfo=UTC
            ),
        )
    assert called == []


def test_update_video_status_accepts_schedule_beyond_minimum_lead():
    scheduled = {
        "id": "abcdefghijk",
        "status": {
            "privacyStatus": "private",
            "publishAt": "2026-12-30T14:41:00Z",
            "embeddable": True,
            "license": "youtube",
            "publicStatsViewable": False,
            "selfDeclaredMadeForKids": False,
        },
    }
    opener, calls = opener_for({"id": "abcdefghijk", "status": scheduled["status"]})
    update_video_status(
        scheduled, "token", (_FORCE_SSL,), opener=opener,
        now=datetime(
            2026, 12, 30, 14, 30, tzinfo=UTC
        ),
    )
    assert len(calls) == 1


def test_search_public_videos_returns_sampled_public_metrics_and_safe_urls():
    from youtube_agent.youtube_api import search_public_videos

    payloads = [
        {"items": [{
            "id": {"videoId": "abcdefghijk"},
            "snippet": {
                "title": "Topic example", "channelId": "UC123",
                "channelTitle": "Example creator",
                "publishedAt": "2026-12-01T00:00:00Z",
                "description": "Description",
            },
        }]},
        {"items": [{
            "id": "abcdefghijk",
            "snippet": {"channelId": "UC123", "title": "Topic example"},
            "statistics": {"viewCount": "25000", "likeCount": "900", "commentCount": "100"},
            "contentDetails": {"duration": "PT8M"},
        }]},
    ]
    calls = []

    def opener(request, timeout):
        calls.append(request)
        return Response(json.dumps(payloads.pop(0)).encode("utf-8"))

    result = search_public_videos(
        "home workshop", "token", limit=5,
        published_after="2026-12-01T00:00:00Z", opener=opener,
    )
    assert result[0]["video_id"] == "abcdefghijk"
    assert result[0]["view_count"] == "25000"
    assert result[0]["channel_title"] == "Example creator"
    assert result[0]["url"] == "https://www.youtube.com/watch?v=abcdefghijk"
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0].full_url).query)
    assert query["q"] == ["home workshop"]
    assert query["publishedAfter"] == ["2026-12-01T00:00:00Z"]
    assert query["order"] == ["viewCount"]
    assert len(calls) == 2


@pytest.mark.parametrize("kwargs", [
    {"query": ""},
    {"query": "valid", "limit": 0},
    {"query": "valid", "limit": 26},
    {"query": "valid", "order": "rating"},
    {"query": "valid", "published_after": "not-a-date"},
])
def test_search_public_videos_rejects_invalid_inputs(kwargs):
    from youtube_agent.youtube_api import search_public_videos
    with pytest.raises(YouTubeReadError):
        search_public_videos(access_token="token", **kwargs)

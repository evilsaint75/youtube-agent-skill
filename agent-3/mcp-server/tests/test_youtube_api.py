import io
import json
import urllib.parse

import pytest

from youtube_agent.youtube_api import (
    YouTubeReadError,
    get_channel_details,
    list_recent_channel_videos,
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

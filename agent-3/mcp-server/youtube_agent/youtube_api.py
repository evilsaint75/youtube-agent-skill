"""Bounded YouTube Data API helpers with isolated status-update transport.

Reads and the tightly constrained status update use a fixed Google API origin.
Responses are size-limited and projected onto a small set of fields.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

_API_ROOT = "https://www.googleapis.com/youtube/v3/"
_MAX_RESPONSE_BYTES = 256 * 1024
_TIMEOUT_SECONDS = 15


class YouTubeReadError(RuntimeError):
    """Raised when a bounded YouTube read operation fails."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get_json(
    resource: str,
    params: dict[str, str],
    access_token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    if resource not in {"channels", "search", "videos"}:
        raise YouTubeReadError("YouTube API resource is not allowed")
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise YouTubeReadError("Google access token is invalid")
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        _API_ROOT + resource + "?" + query,
        headers={"Accept": "application/json", "Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    if opener is None:
        opener = urllib.request.build_opener(_NoRedirectHandler()).open
    try:
        response = opener(request, timeout=_TIMEOUT_SECONDS)
        with response:
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError:
        raise YouTubeReadError("YouTube API rejected the read request") from None
    except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
        raise YouTubeReadError("YouTube API request failed") from None
    if status != 200 or len(raw) > _MAX_RESPONSE_BYTES:
        raise YouTubeReadError("YouTube API response was invalid or too large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise YouTubeReadError("YouTube API response was not valid JSON") from None
    if not isinstance(payload, dict):
        raise YouTubeReadError("YouTube API response was invalid")
    return payload



_YOUTUBE_FORCE_SSL_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
_STATUS_UPDATE_KEYS = {
    "privacyStatus", "publishAt", "embeddable", "license",
    "publicStatsViewable", "selfDeclaredMadeForKids",
}


def update_video_status(
    body: dict[str, Any],
    access_token: str,
    granted_scopes: tuple[str, ...],
    *,
    opener: Callable[..., Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Perform one tightly constrained videos.update status request.

    This transport primitive is intentionally not connected to any MCP tool or
    publication workflow. Callers must supply verified granted scopes; the
    upload-only OAuth scope is not sufficient. No retries or redirects occur.
    """
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise YouTubeReadError("Google access token is invalid")
    if (
        not isinstance(granted_scopes, tuple)
        or _YOUTUBE_FORCE_SSL_SCOPE not in granted_scopes
    ):
        raise YouTubeReadError("YouTube force-SSL OAuth scope is required")
    if not isinstance(body, dict) or set(body) != {"id", "status"}:
        raise YouTubeReadError("Video status update body is invalid")
    video_id, status = body.get("id"), body.get("status")
    if (
        not isinstance(video_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)
        or not isinstance(status, dict)
        or set(status) - _STATUS_UPDATE_KEYS
        or status.get("privacyStatus") not in {"private", "public"}
        or not isinstance(status.get("embeddable"), bool)
        or not isinstance(status.get("publicStatsViewable"), bool)
        or not isinstance(status.get("selfDeclaredMadeForKids"), bool)
        or status.get("license") not in {"youtube", "creativeCommon"}
    ):
        raise YouTubeReadError("Video status update body is invalid")
    publish_at = status.get("publishAt")
    if status["privacyStatus"] == "public" and publish_at is not None:
        raise YouTubeReadError("Immediate publication cannot include publishAt")
    if status["privacyStatus"] == "private" and publish_at is None:
        raise YouTubeReadError("Scheduled private publication requires publishAt")
    if publish_at is not None:
        if (
            not isinstance(publish_at, str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", publish_at)
        ):
            raise YouTubeReadError("Scheduled publication timestamp is invalid")
        try:
            parsed_publish_at = datetime.fromisoformat(publish_at)
            current_time = now or datetime.now(UTC)
            if current_time.tzinfo is None or current_time.utcoffset() is None:
                raise ValueError("current time must be timezone-aware")
            if parsed_publish_at < current_time.astimezone(UTC) + timedelta(minutes=10):
                raise ValueError("schedule is not sufficiently far in the future")
        except (ValueError, TypeError):
            raise YouTubeReadError(
                "Scheduled publication timestamp must be at least 10 minutes in the future"
            ) from None
    request = urllib.request.Request(
        _API_ROOT + "videos?part=status",
        data=json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {access_token}",
        },
        method="PUT",
    )
    if opener is None:
        opener = urllib.request.build_opener(_NoRedirectHandler()).open
    try:
        response = opener(request, timeout=_TIMEOUT_SECONDS)
        with response:
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
            response_status = getattr(response, "status", 200)
    except urllib.error.HTTPError:
        raise YouTubeReadError("YouTube API rejected the status update") from None
    except Exception:  # noqa: BLE001 - sanitize all transport failures
        raise YouTubeReadError("YouTube API status update failed") from None
    if response_status != 200 or len(raw) > _MAX_RESPONSE_BYTES:
        raise YouTubeReadError("YouTube API status update response was invalid or too large")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise YouTubeReadError("YouTube API status update response was not valid JSON") from None
    if not isinstance(result, dict) or result.get("id") != video_id:
        raise YouTubeReadError("YouTube API status update read-back identity was invalid")
    return {"video_id": video_id, "status": result.get("status")}

def get_channel_details(
    channel_id: str,
    access_token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Read public/owner-visible channel metadata and statistics for one channel."""
    if not isinstance(channel_id, str) or not channel_id or len(channel_id) > 128:
        raise YouTubeReadError("YouTube channel ID is invalid")
    payload = _get_json(
        "channels",
        {"part": "snippet,statistics,contentDetails", "id": channel_id, "maxResults": "1"},
        access_token,
        opener=opener,
    )
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > 1:
        raise YouTubeReadError("YouTube channel response is invalid")
    if not items:
        return {"found": False, "channel_id": channel_id}
    item = items[0]
    if not isinstance(item, dict) or item.get("id") != channel_id:
        raise YouTubeReadError("YouTube channel identity did not match the request")
    snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
    statistics = item.get("statistics") if isinstance(item.get("statistics"), dict) else {}
    return {
        "found": True,
        "channel_id": channel_id,
        "title": snippet.get("title"),
        "description": snippet.get("description"),
        "published_at": snippet.get("publishedAt"),
        "custom_url": snippet.get("customUrl"),
        "statistics": {
            key: statistics[key]
            for key in ("viewCount", "subscriberCount", "hiddenSubscriberCount", "videoCount")
            if key in statistics
        },
    }


def list_recent_channel_videos(
    channel_id: str,
    access_token: str,
    *,
    limit: int = 10,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """List recent video search results for a channel, with bounded result count."""
    if not isinstance(channel_id, str) or not channel_id or len(channel_id) > 128:
        raise YouTubeReadError("YouTube channel ID is invalid")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 25:
        raise YouTubeReadError("Video result limit must be between 1 and 25")
    payload = _get_json(
        "search",
        {
            "part": "snippet",
            "channelId": channel_id,
            "type": "video",
            "order": "date",
            "maxResults": str(limit),
        },
        access_token,
        opener=opener,
    )
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > limit:
        raise YouTubeReadError("YouTube video list response is invalid")
    results = []
    for item in items:
        if not isinstance(item, dict):
            raise YouTubeReadError("YouTube video entry is invalid")
        identifier = item.get("id")
        snippet = item.get("snippet")
        video_id = identifier.get("videoId") if isinstance(identifier, dict) else None
        if (
            not isinstance(video_id, str) or not video_id or len(video_id) > 64
            or not isinstance(snippet, dict)
            or snippet.get("channelId") != channel_id
        ):
            raise YouTubeReadError("YouTube video identity is invalid")
        results.append({
            "video_id": video_id,
            "title": snippet.get("title"),
            "description": snippet.get("description"),
            "published_at": snippet.get("publishedAt"),
            "thumbnail_url": (
                snippet.get("thumbnails", {}).get("medium", {}).get("url")
                if isinstance(snippet.get("thumbnails"), dict) else None
            ),
        })
    return results

def get_video_details(
    video_ids: tuple[str, ...],
    access_token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Read basic metadata for up to 50 exact video IDs; never returns private tokens."""
    if (
        not isinstance(video_ids, tuple) or not 1 <= len(video_ids) <= 50
        or len(set(video_ids)) != len(video_ids)
        or any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", value)
               for value in video_ids)
    ):
        raise YouTubeReadError("Video IDs must contain 1 to 50 unique valid IDs")
    payload = _get_json(
        "videos",
        {"part": "snippet,statistics,contentDetails,status,processingDetails", "id": ",".join(video_ids), "maxResults": str(len(video_ids))},
        access_token,
        opener=opener,
    )
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > len(video_ids):
        raise YouTubeReadError("YouTube video details response is invalid")
    results = []
    for item in items:
        if not isinstance(item, dict) or item.get("id") not in video_ids:
            raise YouTubeReadError("YouTube video details identity is invalid")
        snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
        stats = item.get("statistics") if isinstance(item.get("statistics"), dict) else {}
        content = item.get("contentDetails") if isinstance(item.get("contentDetails"), dict) else {}
        raw_duration = content.get("duration")
        duration_seconds = None
        if isinstance(raw_duration, str):
            match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", raw_duration)
            if match:
                hours, minutes, seconds = (int(value or 0) for value in match.groups())
                duration_seconds = hours * 3600 + minutes * 60 + seconds
        status = item.get("status") if isinstance(item.get("status"), dict) else {}
        processing = item.get("processingDetails") if isinstance(item.get("processingDetails"), dict) else {}
        results.append({
            "video_id": item["id"],
            "channel_id": snippet.get("channelId"),
            "title": snippet.get("title"),
            "description": snippet.get("description"),
            "tags": snippet.get("tags"),
            "category_id": snippet.get("categoryId"),
            "published_at": snippet.get("publishedAt"),
            "duration_seconds": duration_seconds,
            "view_count": stats.get("viewCount"),
            "like_count": stats.get("likeCount"),
            "comment_count": stats.get("commentCount"),
            "upload_status": status.get("uploadStatus"),
            "privacy_status": status.get("privacyStatus"),
            "embeddable": status.get("embeddable"),
            "license": status.get("license"),
            "public_stats_viewable": status.get("publicStatsViewable"),
            "made_for_kids": status.get("madeForKids"),
            "self_declared_made_for_kids": status.get("selfDeclaredMadeForKids"),
            "publish_at": status.get("publishAt"),
            "failure_reason": status.get("failureReason"),
            "rejection_reason": status.get("rejectionReason"),
            "processing_status": processing.get("processingStatus"),
            "processing_failure_reason": processing.get("processingFailureReason"),
        })
    return results


def search_public_videos(
    query: str,
    access_token: str,
    *,
    limit: int = 25,
    published_after: str | None = None,
    order: str = "viewCount",
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Search public YouTube videos and enrich results with public view statistics.

    This is an observed-result sample, not search-volume or recommendation data.
    """
    if not isinstance(query, str) or not query.strip() or len(query.strip()) > 200:
        raise YouTubeReadError("Search query must contain 1 to 200 characters")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 25:
        raise YouTubeReadError("Search result limit must be between 1 and 25")
    if order not in {"viewCount", "date", "relevance"}:
        raise YouTubeReadError("Search order is not supported")
    if published_after is not None and (
        not isinstance(published_after, str)
        or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", published_after)
    ):
        raise YouTubeReadError("Published-after timestamp must be UTC RFC3339")
    params = {
        "part": "snippet",
        "type": "video",
        "q": query.strip(),
        "order": order,
        "maxResults": str(limit),
        "safeSearch": "moderate",
    }
    if published_after:
        params["publishedAfter"] = published_after
    payload = _get_json("search", params, access_token, opener=opener)
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > limit:
        raise YouTubeReadError("YouTube search response is invalid")
    identifiers: list[str] = []
    metadata: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            raise YouTubeReadError("YouTube search entry is invalid")
        identifier, snippet = item.get("id"), item.get("snippet")
        video_id = identifier.get("videoId") if isinstance(identifier, dict) else None
        if (
            not isinstance(video_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)
            or not isinstance(snippet, dict)
        ):
            raise YouTubeReadError("YouTube search entry identity is invalid")
        if video_id in metadata:
            continue
        identifiers.append(video_id)
        metadata[video_id] = {
            "title": snippet.get("title"),
            "channel_id": snippet.get("channelId"),
            "channel_title": snippet.get("channelTitle"),
            "published_at": snippet.get("publishedAt"),
            "description": snippet.get("description"),
        }
    if not identifiers:
        return []
    details = get_video_details(tuple(identifiers), access_token, opener=opener)
    by_id = {entry["video_id"]: entry for entry in details}
    results = []
    for video_id in identifiers:
        item = metadata[video_id]
        stats = by_id.get(video_id, {})
        results.append({
            "video_id": video_id,
            **item,
            "view_count": stats.get("view_count"),
            "like_count": stats.get("like_count"),
            "comment_count": stats.get("comment_count"),
            "duration_seconds": stats.get("duration_seconds"),
            "url": f"https://www.youtube.com/watch?v={video_id}",
        })
    return results

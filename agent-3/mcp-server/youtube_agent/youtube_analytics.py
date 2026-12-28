"""Bounded, read-only YouTube Analytics API reporting helpers."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date
from typing import Any

_API_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
_MAX_RESPONSE_BYTES = 1024 * 1024
_TIMEOUT_SECONDS = 15
_ALLOWED_METRICS = frozenset({
    "views", "estimatedMinutesWatched", "averageViewDuration",
    "averageViewPercentage", "subscribersGained", "subscribersLost",
    "likes", "comments", "shares", "audienceWatchRatio", "relativeRetentionPerformance",
})
_ALLOWED_DIMENSIONS = frozenset({
    "day", "video", "country", "deviceType", "trafficSourceType", "elapsedVideoTimeRatio",
    "creatorContentType",
})


class YouTubeAnalyticsError(RuntimeError):
    """Raised when a bounded YouTube Analytics read operation fails."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _valid_date(value: str) -> date:
    if not isinstance(value, str) or len(value) != 10:
        raise YouTubeAnalyticsError("Analytics dates must use YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise YouTubeAnalyticsError("Analytics dates must use YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise YouTubeAnalyticsError("Analytics dates must use YYYY-MM-DD")
    return parsed


def get_channel_analytics(
    access_token: str,
    *,
    start_date: str,
    end_date: str,
    metrics: tuple[str, ...] = ("views", "estimatedMinutesWatched"),
    dimension: str = "day",
    video_id: str = "",
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Query a constrained set of owner-visible channel metrics; never writes."""
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise YouTubeAnalyticsError("Google access token is invalid")
    start, end = _valid_date(start_date), _valid_date(end_date)
    days = (end - start).days
    if days < 0 or days > 730:
        raise YouTubeAnalyticsError("Analytics date range must be 1 to 731 inclusive days")
    if (
        not isinstance(metrics, tuple) or not metrics or len(metrics) > 8
        or any(not isinstance(metric, str) for metric in metrics)
        or len(set(metrics)) != len(metrics)
        or any(metric not in _ALLOWED_METRICS for metric in metrics)
    ):
        raise YouTubeAnalyticsError("Analytics metrics are invalid or not allowed")
    if not isinstance(dimension, str) or dimension not in _ALLOWED_DIMENSIONS:
        raise YouTubeAnalyticsError("Analytics dimension is not allowed")
    if not isinstance(video_id, str) or (video_id and not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)):
        raise YouTubeAnalyticsError("Analytics video filter is invalid")
    retention_metrics = {"audienceWatchRatio", "relativeRetentionPerformance"}
    if dimension == "elapsedVideoTimeRatio":
        if not video_id or len(metrics) != 1 or metrics[0] not in retention_metrics:
            raise YouTubeAnalyticsError("Audience retention requires one retention metric and a single video filter")
    elif any(metric in retention_metrics for metric in metrics):
        raise YouTubeAnalyticsError("Audience retention metrics require elapsedVideoTimeRatio")
    elif video_id and dimension not in {"day", "country"}:
        raise YouTubeAnalyticsError("Video filtering is only supported for day or country reports")

    if opener is None:
        opener = urllib.request.build_opener(_NoRedirectHandler()).open
    headers: list[Any] = []
    rows: list[Any] = []
    truncated = False
    # Analytics API maxResults is 200. Fetch at most five pages (1,000 rows).
    for page in range(5):
        params = {
            "ids": "channel==MINE",
            "startDate": start_date,
            "endDate": end_date,
            "metrics": ",".join(metrics),
            "dimensions": dimension,
            "sort": "-views" if "video" in dimension.split(",") else dimension,
            "maxResults": "200",
            "startIndex": str(page * 200 + 1),
        }
        if video_id:
            params["filters"] = "video==" + video_id
        request = urllib.request.Request(
            _API_URL + "?" + urllib.parse.urlencode(params),
            headers={"Accept": "application/json", "Authorization": f"Bearer {access_token}"},
            method="GET",
        )
        try:
            response = opener(request, timeout=_TIMEOUT_SECONDS)
            with response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            # Surface only Google's machine-readable reason code, never its message/body or token.
            reason = ""
            try:
                error_payload = json.loads(exc.read(_MAX_RESPONSE_BYTES).decode("utf-8"))
                errors = error_payload.get("error", {}).get("errors", [])
                if errors and isinstance(errors[0], dict):
                    candidate = errors[0].get("reason", "")
                    if isinstance(candidate, str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}", candidate):
                        reason = candidate
            except Exception:  # noqa: BLE001, S110 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning; best-effort cleanup or diagnostic parsing must not mask the primary operation failure
                pass
            suffix = f", reason {reason}" if reason else ""
            raise YouTubeAnalyticsError(
                f"YouTube Analytics API request was rejected (HTTP {exc.code}{suffix})"
            ) from None
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise YouTubeAnalyticsError("YouTube Analytics API request failed") from None
        if status != 200 or len(raw) > _MAX_RESPONSE_BYTES:
            raise YouTubeAnalyticsError("YouTube Analytics response was invalid or too large")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise YouTubeAnalyticsError("YouTube Analytics response was not valid JSON") from None
        if not isinstance(payload, dict):
            raise YouTubeAnalyticsError("YouTube Analytics response was invalid")
        page_headers, page_rows = payload.get("columnHeaders", []), payload.get("rows", [])
        if (
            not isinstance(page_headers, list) or len(page_headers) > 16
            or not isinstance(page_rows, list) or len(page_rows) > 200
        ):
            raise YouTubeAnalyticsError("YouTube Analytics result shape is invalid")
        if page == 0:
            headers = page_headers
        elif page_headers != headers:
            raise YouTubeAnalyticsError("YouTube Analytics column headers changed between pages")
        rows.extend(page_rows)
        if len(page_rows) < 200:
            break
        if page == 4:
            truncated = True
    projected_headers = []
    for item in headers:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise YouTubeAnalyticsError("YouTube Analytics column header is invalid")
        projected_headers.append({
            "name": item["name"],
            "data_type": item.get("dataType") if isinstance(item.get("dataType"), str) else "",
        })
    if any(not isinstance(row, list) or len(row) != len(projected_headers) for row in rows):
        raise YouTubeAnalyticsError("YouTube Analytics data row is invalid")
    return {
        "start_date": start_date,
        "end_date": end_date,
        "metrics": list(metrics),
        "dimension": dimension,
        "column_headers": projected_headers,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
    }

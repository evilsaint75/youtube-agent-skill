import io
import json
import urllib.parse

import pytest

from youtube_agent.youtube_analytics import YouTubeAnalyticsError, get_channel_analytics


class Response(io.BytesIO):
    status = 200


def make_opener(payload):
    calls = []

    def opener(request, timeout):
        calls.append((request, timeout))
        return Response(json.dumps(payload).encode("utf-8"))

    return opener, calls


def test_analytics_query_is_read_only_channel_scoped_and_projects_result():
    opener, calls = make_opener({
        "columnHeaders": [
            {"name": "day", "dataType": "STRING", "unexpected": "discard"},
            {"name": "views", "dataType": "INTEGER"},
        ],
        "rows": [["2026-12-01", 42], ["2026-12-02", 51]],
        "kind": "youtubeAnalytics#resultTable",
    })
    result = get_channel_analytics(
        "access-token",
        start_date="2026-12-01",
        end_date="2026-12-02",
        metrics=("views",),
        dimension="day",
        opener=opener,
    )
    request, timeout = calls[0]
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
    assert request.full_url.startswith("https://youtubeanalytics.googleapis.com/v2/reports?")
    assert request.get_method() == "GET"
    assert request.get_header("Authorization") == "Bearer access-token"
    assert query["ids"] == ["channel==MINE"]
    assert query["metrics"] == ["views"]
    assert query["dimensions"] == ["day"]
    assert query["maxResults"] == ["200"]
    assert query["startIndex"] == ["1"]
    assert timeout == 15
    assert result["rows"] == [["2026-12-01", 42], ["2026-12-02", 51]]
    assert result["column_headers"][0] == {"name": "day", "data_type": "STRING"}


@pytest.mark.parametrize("kwargs", [
    {"start_date": "2026-02-30", "end_date": "2026-03-01"},
    {"start_date": "2026-03-02", "end_date": "2026-03-01"},
    {"start_date": "2024-01-01", "end_date": "2026-12-31"},
    {"start_date": "2026-01-01", "end_date": "2026-01-02", "metrics": ("monetizedPlaybacks",)},
    {"start_date": "2026-01-01", "end_date": "2026-01-02", "dimension": "channel"},
    {"start_date": "2026-01-01", "end_date": "2026-01-02", "video_id": "bad/id"},
])
def test_analytics_rejects_invalid_or_unapproved_query_parameters(kwargs):
    options = {
        "start_date": "2026-01-01",
        "end_date": "2026-01-02",
        "opener": lambda *args, **kw: None,
    }
    options.update(kwargs)
    with pytest.raises(YouTubeAnalyticsError):
        get_channel_analytics("token", **options)


def test_analytics_video_filter_is_encoded_and_scoped():
    opener, calls = make_opener({"columnHeaders": [], "rows": []})
    get_channel_analytics(
        "token",
        start_date="2026-01-01",
        end_date="2026-01-02",
        metrics=("views",),
        video_id="abcdefghijk",
        opener=opener,
    )
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0][0].full_url).query)
    assert query["filters"] == ["video==abcdefghijk"]


def test_analytics_rejects_oversized_redirect_and_malformed_results():
    def huge(request, timeout):
        return Response(b" " * (1024 * 1024 + 1))

    with pytest.raises(YouTubeAnalyticsError, match="too large"):
        get_channel_analytics(
            "token", start_date="2026-01-01", end_date="2026-01-02", opener=huge
        )

    class Redirect(Response):
        status = 302

    with pytest.raises(YouTubeAnalyticsError, match="invalid or too large"):
        get_channel_analytics(
            "token",
            start_date="2026-01-01",
            end_date="2026-01-02",
            opener=lambda *args, **kw: Redirect(b"{}"),
        )

    opener, _ = make_opener({"columnHeaders": [{"name": "views"}], "rows": [["1", 2]]})
    with pytest.raises(YouTubeAnalyticsError, match="data row"):
        get_channel_analytics(
            "token",
            start_date="2026-01-01",
            end_date="2026-01-02",
            opener=opener,
        )

def test_analytics_paginates_within_bounded_page_and_row_limits():
    calls = []
    headers = [{"name": "video", "dataType": "STRING"}]

    def opener(request, timeout):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
        start = int(query["startIndex"][0])
        calls.append(start)
        count = 200 if start == 1 else 3
        rows = [[f"video-{index}"] for index in range(start, start + count)]
        return Response(json.dumps({"columnHeaders": headers, "rows": rows}).encode())

    result = get_channel_analytics(
        "token",
        start_date="2026-01-01",
        end_date="2026-01-02",
        metrics=("views",),
        dimension="video",
        opener=opener,
    )
    assert calls == [1, 201]
    assert result["row_count"] == 203
    assert result["truncated"] is False

def test_video_dimension_sorts_by_views_descending():
    opener, calls = make_opener({
        "columnHeaders": [
            {"name": "video", "dataType": "STRING"},
            {"name": "views", "dataType": "INTEGER"},
        ],
        "rows": [["abcdefghijk", 12]],
    })
    result = get_channel_analytics(
        "token",
        start_date="2026-12-01",
        end_date="2026-12-02",
        metrics=("views",),
        dimension="video",
        opener=opener,
    )
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0][0].full_url).query)
    assert query["sort"] == ["-views"]
    assert result["rows"] == [["abcdefghijk", 12]]



def test_audience_retention_report_requires_single_video_and_one_retention_metric():
    opener, calls = make_opener({
        "columnHeaders": [
            {"name": "elapsedVideoTimeRatio", "dataType": "FLOAT"},
            {"name": "audienceWatchRatio", "dataType": "FLOAT"},
        ],
        "rows": [[0.0, 1.0], [0.25, 0.62], [1.0, 0.2]],
    })
    result = get_channel_analytics(
        "token", start_date="2026-12-01", end_date="2026-12-27",
        metrics=("audienceWatchRatio",), dimension="elapsedVideoTimeRatio",
        video_id="abcdefghijk", opener=opener,
    )
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0][0].full_url).query)
    assert query["dimensions"] == ["elapsedVideoTimeRatio"]
    assert query["metrics"] == ["audienceWatchRatio"]
    assert query["filters"] == ["video==abcdefghijk"]
    assert result["rows"][-1] == [1.0, 0.2]


@pytest.mark.parametrize("kwargs", [
    {"dimension": "elapsedVideoTimeRatio", "metrics": ("audienceWatchRatio",)},
    {"dimension": "elapsedVideoTimeRatio", "metrics": ("views",), "video_id": "abcdefghijk"},
    {"dimension": "day", "metrics": ("audienceWatchRatio",), "video_id": "abcdefghijk"},
    {"dimension": "elapsedVideoTimeRatio", "metrics": ("audienceWatchRatio", "relativeRetentionPerformance"), "video_id": "abcdefghijk"},
])
def test_audience_retention_rejects_invalid_report_combinations(kwargs):
    options = {
        "start_date": "2026-12-01", "end_date": "2026-12-27",
        "opener": lambda *args, **kw: None,
        "metrics": ("views",), "dimension": "day",
    }
    options.update(kwargs)
    with pytest.raises(YouTubeAnalyticsError):
        get_channel_analytics("token", **options)

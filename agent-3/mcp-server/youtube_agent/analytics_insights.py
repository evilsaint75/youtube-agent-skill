"""Deterministic, evidence-bounded summaries of YouTube Analytics reports."""
from __future__ import annotations

import re
from datetime import date
from statistics import median
from typing import Any


def summarize_daily_report(report: dict[str, Any]) -> dict[str, Any]:
    """Summarize daily report rows without inventing missing data or causal explanations."""
    headers = report.get("column_headers")
    rows = report.get("rows")
    if not isinstance(headers, list) or not isinstance(rows, list):
        raise ValueError("Analytics report must contain column_headers and rows")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    names = [item.get("name") for item in headers if isinstance(item, dict)]
    if len(names) != len(headers) or len(set(names)) != len(names):
        raise ValueError("Analytics report headers are invalid")
    required = ("day", "views", "estimatedMinutesWatched")
    if any(name not in names for name in required):
        raise ValueError("Daily report is missing required metrics")
    indexes = {name: names.index(name) for name in names}
    parsed = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(names):
            raise ValueError("Analytics report row is invalid")
        day = date.fromisoformat(row[indexes["day"]])
        views = row[indexes["views"]]
        minutes = row[indexes["estimatedMinutesWatched"]]
        if type(views) is not int or views < 0 or type(minutes) is not int or minutes < 0:
            raise ValueError("Analytics report contains invalid metric values")
        parsed.append((day, views, minutes, row))
    parsed.sort(key=lambda item: item[0])
    total_views = sum(item[1] for item in parsed)
    total_minutes = sum(item[2] for item in parsed)
    best = max(parsed, key=lambda item: item[1], default=None)
    split = len(parsed) // 2
    first, second = parsed[:split], parsed[split:]
    first_avg = sum(item[1] for item in first) / len(first) if first else None
    second_avg = sum(item[1] for item in second) / len(second) if second else None
    change_pct = (
        round((second_avg - first_avg) / first_avg * 100, 1)
        if first_avg not in (None, 0) and second_avg is not None else None
    )
    weighted_duration = None
    if "averageViewDuration" in indexes and total_views:
        weighted_duration = round(sum(
            item[1] * item[3][indexes["averageViewDuration"]] for item in parsed
        ) / total_views)
    recommendations = []
    if len(parsed) < 7:
        recommendations.append("Collect at least seven daily observations before drawing trend conclusions.")
    if total_views == 0:
        recommendations.append("There are no recorded views in this period; gather more data before comparing content.")
    elif change_pct is not None and change_pct < -20:
        recommendations.append("Views per reported day fell between the two halves; inspect recent video topics and traffic sources.")
    elif change_pct is not None and change_pct > 20:
        recommendations.append("Views per reported day rose between the two halves; inspect the strongest videos and traffic sources for repeatable patterns.")
    else:
        recommendations.append("Compare video-level views and watch time before changing the publishing strategy.")
    return {
        "start_date": report.get("start_date"),
        "end_date": report.get("end_date"),
        "days_reported": len(parsed),
        "views": total_views,
        "estimated_minutes_watched": total_minutes,
        "average_views_per_reported_day": round(total_views / len(parsed), 1) if parsed else 0,
        "weighted_average_view_duration_seconds": weighted_duration,
        "best_day": {"date": best[0].isoformat(), "views": best[1]} if best else None,
        "first_half_average_daily_views": round(first_avg, 1) if first_avg is not None else None,
        "second_half_average_daily_views": round(second_avg, 1) if second_avg is not None else None,
        "half_to_half_change_percent": change_pct,
        "recommendations": recommendations,
        "truncated": bool(report.get("truncated", False)),
        "method_note": "Descriptive statistics only; changes are not attributed to causes. Averages use days returned by YouTube Analytics.",
    }


def summarize_weekly_report(report: dict[str, Any]) -> dict[str, Any]:
    """Group daily Analytics rows into ISO weeks; partial weeks remain explicitly partial."""
    headers, rows = report.get("column_headers"), report.get("rows")
    if not isinstance(headers, list) or not isinstance(rows, list):
        raise ValueError("Analytics report must contain column_headers and rows")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    names = [item.get("name") for item in headers if isinstance(item, dict)]
    if len(names) != len(headers) or len(set(names)) != len(names):
        raise ValueError("Analytics report headers are invalid")
    required = ("day", "views", "estimatedMinutesWatched")
    if any(name not in names for name in required):
        raise ValueError("Daily report is missing required metrics")
    indexes = {name: names.index(name) for name in names}
    weeks: dict[str, list[tuple[date, int, int, int | None]]] = {}
    seen: set[date] = set()
    for row in rows:
        if not isinstance(row, list) or len(row) != len(names):
            raise ValueError("Analytics report row is invalid")
        day = date.fromisoformat(row[indexes["day"]])
        views, minutes = row[indexes["views"]], row[indexes["estimatedMinutesWatched"]]
        duration = row[indexes["averageViewDuration"]] if "averageViewDuration" in indexes else None
        if day in seen:
            raise ValueError("Analytics report contains duplicate dates")
        seen.add(day)
        if type(views) is not int or views < 0 or type(minutes) is not int or minutes < 0:
            raise ValueError("Analytics report contains invalid metric values")
        if duration is not None and (type(duration) is not int or duration < 0):
            raise ValueError("Analytics report contains invalid average view duration")
        iso = day.isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        weeks.setdefault(key, []).append((day, views, minutes, duration))
    weekly = []
    for key, entries in sorted(weeks.items()):
        entries.sort(key=lambda item: item[0])
        views = sum(item[1] for item in entries)
        minutes = sum(item[2] for item in entries)
        weighted_views = sum(item[1] for item in entries if item[3] is not None)
        weighted_seconds = sum(item[1] * item[3] for item in entries if item[3] is not None)
        weekly.append({
            "iso_week": key,
            "week_start": entries[0][0].isoformat(),
            "week_end": entries[-1][0].isoformat(),
            "days_reported": len(entries),
            "partial_week": len(entries) < 7,
            "views": views,
            "estimated_minutes_watched": minutes,
            "average_views_per_reported_day": round(views / len(entries), 1),
            "weighted_average_view_duration_seconds": round(weighted_seconds / weighted_views) if weighted_views else None,
        })
    return {
        "start_date": report.get("start_date"),
        "end_date": report.get("end_date"),
        "weeks_reported": len(weekly),
        "days_reported": len(seen),
        "weeks": weekly,
        "truncated": bool(report.get("truncated", False)),
        "method_note": "Weeks use ISO Monday-to-Sunday boundaries. Weeks with fewer than seven returned daily observations are marked partial; missing days are not imputed. Descriptive comparisons do not establish causes.",
    }


def summarize_video_cohorts(videos: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate date-range video metrics by publication month, without causal claims."""
    if not isinstance(videos, list) or len(videos) > 50:
        raise ValueError("Video cohort input must be a list of at most 50 videos")
    cohorts: dict[str, list[dict[str, Any]]] = {}
    for video in videos:
        if not isinstance(video, dict):
            raise TypeError("Video cohort entry is invalid")
        published = video.get("published_at")
        if not isinstance(published, str) or len(published) < 7:
            continue
        try:
            date.fromisoformat(published[:10])
        except ValueError:
            continue
        views, minutes = video.get("views"), video.get("estimated_minutes_watched")
        duration = video.get("average_view_duration_seconds")
        if type(views) is not int or views < 0 or type(minutes) is not int or minutes < 0:
            raise ValueError("Video cohort metrics must be non-negative integers")
        if duration is not None and (type(duration) is not int or duration < 0):
            raise ValueError("Video cohort duration must be a non-negative integer")
        cohorts.setdefault(published[:7], []).append(video)
    results = []
    for month, entries in sorted(cohorts.items()):
        views, minutes = sum(x["views"] for x in entries), sum(x["estimated_minutes_watched"] for x in entries)
        weighted = sum(x["views"] * x["average_view_duration_seconds"] for x in entries if x.get("average_view_duration_seconds") is not None)
        weighted_views = sum(x["views"] for x in entries if x.get("average_view_duration_seconds") is not None)
        results.append({
            "publication_month": month, "video_count": len(entries), "period_views": views,
            "period_estimated_minutes_watched": minutes,
            "average_period_views_per_video": round(views / len(entries), 1),
            "weighted_average_view_duration_seconds": round(weighted / weighted_views) if weighted_views else None,
            "video_titles": [x.get("title") for x in entries if isinstance(x.get("title"), str)],
        })
    duration_groups: dict[str, list[dict[str, Any]]] = {"under_60_seconds": [], "60_to_180_seconds": [], "over_180_seconds": []}
    for video in videos:
        duration = video.get("duration_seconds")
        if type(duration) is not int or duration < 0:
            continue
        band = "under_60_seconds" if duration < 60 else "60_to_180_seconds" if duration <= 180 else "over_180_seconds"
        duration_groups[band].append(video)
    duration_bands = []
    for band, entries in duration_groups.items():
        if not entries:
            continue
        views, minutes = sum(x["views"] for x in entries), sum(x["estimated_minutes_watched"] for x in entries)
        weighted = sum(x["views"] * x["average_view_duration_seconds"] for x in entries if x.get("average_view_duration_seconds") is not None)
        weighted_views = sum(x["views"] for x in entries if x.get("average_view_duration_seconds") is not None)
        duration_bands.append({
            "duration_band": band, "video_count": len(entries), "period_views": views,
            "period_estimated_minutes_watched": minutes,
            "average_period_views_per_video": round(views / len(entries), 1),
            "weighted_average_view_duration_seconds": round(weighted / weighted_views) if weighted_views else None,
        })
    return {
        "cohorts": results, "cohort_count": len(results),
        "videos_with_publication_month": sum(x["video_count"] for x in results),
        "duration_bands": duration_bands,
        "videos_with_duration": sum(x["video_count"] for x in duration_bands),
        "method_note": "Groups only videos returned by the selected date-range Analytics report, by publication month and runtime band. Runtime bands are not a Shorts-versus-long-form classification: the Data API response does not establish aspect ratio or actual YouTube format. Period metrics are not lifetime totals; small or incomplete cohorts should not be treated as causal evidence.",
    }




def summarize_content_type_report(report: dict[str, Any]) -> dict[str, Any]:
    """Aggregate official creatorContentType Analytics rows; never infer format from runtime."""
    headers, rows = report.get("column_headers"), report.get("rows")
    if not isinstance(headers, list) or not isinstance(rows, list):
        raise ValueError("Content type report must contain column_headers and rows")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    names = [item.get("name") for item in headers if isinstance(item, dict)]
    if len(names) != len(headers) or len(set(names)) != len(names):
        raise ValueError("Content type report headers are invalid")
    required = ("creatorContentType", "views", "estimatedMinutesWatched")
    if any(name not in names for name in required):
        raise ValueError("Content type report is missing required columns")
    indexes = {name: names.index(name) for name in names}
    type_labels = {"liveStream": "LIVE_STREAM", "shorts": "SHORTS", "story": "STORY", "videoOnDemand": "VIDEO_ON_DEMAND", "unspecified": "UNSPECIFIED"}
    formats = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(names):
            raise ValueError("Content type report row is invalid")
        content_type = row[indexes["creatorContentType"]]
        views, minutes = row[indexes["views"]], row[indexes["estimatedMinutesWatched"]]
        if content_type not in type_labels:
            raise ValueError("Content type report contains an unknown format")
        if type(views) is not int or views < 0 or type(minutes) is not int or minutes < 0:
            raise ValueError("Content type report contains invalid metrics")
        formats.append({"content_type": type_labels[content_type], "views": views, "estimated_minutes_watched": minutes})
    formats.sort(key=lambda item: item["views"], reverse=True)
    return {
        "formats": formats,
        "format_count": len(formats),
        "method_note": "Format labels come from YouTube Analytics creatorContentType values (SHORTS, VIDEO_ON_DEMAND, LIVE_STREAM, STORY, UNSPECIFIED), not duration heuristics. Metrics are aggregated by content type for the selected date range; this report does not classify individual video IDs. Types with no report rows are not assumed to have zero activity.",
    }



def rank_topics_with_channel_analytics(
    topics: list[dict[str, Any]],
    videos: list[dict[str, Any]],
) -> dict[str, Any]:
    """Add a cautious title-overlap signal from date-range video performance.

    This is a lexical heuristic, not semantic topic classification or a causal
    estimate. A signal is applied only when at least two historical video titles
    overlap a candidate. Metrics are date-range views, not lifetime totals.
    """
    if not isinstance(topics, list) or len(topics) > 500:
        raise ValueError("topics must be a list of at most 500 items")
    if not isinstance(videos, list) or len(videos) > 50:
        raise ValueError("videos must be a list of at most 50 items")
    stop_words = {
        "about", "after", "again", "against", "along", "also", "among", "and",
        "are", "because", "been", "before", "being", "between", "both", "but",
        "can", "could", "from", "have", "into", "its", "more", "most", "new",
        "not", "our", "out", "over", "than", "that", "the", "their", "them",
        "then", "there", "these", "they", "this", "those", "through", "under",
        "using", "was", "were", "what", "when", "where", "which", "while",
        "with", "would", "your", "you", "how", "why", "who", "for", "all",
        "one", "two", "best", "top", "guide", "ways", "make", "made",
    }

    def tokens(value: str) -> set[str]:
        return {
            word for word in re.findall(r"[a-z0-9]{3,}", value.casefold())
            if word not in stop_words
        }

    valid_videos: list[dict[str, Any]] = []
    for video in videos:
        if not isinstance(video, dict):
            raise ValueError("video analytics entries must be objects")  # noqa: TRY004 - public report validation contract
        title, views, minutes = video.get("title"), video.get("views"), video.get("estimated_minutes_watched")
        if not isinstance(title, str) or not title.strip():
            continue
        if type(views) is not int or views < 0 or type(minutes) is not int or minutes < 0:
            raise ValueError("video analytics metrics must be non-negative integers")
        valid_videos.append({**video, "_tokens": tokens(title)})
    channel_median_views = median([item["views"] for item in valid_videos]) if valid_videos else None
    ranked: list[dict[str, Any]] = []
    for topic in topics:
        if not isinstance(topic, dict) or not isinstance(topic.get("title"), str):
            raise ValueError("each scored topic must contain a title")  # noqa: TRY004 - public JSON validation contract
        topic_tokens = tokens(topic["title"])
        matches = []
        for video in valid_videos:
            overlap = len(topic_tokens & video["_tokens"]) / len(topic_tokens) if topic_tokens else 0.0
            if overlap >= 0.30:
                matches.append((overlap, video))
        matched_views = [item["views"] for _, item in matches]
        matched_median = median(matched_views) if matched_views else None
        adjustment = 0.0
        applied = len(matches) >= 2 and channel_median_views is not None and channel_median_views > 0
        if applied:
            adjustment = round(max(-1.0, min(1.0, (matched_median / channel_median_views - 1.0) * 0.5)), 2)
        base_score = topic.get("score")
        if type(base_score) not in (int, float) or isinstance(base_score, bool) or not 0 <= base_score <= 10:
            raise ValueError("each topic score must be a number from 0 to 10")
        ranked.append({
            **topic,
            "operator_score": round(float(base_score), 2),
            "analytics_adjustment": adjustment,
            "analytics_adjusted_score": round(max(0.0, min(10.0, float(base_score) + adjustment)), 2),
            "channel_analytics_signal": {
                "matched_video_count": len(matches),
                "matched_video_titles": [item["title"] for _, item in matches[:10]],
                "matched_median_period_views": matched_median,
                "channel_median_period_views": channel_median_views,
                "applied": applied,
                "date_range_metrics": True,
                "matching_method": "candidate_title_token_coverage_at_least_0.30",
            },
        })
    ranked.sort(key=lambda item: (-item["analytics_adjusted_score"], -item["operator_score"]))
    return {
        "topics": ranked,
        "topic_count": len(ranked),
        "historical_video_count": len(valid_videos),
        "channel_median_period_views": channel_median_views,
        "method": "lexical_overlap_with_date_range_video_analytics_v1",
        "limitations": [
            "Title-word overlap is a weak heuristic, not semantic topic understanding.",
            "Only two or more matching historical videos can adjust a topic score.",
            "Date-range views are affected by publication age, impressions, traffic and other factors.",
            "The adjustment is capped at plus or minus one point and does not establish causality.",
            "No candidate is treated as fact-checked or guaranteed to perform.",
        ],
    }

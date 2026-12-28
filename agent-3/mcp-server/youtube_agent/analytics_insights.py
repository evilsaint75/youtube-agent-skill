"""Deterministic, evidence-bounded summaries of YouTube Analytics reports."""
from __future__ import annotations

from datetime import date
from typing import Any


def summarize_daily_report(report: dict[str, Any]) -> dict[str, Any]:
    """Summarize daily report rows without inventing missing data or causal explanations."""
    headers = report.get("column_headers")
    rows = report.get("rows")
    if not isinstance(headers, list) or not isinstance(rows, list):
        raise ValueError("Analytics report must contain column_headers and rows")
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
    first = parsed[:split]
    second = parsed[split:]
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
        views = video.get("views")
        minutes = video.get("estimated_minutes_watched")
        duration = video.get("average_view_duration_seconds")
        if type(views) is not int or views < 0 or type(minutes) is not int or minutes < 0:
            raise ValueError("Video cohort metrics must be non-negative integers")
        if duration is not None and (type(duration) is not int or duration < 0):
            raise ValueError("Video cohort duration must be a non-negative integer")
        cohorts.setdefault(published[:7], []).append(video)
    results = []
    for month, entries in sorted(cohorts.items()):
        views = sum(item["views"] for item in entries)
        minutes = sum(item["estimated_minutes_watched"] for item in entries)
        duration_weight = sum(
            item["views"] * item["average_view_duration_seconds"]
            for item in entries if item.get("average_view_duration_seconds") is not None
        )
        duration_views = sum(
            item["views"] for item in entries if item.get("average_view_duration_seconds") is not None
        )
        results.append({
            "publication_month": month,
            "video_count": len(entries),
            "period_views": views,
            "period_estimated_minutes_watched": minutes,
            "average_period_views_per_video": round(views / len(entries), 1),
            "weighted_average_view_duration_seconds": round(duration_weight / duration_views) if duration_views else None,
            "video_titles": [item.get("title") for item in entries if isinstance(item.get("title"), str)],
        })
    duration_groups: dict[str, list[dict[str, Any]]] = {
        "under_60_seconds": [], "60_to_180_seconds": [], "over_180_seconds": [],
    }
    for video in videos:
        duration = video.get("duration_seconds")
        if type(duration) is not int or duration < 0:
            continue
        if duration < 60:
            duration_groups["under_60_seconds"].append(video)
        elif duration <= 180:
            duration_groups["60_to_180_seconds"].append(video)
        else:
            duration_groups["over_180_seconds"].append(video)
    duration_bands = []
    for band, entries in duration_groups.items():
        if not entries:
            continue
        views = sum(item["views"] for item in entries)
        minutes = sum(item["estimated_minutes_watched"] for item in entries)
        weighted = sum(
            item["views"] * item["average_view_duration_seconds"]
            for item in entries if item.get("average_view_duration_seconds") is not None
        )
        weighted_views = sum(
            item["views"] for item in entries if item.get("average_view_duration_seconds") is not None
        )
        duration_bands.append({
            "duration_band": band,
            "video_count": len(entries),
            "period_views": views,
            "period_estimated_minutes_watched": minutes,
            "average_period_views_per_video": round(views / len(entries), 1),
            "weighted_average_view_duration_seconds": round(weighted / weighted_views) if weighted_views else None,
        })
    return {
        "cohorts": results,
        "cohort_count": len(results),
        "videos_with_publication_month": sum(item["video_count"] for item in results),
        "duration_bands": duration_bands,
        "videos_with_duration": sum(item["video_count"] for item in duration_bands),
        "method_note": "Groups only videos returned by the selected date-range Analytics report, by publication month and runtime band. Runtime bands are not a Shorts-versus-long-form classification: the Data API response does not establish aspect ratio or actual YouTube format. Period metrics are not lifetime totals; small or incomplete cohorts should not be treated as causal evidence.",
    }


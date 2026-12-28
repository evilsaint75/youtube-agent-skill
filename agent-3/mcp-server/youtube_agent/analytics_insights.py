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

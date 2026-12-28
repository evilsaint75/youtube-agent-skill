"""Deterministic editorial topic scoring and series planning.

Scores are based only on operator-supplied inputs. They are prioritisation aids,
not audience research, trend detection, competitor monitoring or performance forecasts.
"""
from __future__ import annotations

from typing import Any

SIGNALS = ("audience_demand", "channel_fit", "evidence_readiness", "production_feasibility")
WEIGHTS = {
    "audience_demand": 0.30,
    "channel_fit": 0.30,
    "evidence_readiness": 0.25,
    "production_feasibility": 0.15,
}


def _score(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number from 0 to 10")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    if not 0 <= value <= 10:
        raise ValueError(f"{field} must be a number from 0 to 10")
    return float(value)


def score_topic(topic: dict[str, Any]) -> dict[str, Any]:
    """Score one supplied topic using four transparent 0–10 editorial signals."""
    if not isinstance(topic, dict):
        raise ValueError("topic must be an object")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
    title = topic.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ValueError("title is required and must be 200 characters or fewer")
    scores = {key: _score(topic.get(key), key) for key in SIGNALS}
    risk = _score(topic.get("risk", 0), "risk")
    weighted = sum(scores[key] * WEIGHTS[key] for key in SIGNALS)
    final = round(max(0.0, min(10.0, weighted - risk * 0.20)), 2)
    return {
        "title": title.strip(),
        "score": final,
        "signals": scores,
        "risk": risk,
        "weights": dict(WEIGHTS),
        "method": "weighted_operator_estimates_v1",
        "limitations": [
            "Inputs are operator estimates, not measured audience demand.",
            "No search, trend, competitor or channel analytics data is collected.",
            "Score is a planning aid, not a view or revenue prediction.",
        ],
    }


def plan_series(topics: list[dict[str, Any]], max_per_series: int = 10) -> dict[str, Any]:
    """Rank supplied topics within named series; preserve source order for score ties."""
    if not isinstance(topics, list) or len(topics) > 500:
        raise ValueError("topics must be a list of at most 500 items")
    if isinstance(max_per_series, bool) or not isinstance(max_per_series, int) or not 1 <= max_per_series <= 50:
        raise ValueError("max_per_series must be an integer from 1 to 50")
    groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, item in enumerate(topics):
        if not isinstance(item, dict):
            raise ValueError(f"topic at index {index} must be an object")  # noqa: TRY004 - JSON and external payload validation intentionally uses ValueError as the public input-validation contract
        series = item.get("series")
        if not isinstance(series, str) or not series.strip() or len(series.strip()) > 120:
            raise ValueError(f"topic at index {index} needs a series name")
        scored = score_topic(item)
        groups.setdefault(series.strip(), []).append((index, scored))
    output = []
    for name, items in groups.items():
        ranked = sorted(items, key=lambda pair: (-pair[1]["score"], pair[0]))
        output.append({
            "series": name,
            "topics": [entry for _, entry in ranked[:max_per_series]],
            "omitted_count": max(0, len(ranked) - max_per_series),
        })
    return {
        "series": output,
        "topic_count": len(topics),
        "method": "operator_supplied_scores_only",
        "limitations": [
            "Series membership is supplied by the operator.",
            "Ordering is based only on the transparent topic score.",
            "No competitor monitoring, audience research or analytics is performed.",
        ],
    }

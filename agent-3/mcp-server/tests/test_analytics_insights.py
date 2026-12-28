import pytest

from youtube_agent.analytics_insights import summarize_daily_report


def report(rows, headers=None):
    return {
        "start_date": "2026-12-01",
        "end_date": "2026-12-04",
        "column_headers": headers or [
            {"name": "day"}, {"name": "views"},
            {"name": "estimatedMinutesWatched"},
            {"name": "averageViewDuration"},
        ],
        "rows": rows,
        "truncated": False,
    }


def test_summary_aggregates_and_weights_average_view_duration():
    result = summarize_daily_report(report([
        ["2026-12-01", 10, 5, 30],
        ["2026-12-02", 30, 30, 60],
        ["2026-12-03", 0, 0, 0],
        ["2026-12-04", 20, 10, 15],
    ]))
    assert result["views"] == 60
    assert result["estimated_minutes_watched"] == 45
    assert result["average_views_per_reported_day"] == 15
    assert result["weighted_average_view_duration_seconds"] == 40
    assert result["best_day"] == {"date": "2026-12-02", "views": 30}
    assert result["days_reported"] == 4


def test_summary_reports_half_to_half_change_without_claiming_causality():
    result = summarize_daily_report(report([
        ["2026-12-01", 100, 10, 10],
        ["2026-12-02", 100, 10, 10],
        ["2026-12-03", 50, 5, 10],
        ["2026-12-04", 50, 5, 10],
    ]))
    assert result["half_to_half_change_percent"] == -50.0
    assert "traffic sources" in result["recommendations"][1]
    assert "not attributed to causes" in result["method_note"]


def test_summary_handles_empty_report_and_small_sample():
    result = summarize_daily_report(report([]))
    assert result["views"] == 0
    assert result["best_day"] is None
    assert result["half_to_half_change_percent"] is None
    assert len(result["recommendations"]) == 2


@pytest.mark.parametrize("rows", [
    [["2026-12-01", -1, 2, 3]],
    [["2026-12-01", 1.5, 2, 3]],
    [["2026-12-01", 1, 2]],
])
def test_summary_rejects_malformed_rows(rows):
    with pytest.raises(ValueError):
        summarize_daily_report(report(rows))


def test_summary_rejects_missing_required_columns():
    with pytest.raises(ValueError, match="missing required metrics"):
        summarize_daily_report(report([], headers=[{"name": "day"}, {"name": "views"}]))

import pytest

from youtube_agent.analytics_insights import (
    rank_topics_with_channel_analytics,
    summarize_daily_report,
    summarize_video_cohorts,
)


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



def test_video_cohorts_group_publication_month_and_weight_duration():
    result = summarize_video_cohorts([
        {"title": "A", "published_at": "2026-12-02T10:00:00Z", "views": 10,
         "estimated_minutes_watched": 8, "average_view_duration_seconds": 30},
        {"title": "B", "published_at": "2026-12-20T10:00:00Z", "views": 30,
         "estimated_minutes_watched": 20, "average_view_duration_seconds": 60},
        {"title": "C", "published_at": "2026-11-20T10:00:00Z", "views": 5,
         "estimated_minutes_watched": 2, "average_view_duration_seconds": 24},
    ])
    assert result["cohort_count"] == 2
    december = result["cohorts"][1]
    assert december["publication_month"] == "2026-12"
    assert december["video_count"] == 2
    assert december["period_views"] == 40
    assert december["average_period_views_per_video"] == 20
    assert december["weighted_average_view_duration_seconds"] == 52


def test_video_cohorts_skip_missing_publication_dates_and_validate_metrics():
    result = summarize_video_cohorts([
        {"title": "Unknown", "published_at": None, "views": 1,
         "estimated_minutes_watched": 0},
    ])
    assert result["cohorts"] == []
    with pytest.raises(ValueError):
        summarize_video_cohorts([{"published_at": "2026-12-01", "views": -1,
                                 "estimated_minutes_watched": 0}])




def test_video_cohorts_report_runtime_bands_without_claiming_shorts_format():
    result = summarize_video_cohorts([
        {"published_at": "2026-12-01", "views": 10, "estimated_minutes_watched": 5,
         "average_view_duration_seconds": 20, "duration_seconds": 45},
        {"published_at": "2026-12-02", "views": 30, "estimated_minutes_watched": 20,
         "average_view_duration_seconds": 40, "duration_seconds": 120},
        {"published_at": "2026-12-03", "views": 5, "estimated_minutes_watched": 10,
         "average_view_duration_seconds": 90, "duration_seconds": 300},
    ])
    assert [item["duration_band"] for item in result["duration_bands"]] == [
        "under_60_seconds", "60_to_180_seconds", "over_180_seconds"
    ]
    assert result["videos_with_duration"] == 3
    assert "not a Shorts-versus-long-form classification" in result["method_note"]
from youtube_agent.analytics_insights import summarize_weekly_report


def test_weekly_summary_groups_iso_weeks_and_marks_partial_weeks():
    report = {
        "start_date": "2026-12-28", "end_date": "2027-01-05", "truncated": False,
        "column_headers": [
            {"name": "day"}, {"name": "views"},
            {"name": "estimatedMinutesWatched"}, {"name": "averageViewDuration"},
        ],
        "rows": [
            ["2026-12-28", 10, 5, 20],
            ["2026-12-29", 20, 10, 30],
            ["2027-01-04", 30, 15, 40],
            ["2027-01-05", 40, 20, 50],
        ],
    }
    result = summarize_weekly_report(report)
    assert result["weeks_reported"] == 2
    assert result["weeks"][0]["iso_week"] == "2026-W53"
    assert result["weeks"][0]["views"] == 30
    assert result["weeks"][0]["partial_week"] is True
    assert result["weeks"][1]["iso_week"] == "2027-W01"
    assert result["weeks"][1]["views"] == 70
    assert result["weeks"][1]["weighted_average_view_duration_seconds"] == 46
    assert result["weeks"][1]["days_reported"] == 2


def test_weekly_summary_rejects_duplicate_dates():
    report = {
        "column_headers": [
            {"name": "day"}, {"name": "views"}, {"name": "estimatedMinutesWatched"},
        ],
        "rows": [["2026-12-28", 1, 1], ["2026-12-28", 2, 2]],
    }
    import pytest
    with pytest.raises(ValueError, match="duplicate"):
        summarize_weekly_report(report)




def test_content_type_report_uses_official_format_labels():
    from youtube_agent.analytics_insights import summarize_content_type_report

    report = {
        "column_headers": [
            {"name": "creatorContentType"}, {"name": "views"},
            {"name": "estimatedMinutesWatched"},
        ],
        "rows": [["shorts", 12, 3], ["videoOnDemand", 7, 4], ["liveStream", 2, 8]],
    }
    result = summarize_content_type_report(report)
    assert result["format_count"] == 3
    assert result["formats"][0] == {
        "content_type": "SHORTS", "views": 12, "estimated_minutes_watched": 3,
    }
    assert "does not classify individual video IDs" in result["method_note"]


def test_content_type_report_rejects_unknown_type():
    import pytest

    from youtube_agent.analytics_insights import summarize_content_type_report

    report = {
        "column_headers": [
            {"name": "creatorContentType"}, {"name": "views"},
            {"name": "estimatedMinutesWatched"},
        ],
        "rows": [["notAType", 1, 1]],
    }
    with pytest.raises(ValueError, match="unknown format"):
        summarize_content_type_report(report)



def test_channel_analytics_topic_ranking_applies_capped_signal_for_repeated_title_overlap():
    topics = [
        {"title": "Ancient Roman roads", "score": 6.0},
        {"title": "Growing tomatoes indoors", "score": 6.5},
    ]
    videos = [
        {"title": "Ancient Roman roads explained", "views": 200, "estimated_minutes_watched": 100},
        {"title": "How Roman roads changed Europe", "views": 180, "estimated_minutes_watched": 90},
        {"title": "Growing tomatoes indoors", "views": 20, "estimated_minutes_watched": 10},
        {"title": "Best indoor tomato growing tips", "views": 30, "estimated_minutes_watched": 15},
        {"title": "A completely different topic", "views": 100, "estimated_minutes_watched": 40},
    ]
    result = rank_topics_with_channel_analytics(topics, videos)
    roman, tomatoes = result["topics"]
    assert roman["title"] == "Ancient Roman roads"
    assert roman["analytics_adjustment"] > 0
    assert roman["channel_analytics_signal"]["matched_video_count"] == 2
    assert tomatoes["analytics_adjustment"] < 0
    assert result["historical_video_count"] == 5
    assert "does not establish causality" in result["limitations"][-2]


def test_channel_analytics_topic_ranking_does_not_adjust_single_match_or_unmatched_topic():
    result = rank_topics_with_channel_analytics(
        [{"title": "Ancient Roman roads", "score": 7.0}, {"title": "Space elevators", "score": 6.0}],
        [
            {"title": "Ancient Roman roads explained", "views": 100, "estimated_minutes_watched": 50},
            {"title": "Another subject", "views": 100, "estimated_minutes_watched": 50},
        ],
    )
    by_title = {item["title"]: item for item in result["topics"]}
    assert by_title["Ancient Roman roads"]["analytics_adjustment"] == 0
    assert by_title["Space elevators"]["analytics_adjustment"] == 0
    assert by_title["Ancient Roman roads"]["channel_analytics_signal"]["applied"] is False


def test_channel_analytics_topic_ranking_validates_video_metrics_and_scores():
    with pytest.raises(ValueError, match="non-negative integers"):
        rank_topics_with_channel_analytics(
            [{"title": "Topic", "score": 5}],
            [{"title": "Topic", "views": -1, "estimated_minutes_watched": 2}],
        )
    with pytest.raises(ValueError, match="topic score"):
        rank_topics_with_channel_analytics([{"title": "Topic", "score": 11}], [])

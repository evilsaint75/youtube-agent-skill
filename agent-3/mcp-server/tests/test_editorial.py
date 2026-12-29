import pytest

from youtube_agent.editorial import plan_series, score_research_candidates, score_topic


def topic(title="A topic", **overrides):
    values = {
        "title": title,
        "audience_demand": 8,
        "channel_fit": 9,
        "evidence_readiness": 7,
        "production_feasibility": 6,
        "risk": 1,
    }
    values.update(overrides)
    return values


def test_score_is_deterministic_and_explains_weights():
    result = score_topic(topic())
    assert result["score"] == 7.55
    assert result["weights"]["audience_demand"] == 0.30
    assert result["method"] == "weighted_operator_estimates_v1"


@pytest.mark.parametrize("field,value", [
    ("audience_demand", -1),
    ("channel_fit", 11),
    ("evidence_readiness", "high"),
    ("production_feasibility", True),
    ("risk", 12),
    ("audience_demand", float("nan")),
    ("channel_fit", float("inf")),
    ("evidence_readiness", float("-inf")),
    ("production_feasibility", 10**1000),
])
def test_invalid_signal_is_rejected(field, value):
    with pytest.raises(ValueError):
        score_topic(topic(**{field: value}))


def test_series_are_ranked_and_ties_keep_input_order():
    result = plan_series([
        {**topic("First"), "series": "History"},
        {**topic("Second", audience_demand=10), "series": "History"},
        {**topic("Other"), "series": "Science"},
    ])
    history = next(item for item in result["series"] if item["series"] == "History")
    assert [item["title"] for item in history["topics"]] == ["Second", "First"]


def test_series_limit_reports_omitted_topics():
    result = plan_series([
        {**topic(str(i)), "series": "One"} for i in range(3)
    ], max_per_series=2)
    assert len(result["series"][0]["topics"]) == 2
    assert result["series"][0]["omitted_count"] == 1


def test_invalid_series_and_limits_are_rejected():
    with pytest.raises(ValueError, match="series name"):
        plan_series([topic()])
    with pytest.raises(ValueError, match="max_per_series"):
        plan_series([], max_per_series=0)



def test_research_candidates_rank_from_operator_ratings_and_keep_source_provenance():
    candidates = [
        {
            "source_id": "feed-a",
            "title": "Topic A",
            "url": "https://example.org/a",
            "publisher": "Publisher A",
            "published_at": "2026-01-01T00:00:00+00:00",
            "provenance": "provider_retrieved",
        },
        {
            "source_id": "feed-b",
            "title": "Topic B",
            "url": "https://example.org/b",
            "publisher": "Publisher B",
            "provenance": "provider_retrieved",
        },
    ]
    ratings = {
        "feed-a": {
            "audience_demand": 5,
            "channel_fit": 5,
            "evidence_readiness": 5,
            "production_feasibility": 5,
        },
        "feed-b": {
            "audience_demand": 9,
            "channel_fit": 9,
            "evidence_readiness": 8,
            "production_feasibility": 7,
        },
    }
    result = score_research_candidates(candidates, ratings)
    assert [item["title"] for item in result["topics"]] == ["Topic B", "Topic A"]
    assert result["topics"][0]["source"]["source_id"] == "feed-b"
    assert result["method"] == "operator_rated_feed_candidates_v1"
    assert any("operator estimates" in item for item in result["limitations"])


def test_research_candidate_ranking_requires_ratings_and_unique_source_ids():
    candidate = {"source_id": "feed-a", "title": "Topic A", "url": "https://example.org/a"}
    with pytest.raises(ValueError, match="ratings are missing"):
        score_research_candidates([candidate], {})
    with pytest.raises(ValueError, match="unique source_id"):
        score_research_candidates([candidate, candidate], {"feed-a": {
            "audience_demand": 5,
            "channel_fit": 5,
            "evidence_readiness": 5,
            "production_feasibility": 5,
        }})

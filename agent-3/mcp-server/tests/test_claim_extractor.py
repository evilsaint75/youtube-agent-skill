import json

import pytest

from youtube_agent.claim_extractor import (
    ClaimExtractionError,
    build_claim_extraction_prompt,
    parse_claim_candidates,
)


def test_prompt_marks_script_as_untrusted_and_requires_verbatim_claims():
    prompt = build_claim_extraction_prompt("The bridge opened in 1920.")
    assert "character-for-character" in prompt
    assert "untrusted content" in prompt
    assert "The bridge opened in 1920." in prompt


@pytest.mark.parametrize("script", ["", "  ", None])
def test_prompt_rejects_empty_script(script):
    with pytest.raises(ClaimExtractionError):
        build_claim_extraction_prompt(script)


def test_parser_accepts_only_exact_script_claims_and_never_verifies_them():
    script = "The bridge opened in 1920. It spans 500 metres."
    response = json.dumps({"claims": [
        {"claim_text": "The bridge opened in 1920.", "category": "history"},
        {"claim_text": "The bridge is the oldest in Europe.", "category": "history"},
        {"claim_text": "It spans 500 metres.", "category": "engineering"},
        {"claim_text": "The bridge opened in 1920.", "category": "history"},
    ]})
    result = parse_claim_candidates(response, script)
    assert result["candidate_count"] == 2
    assert result["rejected_model_items"] == 1
    assert result["automatically_saved"] is False
    assert result["verified"] is False
    assert all(item["assessment"] == "unverified" for item in result["candidates"])
    assert all(item["human_review_required"] for item in result["candidates"])


@pytest.mark.parametrize("response", [
    "not json",
    "[]",
    '{"claims":"not an array"}',
    '{"claims":[],"verified":true}',
])
def test_parser_fails_closed_on_invalid_model_output(response):
    with pytest.raises(ClaimExtractionError):
        parse_claim_candidates(response, "A factual statement.")


def test_parser_rejects_non_verbatim_items_and_invalid_categories():
    response = json.dumps({"claims": [
        {"claim_text": "Paraphrased version.", "category": "history"},
        {"claim_text": "The city has 2 million people.", "category": ""},
        {"claim_text": "A factual statement.", "category": "general", "extra": "bad"},
    ]})
    result = parse_claim_candidates(response, "A factual statement.")
    assert result["candidate_count"] == 0
    assert result["rejected_model_items"] == 3

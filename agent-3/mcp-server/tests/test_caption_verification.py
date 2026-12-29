from __future__ import annotations

import pytest

from youtube_agent.caption_verification import (
    CaptionVerificationError,
    verify_caption_transcript,
)


def _write_srt(path, text: str):
    path.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\n" + text + "\n",
        encoding="utf-8",
    )
    return path


def test_exact_transcript_passes_with_zero_word_error_rate(tmp_path):
    subtitles = _write_srt(tmp_path / "captions.srt", "A local creator makes videos.")
    result = verify_caption_transcript("A local creator makes videos.", subtitles)
    assert result["passed"] is True
    assert result["word_error_rate"] == 0.0
    assert result["edit_distance"] == 0
    assert result["semantic_verification"] is False
    assert result["operator_review_required"] is True


def test_small_transcription_difference_is_reported_and_can_pass(tmp_path):
    subtitles = _write_srt(tmp_path / "captions.srt", "A local creator makes clips.")
    result = verify_caption_transcript(
        "A local creator makes videos.", subtitles, max_word_error_rate=0.25
    )
    assert result["passed"] is True
    assert result["word_error_rate"] == 0.2
    assert result["edit_distance"] == 1


def test_large_transcription_difference_fails_threshold(tmp_path):
    subtitles = _write_srt(tmp_path / "captions.srt", "Different words entirely.")
    result = verify_caption_transcript(
        "A local creator makes videos.", subtitles, max_word_error_rate=0.2
    )
    assert result["passed"] is False
    assert result["word_error_rate"] > 0.2


@pytest.mark.parametrize("threshold", [-0.1, 1.1, True, "0.2"])
def test_invalid_threshold_is_rejected(tmp_path, threshold):
    subtitles = _write_srt(tmp_path / "captions.srt", "hello world")
    with pytest.raises(CaptionVerificationError, match="between 0 and 1"):
        verify_caption_transcript("hello world", subtitles, max_word_error_rate=threshold)


def test_empty_reference_or_caption_is_rejected(tmp_path):
    subtitles = _write_srt(tmp_path / "captions.srt", "...")
    with pytest.raises(CaptionVerificationError, match="reference contains no words"):
        verify_caption_transcript("...", subtitles)
    subtitles = _write_srt(tmp_path / "captions.srt", "...")
    with pytest.raises(CaptionVerificationError, match="Subtitle transcript contains no words"):
        verify_caption_transcript("hello world", subtitles)


def test_malformed_srt_is_rejected(tmp_path):
    subtitles = tmp_path / "captions.srt"
    subtitles.write_text("1\nnot a timestamp\nhello", encoding="utf-8")
    with pytest.raises(CaptionVerificationError, match="invalid timing line"):
        verify_caption_transcript("hello", subtitles)


def test_transcript_comparison_is_case_and_punctuation_insensitive(tmp_path):
    subtitles = _write_srt(tmp_path / "captions.srt", "HELLO, creator! It's local.")
    result = verify_caption_transcript("Hello creator, it's local.", subtitles)
    assert result["passed"] is True
    assert result["word_error_rate"] == 0.0

from pathlib import Path

import pytest

from youtube_agent.publishing_assets import generate_chapters


def test_generate_chapters_from_srt_writes_youtube_timestamps(tmp_path: Path):
    source = tmp_path / "captions.srt"
    output = tmp_path / "chapters.txt"
    source.write_text(
        "1\n00:00:02,000 --> 00:00:04,000\nWelcome to the story\n\n"
        "2\n00:00:35,000 --> 00:00:38,000\nThe first discovery\n\n"
        "3\n00:01:10,000 --> 00:01:12,000\nWhat happened next\n",
        encoding="utf-8",
    )
    result = generate_chapters(source, output, min_interval_seconds=30)
    assert result["chapter_count"] == 3
    assert output.read_text(encoding="utf-8").splitlines() == [
        "00:00:00 Welcome to the story",
        "00:00:35 The first discovery",
        "00:01:10 What happened next",
    ]


def test_generate_chapters_rejects_missing_or_invalid_srt(tmp_path: Path):
    with pytest.raises(ValueError, match="not found"):
        generate_chapters(tmp_path / "missing.srt", tmp_path / "out.txt")
    source = tmp_path / "empty.srt"
    source.write_text("no subtitle cues", encoding="utf-8")
    with pytest.raises(ValueError, match="No readable"):
        generate_chapters(source, tmp_path / "out.txt")


def test_generate_chapters_rejects_too_short_interval(tmp_path: Path):
    source = tmp_path / "captions.srt"
    source.write_text("1\n00:00:00,000 --> 00:00:02,000\nIntro\n", encoding="utf-8")
    with pytest.raises(ValueError, match="at least 10"):
        generate_chapters(source, tmp_path / "out.txt", min_interval_seconds=5)

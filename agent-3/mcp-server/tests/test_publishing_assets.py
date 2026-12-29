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


def test_compose_thumbnail_uses_local_ffmpeg_and_cleans_text_files(
    tmp_path: Path, monkeypatch
):
    from types import SimpleNamespace

    from youtube_agent import publishing_assets

    source = tmp_path / "frame.jpg"
    source.write_bytes(b"image")
    output = tmp_path / "thumbnail.jpg"
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        output.write_bytes(b"jpeg")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(publishing_assets, "find_media_binary", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(publishing_assets.subprocess, "run", fake_run)
    result = publishing_assets.compose_thumbnail(
        source, output, "THE BIG REVEAL", kicker="EXPLAINED",
    )

    assert result["composed"] is True
    assert result["draft_only"] is True
    assert result["width"] == 1280 and result["height"] == 720
    command = calls[0]
    assert "-vf" in command
    filters = command[command.index("-vf") + 1]
    assert "drawtext=textfile=" in filters
    assert "fontsize=76" in filters
    assert output.read_bytes() == b"jpeg"
    assert not list(tmp_path.glob(".*.title.txt"))
    assert not list(tmp_path.glob(".*.kicker.txt"))


def test_compose_thumbnail_rejects_invalid_title_and_missing_font(tmp_path: Path):
    from youtube_agent.publishing_assets import compose_thumbnail

    source = tmp_path / "frame.jpg"
    source.write_bytes(b"image")
    with pytest.raises(ValueError, match="title"):
        compose_thumbnail(source, tmp_path / "out.jpg", " ")
    with pytest.raises(ValueError, match="Font file not found"):
        compose_thumbnail(
            source, tmp_path / "out.jpg", "A title", font_path=tmp_path / "missing.ttf"
        )


def test_compose_thumbnail_rejects_same_path_and_non_jpeg_output(tmp_path: Path):
    from youtube_agent.publishing_assets import compose_thumbnail

    source = tmp_path / "frame.jpg"
    source.write_bytes(b"image")
    with pytest.raises(ValueError, match="different files"):
        compose_thumbnail(source, source, "A title")
    with pytest.raises(ValueError, match="\\.jpg or \\.jpeg"):
        compose_thumbnail(source, tmp_path / "out.png", "A title")


def test_compose_thumbnail_wraps_long_title_before_rendering(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace

    from youtube_agent import publishing_assets

    source = tmp_path / "frame.jpg"
    source.write_bytes(b"image")
    output = tmp_path / "thumbnail.jpg"
    captured = []

    def fake_run(command, **kwargs):
        title_file = tmp_path / ".thumbnail.title.txt"
        captured.append(title_file.read_text(encoding="utf-8"))
        output.write_bytes(b"jpeg")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(publishing_assets, "find_media_binary", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(publishing_assets.subprocess, "run", fake_run)
    publishing_assets.compose_thumbnail(
        source, output, "A very long thumbnail title that should wrap onto multiple lines"
    )
    assert len(captured[0].splitlines()) > 1
    assert all(len(line) <= 24 for line in captured[0].splitlines())

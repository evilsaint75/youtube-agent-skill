import json
import subprocess

import pytest

import youtube_agent.local_media as media
from youtube_agent.local_media import (
    LocalMediaError,
    _parse_audio_metrics,
    inspect_subtitle_timing,
    transcribe_audio,
)


def test_transcription_fails_closed_when_engine_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(media, "find_whisper_binary", lambda: None)
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"audio")
    model = tmp_path / "model.bin"
    model.write_bytes(b"model")
    with pytest.raises(LocalMediaError, match="not installed"):
        transcribe_audio(str(audio), str(tmp_path / "out.srt"), str(model))

def test_transcription_rejects_missing_local_model(monkeypatch, tmp_path):
    monkeypatch.setattr("youtube_agent.local_media.shutil.which", lambda _: "/usr/bin/whisper-cli")
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"audio")
    with pytest.raises(LocalMediaError, match="already exist locally"):
        transcribe_audio(str(audio), str(tmp_path / "out.srt"), str(tmp_path / "missing.bin"))


def test_windows_default_whisper_model_path_uses_local_app_data(monkeypatch, tmp_path):
    monkeypatch.setattr(media.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    expected = tmp_path / "YouTubeAgent3" / "models" / "ggml-base.en.bin"
    assert media.default_whisper_model_path() == expected


def test_windows_whisper_binary_prefers_local_agent_install(monkeypatch, tmp_path):
    monkeypatch.setattr(media.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    binary = tmp_path / "YouTubeAgent3" / "whisper" / "whisper-cli.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"local-test-binary")
    monkeypatch.setattr(media.shutil, "which", lambda _: None)
    assert media.find_whisper_binary() == str(binary)


def test_audio_metrics_parse_ffmpeg_astats_and_ebur128_output():
    metrics = _parse_audio_metrics(
        "[Parsed_astats] Peak level dB: -2.1\n"
        "[Parsed_ebur128] I: -16.0 LUFS\n"
        "[Parsed_ebur128] LRA: 3.4 LU\n"
        "[Parsed_ebur128] Peak: -1.8 dBTP\n"
        "[Parsed_astats] Number of samples clipped: 0\n"
    )
    assert metrics == {
        "clipped_samples": 0,
        "sample_peak_dbfs": -2.1,
        "integrated_loudness_lufs": -16.0,
        "true_peak_dbtp": -1.8,
        "loudness_range_lu": 3.4,
    }


def test_audio_metrics_support_ebur128_sample_peak_output():
    metrics = _parse_audio_metrics(
        "Peak level dB: -12.0\nI: -16.0 LUFS\nLRA: 0.0 LU\nPeak: -12.0 dBFS"
    )
    assert metrics["integrated_loudness_lufs"] == -16.0
    assert metrics["sample_peak_dbfs"] == -12.0
    assert metrics["true_peak_dbtp"] is None


def test_subtitle_timing_accepts_ordered_non_overlapping_cues(tmp_path):
    srt = tmp_path / "captions.srt"
    srt.write_text(
        "1\n00:00:00,500 --> 00:00:01,500\nFirst caption\n\n"
        "2\n00:00:02,000 --> 00:00:03,000\nSecond caption\n",
        encoding="utf-8",
    )
    result = inspect_subtitle_timing(str(srt), 5.0)
    assert result["passed"] is True
    assert result["cue_count"] == 2
    assert result["issues"] == []


def test_subtitle_timing_flags_overlaps_and_video_overrun(tmp_path):
    srt = tmp_path / "captions.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nFirst caption\n\n"
        "2\n00:00:01,500 --> 00:00:04,000\nSecond caption\n",
        encoding="utf-8",
    )
    result = inspect_subtitle_timing(str(srt), 3.0)
    assert result["passed"] is False
    assert any("overlap" in issue for issue in result["issues"])
    assert any("ends after the video duration" in issue for issue in result["issues"])


def test_subtitle_timing_rejects_malformed_and_zero_length_cues(tmp_path):
    srt = tmp_path / "captions.srt"
    srt.write_text(
        "1\n00:00:01,000 --> 00:00:01,000\nZero length\n\n"
        "2\nnot-a-timecode\nMalformed\n",
        encoding="utf-8",
    )
    result = inspect_subtitle_timing(str(srt), 5.0)
    assert result["passed"] is False
    assert any("ends at or before" in issue for issue in result["issues"])
    assert any("invalid or missing timing line" in issue for issue in result["issues"])
    assert any("no valid cues" in issue for issue in result["issues"])


def test_subtitle_timing_rejects_empty_file(tmp_path):
    srt = tmp_path / "empty.srt"
    srt.write_text("", encoding="utf-8")
    result = inspect_subtitle_timing(str(srt), 5.0)
    assert result["passed"] is False
    assert result["cue_count"] == 0



def test_video_quality_flags_clipping_and_loudness_out_of_range(monkeypatch, tmp_path):
    video = tmp_path / "render.mp4"
    video.write_bytes(b"fixture")
    probe_data = {
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080},
            {"codec_type": "audio", "codec_name": "aac"},
        ],
        "format": {"duration": "8.0"},
    }
    results = [
        subprocess.CompletedProcess([], 0, json.dumps(probe_data), ""),
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess(
            [], 0, "", "Number of samples clipped: 7\nPeak level dB: 0.0\n"
            "I: -10.0 LUFS\nPeak: 0.0 dBFS"
        ),
    ]
    monkeypatch.setattr(media, "find_media_binary", lambda name: name)
    monkeypatch.setattr(media, "_run", lambda *args, **kwargs: results.pop(0))
    report = media.inspect_video(str(video))
    assert report["passed"] is False
    assert any("clipping detected" in issue for issue in report["issues"])
    assert any("outside target" in issue for issue in report["issues"])
    assert any("peak" in issue.lower() and "ceiling" in issue for issue in report["issues"])
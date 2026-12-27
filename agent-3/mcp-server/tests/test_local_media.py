import pytest

import youtube_agent.local_media as media
from youtube_agent.local_media import LocalMediaError, transcribe_audio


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

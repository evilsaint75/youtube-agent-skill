import pytest

from youtube_agent.local_media import LocalMediaError, transcribe_audio


def test_transcription_fails_closed_when_engine_missing(monkeypatch, tmp_path):
    monkeypatch.setattr("youtube_agent.local_media.shutil.which", lambda _: None)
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

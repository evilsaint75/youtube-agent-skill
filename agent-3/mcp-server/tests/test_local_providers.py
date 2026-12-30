import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from youtube_agent import local_providers as providers


def test_ollama_provider_uses_fixed_local_endpoint(monkeypatch):
    seen = {}

    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps(self.body).encode()

    def fake_urlopen(request, timeout):
        seen.setdefault("urls", []).append(request.full_url)
        if request.full_url.endswith("/api/tags"):
            return Response({"models": [{"name": "qwen3.5:9b-q4_K_M"}]})
        seen["payload"] = json.loads(request.data.decode())
        return Response({"message": {"content": "A local draft"}})

    monkeypatch.setattr(providers, "urlopen", fake_urlopen)
    result = providers.OllamaLocalTextProvider("qwen3.5:9b-q4_K_M").generate("Write a hook")
    assert result == "A local draft"
    assert seen["urls"] == [
        "http://127.0.0.1:11434/api/tags",
        "http://127.0.0.1:11434/api/chat",
    ]
    assert seen["payload"]["model"] == "qwen3.5:9b-q4_K_M"
    assert seen["payload"]["stream"] is False
    assert seen["payload"]["think"] is False
    assert seen["payload"]["options"]["num_predict"] == 1200
    assert seen["payload"]["options"]["num_ctx"] == 32768


def test_ollama_refuses_models_not_installed_locally(monkeypatch):
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps({"models": []}).encode()

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        return Response()

    monkeypatch.setattr(providers, "urlopen", fake_urlopen)
    with pytest.raises(providers.LocalProviderError, match="not installed locally"):
        providers.OllamaLocalTextProvider("qwen-cloud:latest").generate("Write a hook")
    assert calls == ["http://127.0.0.1:11434/api/tags"]


def test_ollama_model_name_rejects_invalid_values():
    with pytest.raises(ValueError):
        providers.OllamaLocalTextProvider("https://example.com/model")


def test_ollama_generation_rejects_empty_prompt():
    with pytest.raises(ValueError):
        providers.OllamaLocalTextProvider().generate(" ")


def test_local_status_reports_zero_cost_and_no_paid_fallback(monkeypatch):
    monkeypatch.setattr(
        providers, "_ollama_request",
        lambda *args, **kwargs: {"models": [{"name": "qwen3.5:9b-q4_K_M"}]},
    )
    monkeypatch.setattr(
        providers.shutil, "which",
        lambda name: f"/usr/bin/{name}" if name in {"say", "ffmpeg", "ffprobe"} else None,
    )
    status = providers.local_stack_status().to_dict()
    assert status["incremental_cost"] == 0
    assert status["paid_fallback"] is False
    assert status["hosted_provider_calls"] is False
    assert status["ollama_models"] == ["qwen3.5:9b-q4_K_M"]
    assert status["tts_provider"] == "macos-say"


def test_macos_say_narrator_creates_wav_with_local_tools(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        output = Path(args[args.index("-o") + 1]) if args[0] == "/usr/bin/say" else Path(args[-1])
        output.write_bytes(b"RIFF-local-audio")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(providers.subprocess, "run", fake_run)
    result = providers.MacSayNarrator("/usr/bin/say", "/usr/bin/ffmpeg").synthesize(
        "Hello from the built-in Mac voice.", tmp_path / "voice.wav"
    )
    assert result["provider"] == "macos-say-local"
    assert result["incremental_cost"] == 0
    assert calls[0][1:4] == ["-v", "Daniel", "-r"]
    assert calls[1][0] == "/usr/bin/ffmpeg"


def test_espeak_narrator_writes_local_wav(monkeypatch, tmp_path):
    output = tmp_path / "voice.wav"

    def fake_run(args, **kwargs):
        Path(args[args.index("-w") + 1]).write_bytes(b"RIFFfake")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(providers.subprocess, "run", fake_run)
    result = providers.EspeakNarrator("/usr/bin/espeak-ng").synthesize(
        "Hello from a local voice.", output
    )
    assert output.exists()
    assert result["incremental_cost"] == 0
    assert result["provider"] == "espeak-ng-local"


def test_espeak_narrator_rejects_invalid_speed(tmp_path):
    with pytest.raises(ValueError):
        providers.EspeakNarrator("/usr/bin/espeak-ng").synthesize(
            "Hello", tmp_path / "voice.wav", speed=20
        )


def test_script_draft_requires_source_notes_or_flags_facts(monkeypatch):
    provider = providers.OllamaLocalTextProvider()
    seen = {}

    def fake_generate(prompt, **kwargs):
        seen["prompt"] = prompt
        seen["kwargs"] = kwargs
        return "Draft script"

    monkeypatch.setattr(provider, "generate", fake_generate)
    result = provider.draft_video_script(
        topic="Suspension bridges", audience="general viewers", target_minutes=1
    )
    assert result == "Draft script"
    assert "NO SOURCE NOTES PROVIDED" in seen["prompt"]
    assert "Mark every factual statement" in seen["prompt"]
    assert seen["kwargs"]["max_tokens"] == 512

    provider.draft_video_script(
        topic="Suspension bridges", audience="general viewers",
        source_notes="The supplied report describes cable tension and tower loads."
    )
    assert "supplied report describes cable tension" in seen["prompt"]


def test_windows_speech_narrator_uses_builtin_powershell_speech(monkeypatch, tmp_path):
    output = tmp_path / "windows-voice.wav"
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        seen["script"] = Path(args[args.index("-File") + 1]).read_text(encoding="utf-8")
        Path(args[args.index("-OutputPath") + 1]).write_bytes(b"RIFF-local-windows-audio")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(providers.subprocess, "run", fake_run)
    result = providers.WindowsSpeechNarrator("powershell.exe").synthesize(
        "Hello from Windows speech.", output, voice="Microsoft Hazel Desktop", speed=175
    )
    assert output.is_file()
    assert result["provider"] == "windows-speech-local"
    assert result["incremental_cost"] == 0
    assert "Add-Type -AssemblyName System.Speech" in seen["script"]
    assert seen["args"][0] == "powershell.exe"
    assert seen["args"][seen["args"].index("-Voice") + 1] == "Microsoft Hazel Desktop"


def test_windows_speech_narrator_rejects_invalid_speed(tmp_path):
    with pytest.raises(ValueError):
        providers.WindowsSpeechNarrator("powershell.exe").synthesize(
            "Hello", tmp_path / "voice.wav", speed=20
        )


def test_local_stack_status_detects_windows_builtin_speech(monkeypatch):
    monkeypatch.setattr(providers.sys, "platform", "win32")
    available = {
        "powershell.exe": "C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
        "ffmpeg": "C:/tools/ffmpeg.exe",
        "ffprobe": "C:/tools/ffprobe.exe",
    }
    monkeypatch.setattr(providers.shutil, "which", lambda name: available.get(name))
    monkeypatch.setattr(providers, "_ollama_request", lambda *args, **kwargs: {})
    status = providers.local_stack_status().to_dict()
    assert status["tts_available"] is True
    assert status["tts_provider"] == "windows-speech-local"
    assert status["incremental_cost"] == 0


def test_local_narrator_selects_windows_builtin_voice(monkeypatch):
    monkeypatch.setattr(providers.sys, "platform", "win32")
    monkeypatch.setattr(
        providers.shutil, "which",
        lambda name: "C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
        if name in {"powershell.exe", "powershell"} else None,
    )
    narrator = providers.LocalNarrator()
    assert narrator.provider_kind == "windows"
    assert isinstance(narrator.provider, providers.WindowsSpeechNarrator)

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from youtube_agent import local_providers as providers


def test_ollama_provider_uses_fixed_local_endpoint(monkeypatch):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps({"message": {"content": "A local draft"}}).encode()

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["payload"] = json.loads(request.data.decode())
        return Response()

    monkeypatch.setattr(providers, "urlopen", fake_urlopen)
    result = providers.OllamaLocalTextProvider("qwen3.5:4b").generate("Write a hook")
    assert result == "A local draft"
    assert seen["url"] == "http://127.0.0.1:11434/api/chat"
    assert seen["payload"]["model"] == "qwen3.5:4b"
    assert seen["payload"]["stream"] is False


def test_ollama_model_name_rejects_invalid_values():
    with pytest.raises(ValueError):
        providers.OllamaLocalTextProvider("https://example.com/model")


def test_ollama_generation_rejects_empty_prompt():
    with pytest.raises(ValueError):
        providers.OllamaLocalTextProvider().generate(" ")


def test_local_status_reports_zero_cost_and_no_paid_fallback(monkeypatch):
    monkeypatch.setattr(
        providers, "_ollama_request",
        lambda *args, **kwargs: {"models": [{"name": "qwen3.5:4b"}]},
    )
    monkeypatch.setattr(providers.shutil, "which", lambda name: f"/usr/bin/{name}")
    status = providers.local_stack_status().to_dict()
    assert status["incremental_cost"] == 0
    assert status["paid_fallback"] is False
    assert status["hosted_provider_calls"] is False
    assert status["ollama_models"] == ["qwen3.5:4b"]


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

"""Zero-cost local AI providers: Ollama, Windows/macOS Speech and eSpeak NG.

No hosted APIs, credentials, telemetry, paid credits or remote fallback are used.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_MODEL = "qwen3.5:9b-q4_K_M"
MAX_SCRIPT_CHARS = 50_000
MAX_NARRATION_CHARS = 30_000


class LocalProviderError(RuntimeError):
    """A local provider is unavailable or failed."""


@dataclass(frozen=True)
class LocalStackStatus:
    ollama_available: bool
    ollama_models: tuple[str, ...]
    tts_available: bool
    tts_binary: str | None
    tts_provider: str | None
    ffmpeg_available: bool
    ffprobe_available: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "local_only",
            "incremental_cost": 0,
            "ollama_available": self.ollama_available,
            "ollama_models": list(self.ollama_models),
            "tts_available": self.tts_available,
            "tts_binary": self.tts_binary,
            "tts_provider": self.tts_provider,
            "ffmpeg_available": self.ffmpeg_available,
            "ffprobe_available": self.ffprobe_available,
            "paid_fallback": False,
            "hosted_provider_calls": False,
        }


def _ollama_request(path: str, payload: dict[str, Any] | None = None,
                    timeout: int = 120) -> dict[str, Any]:
    """Call only the fixed loopback Ollama endpoint; never a remote host."""
    url = f"{OLLAMA_BASE_URL}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        # URL is derived only from the fixed loopback OLLAMA_BASE_URL.
        with urlopen(request, timeout=timeout) as response:  # nosec B310
            result = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise LocalProviderError(f"Local Ollama request failed: {exc}") from exc
    if not isinstance(result, dict):
        raise LocalProviderError("Local Ollama returned an unexpected response.")
    return result


def local_stack_status() -> LocalStackStatus:
    """Inspect local-only tools without starting services or downloading models."""
    ollama_available = False
    models: tuple[str, ...] = ()
    try:
        result = _ollama_request("/api/tags", timeout=2)
        entries = result.get("models", [])
        if isinstance(entries, list):
            models = tuple(
                item["name"] for item in entries
                if isinstance(item, dict) and isinstance(item.get("name"), str)
            )
        ollama_available = True
    except LocalProviderError:
        pass
    say = shutil.which("say")
    ffmpeg = shutil.which("ffmpeg")
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if say and ffmpeg:
        tts_binary, tts_provider = say, "macos-say"
    elif sys.platform == "win32" and powershell:
        tts_binary, tts_provider = powershell, "windows-speech-local"
    elif espeak:
        tts_binary, tts_provider = espeak, "espeak-ng-local"
    else:
        tts_binary, tts_provider = None, None
    return LocalStackStatus(
        ollama_available=ollama_available,
        ollama_models=models,
        tts_available=tts_binary is not None,
        tts_binary=tts_binary,
        tts_provider=tts_provider,
        ffmpeg_available=bool(ffmpeg),
        ffprobe_available=bool(shutil.which("ffprobe")),
    )


class OllamaLocalTextProvider:
    """Text generation through a locally running Ollama server."""

    def __init__(self, model: str = DEFAULT_LOCAL_MODEL) -> None:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", model):
            raise ValueError("Invalid local model name.")
        self.model = model

    def generate(self, prompt: str, *, system: str | None = None,
                 timeout: int = 240, max_tokens: int = 1200) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        if len(prompt) > MAX_SCRIPT_CHARS:
            raise ValueError(f"prompt exceeds {MAX_SCRIPT_CHARS} characters.")
        if not 64 <= max_tokens <= 8192:
            raise ValueError("max_tokens must be between 64 and 8192.")
        installed = _ollama_request("/api/tags", timeout=2).get("models", [])
        installed_names = {
            item.get("name") for item in installed if isinstance(item, dict)
        } if isinstance(installed, list) else set()
        if self.model not in installed_names:
            raise LocalProviderError(
                f"Model {self.model!r} is not installed locally; automatic downloads "
                "and cloud models are disabled."
            )
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        result = _ollama_request(
            "/api/chat",
            {
                "model": self.model,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"num_predict": max_tokens, "num_ctx": 32768},
            },
            timeout=timeout,
        )
        message = result.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LocalProviderError("Local model returned no text.")
        return content.strip()

    def draft_video_script(self, *, topic: str, audience: str,
                           source_notes: str = "",
                           target_minutes: int = 5,
                           style: str = "documentary") -> str:
        """Draft a cautious script; source notes are evidence input, not verified truth."""
        if not topic.strip() or not audience.strip():
            raise ValueError("topic and audience are required.")
        if not isinstance(source_notes, str):
            raise TypeError("source_notes must be a string.")
        if len(source_notes) > 20_000:
            raise ValueError("source_notes must not exceed 20,000 characters.")
        if not 1 <= target_minutes <= 60:
            raise ValueError("target_minutes must be between 1 and 60.")
        if not style.strip() or len(style) > 80:
            raise ValueError("style must be 1-80 characters.")
        evidence = source_notes.strip() or (
            "NO SOURCE NOTES PROVIDED. Use cautious general framing only. Do not name "
            "specific bridges, places, people, dates, measurements, statistics or quotes. "
            "Mark every factual claim [VERIFY]. Use generic visual suggestions."
        )
        prompt = (
            f"Create a {target_minutes}-minute YouTube video script about: {topic}\n"
            f"Intended audience: {audience}\nStyle: {style}\n\n"
            f"Source notes supplied by the operator (not independently verified):\n{evidence}\n\n"
            "Return these sections: working title, one-sentence promise, opening hook, "
            "narration with clear scene breaks, generic visual suggestions for each scene, "
            "closing and a checklist of factual claims needing source verification. Use "
            "only supplied source notes for specific facts. Do not invent citations, URLs, "
            "quotations, measurements, dates, statistics, named examples or evidence. "
            "Mark every factual statement not directly supported by supplied notes [VERIFY]. "
            "Never compare or substitute different types of structures. Keep narration "
            "natural when spoken aloud."
        )
        return self.generate(
            prompt,
            system=(
                "You are a cautious YouTube scriptwriter. You have not researched or "
                "verified anything. Never fill gaps with plausible-sounding details. If "
                "source notes are absent, avoid named real-world examples and exact figures; "
                "flag factual statements for review. Do not invent evidence."
            ),
            max_tokens=min(4096, max(512, target_minutes * 350)),
        )


class MacSayNarrator:
    """Higher-quality offline speech using the macOS built-in Speech synthesizer."""

    def __init__(self, binary: str | None = None, ffmpeg: str | None = None) -> None:
        self.binary = binary or shutil.which("say")
        self.ffmpeg = ffmpeg or shutil.which("ffmpeg")
        if not self.binary or not self.ffmpeg:
            raise LocalProviderError("macOS say and FFmpeg are required for this narrator.")

    def synthesize(self, text: str, output_path: str | Path, *,
                   voice: str = "Daniel", speed: int = 175) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Narration text must not be empty.")
        if len(text) > MAX_NARRATION_CHARS:
            raise ValueError(f"Narration exceeds {MAX_NARRATION_CHARS} characters.")
        if not re.fullmatch(r"[A-Za-z0-9 _-]{1,40}", voice):
            raise ValueError("Invalid macOS voice identifier.")
        if not 80 <= speed <= 450:
            raise ValueError("speed must be between 80 and 450.")
        output = Path(output_path).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="agent3-say-") as temp_dir:
            temp = Path(temp_dir)
            source_text = temp / "narration.txt"
            source_audio = temp / "narration.aiff"
            source_text.write_text(text, encoding="utf-8")
            say_result = subprocess.run(
                [self.binary, "-v", voice, "-r", str(speed), "-f",
                 str(source_text), "-o", str(source_audio)],
                capture_output=True, text=True, check=False,
            )
            if say_result.returncode != 0 or not source_audio.is_file():
                raise LocalProviderError(f"macOS Speech failed: {say_result.stderr[-1000:]}")
            convert = subprocess.run(
                [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                 "-i", str(source_audio), "-ar", "48000", "-ac", "2", str(output)],
                capture_output=True, text=True, check=False,
            )
            if convert.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
                raise LocalProviderError(f"Audio conversion failed: {convert.stderr[-1000:]}")
        return {
            "output": str(output),
            "format": "wav",
            "provider": "macos-say-local",
            "voice": voice,
            "incremental_cost": 0,
            "characters": len(text),
        }




class WindowsSpeechNarrator:
    """Offline text-to-speech using Windows' built-in System.Speech synthesizer."""

    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary or shutil.which("powershell.exe") or shutil.which("powershell")
        if not self.binary:
            raise LocalProviderError("Windows PowerShell is required for built-in Windows speech.")

    def synthesize(
        self,
        text: str,
        output_path: str | Path,
        *,
        voice: str = "auto",
        speed: int = 175,
    ) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Narration text must not be empty.")
        if len(text) > MAX_NARRATION_CHARS:
            raise ValueError(f"Narration exceeds {MAX_NARRATION_CHARS} characters.")
        if not isinstance(voice, str) or not re.fullmatch(r"[A-Za-z0-9 _.-]{1,80}", voice):
            raise ValueError("Invalid Windows voice identifier.")
        if not 80 <= speed <= 450:
            raise ValueError("speed must be between 80 and 450 words per minute.")

        output = Path(output_path).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        rate = max(-10, min(10, round((speed - 175) / 27.5)))
        script_source = r"""param(
    [string]$TextPath,
    [string]$OutputPath,
    [string]$Voice,
    [int]$Rate
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    if ($Voice -ne "auto") {
        $synth.SelectVoice($Voice)
    }
    $synth.Rate = $Rate
    $synth.SetOutputToWaveFile($OutputPath)
    $content = [System.IO.File]::ReadAllText($TextPath, [System.Text.Encoding]::UTF8)
    $synth.Speak($content)
}
finally {
    $synth.Dispose()
}
"""
        with tempfile.TemporaryDirectory(prefix="agent3-windows-speech-") as temp_dir:
            temp = Path(temp_dir)
            source_text = temp / "narration.txt"
            script = temp / "synthesize.ps1"
            source_text.write_text(text, encoding="utf-8-sig")
            script.write_text(script_source, encoding="utf-8")
            try:
                result = subprocess.run(
                    [
                        self.binary, "-NoProfile", "-NonInteractive",
                        "-ExecutionPolicy", "Bypass", "-File", str(script),
                        "-TextPath", str(source_text), "-OutputPath", str(output),
                        "-Voice", voice, "-Rate", str(rate),
                    ],
                    capture_output=True, text=True, check=False, timeout=300,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise LocalProviderError(f"Windows Speech failed: {exc}") from exc
            if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
                detail = result.stderr[-1000:] or result.stdout[-1000:]
                raise LocalProviderError(f"Windows Speech failed: {detail}")

        return {
            "output": str(output), "format": "wav",
            "provider": "windows-speech-local", "voice": voice, "speed": speed,
            "incremental_cost": 0, "characters": len(text),
        }


class EspeakNarrator:
    """Offline text-to-speech using the locally installed eSpeak NG executable."""

    def __init__(self, binary: str | None = None) -> None:
        self.binary = binary or shutil.which("espeak-ng") or shutil.which("espeak")
        if not self.binary:
            raise LocalProviderError("eSpeak NG is not installed or not on PATH.")

    def synthesize(self, text: str, output_path: str | Path, *,
                   voice: str = "en-gb", speed: int = 155) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Narration text must not be empty.")
        if len(text) > MAX_NARRATION_CHARS:
            raise ValueError(f"Narration exceeds {MAX_NARRATION_CHARS} characters.")
        if not re.fullmatch(r"[A-Za-z0-9+_-]{1,32}", voice):
            raise ValueError("Invalid eSpeak voice identifier.")
        if not 80 <= speed <= 450:
            raise ValueError("speed must be between 80 and 450 words per minute.")
        output = Path(output_path).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [self.binary, "-v", voice, "-s", str(speed), "-w", str(output), text],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise LocalProviderError(f"eSpeak NG failed: {result.stderr[-1000:]}")
        if not output.is_file() or output.stat().st_size == 0:
            raise LocalProviderError("eSpeak NG did not create an audio file.")
        return {
            "output": str(output),
            "format": "wav",
            "provider": "espeak-ng-local",
            "incremental_cost": 0,
            "characters": len(text),
        }


class LocalNarrator:
    """Select the platform's built-in offline voice, with eSpeak NG as fallback."""

    def __init__(self) -> None:
        if shutil.which("say") and shutil.which("ffmpeg"):
            self.provider = MacSayNarrator()
            self.provider_kind = "macos"
        elif sys.platform == "win32" and (
            shutil.which("powershell.exe") or shutil.which("powershell")
        ):
            self.provider = WindowsSpeechNarrator()
            self.provider_kind = "windows"
        else:
            self.provider = EspeakNarrator()
            self.provider_kind = "espeak"

    def synthesize(
        self,
        text: str,
        output_path: str | Path,
        *,
        voice: str = "auto",
        speed: int = 175,
    ) -> dict[str, Any]:
        if self.provider_kind == "macos":
            return self.provider.synthesize(
                text, output_path, voice="Daniel" if voice == "auto" else voice, speed=speed
            )
        if self.provider_kind == "windows":
            return self.provider.synthesize(text, output_path, voice=voice, speed=speed)
        return self.provider.synthesize(
            text, output_path, voice="en-gb" if voice == "auto" else voice, speed=speed
        )

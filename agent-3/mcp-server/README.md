# Agent 3.0 MCP Server

Local-first MCP foundation for YouTube Agent 3.0.

## Current capabilities

- Local SQLite work-item persistence, idempotency and guarded state transitions.
- Fail-closed zero-cost policy: paid generation is denied and unknown actions fail closed.
- Local Ollama text generation through the fixed loopback address (127.0.0.1 only).
- Offline narration using macOS built-in Speech (Daniel, UK English) or eSpeak NG fallback.
- Offline speech-to-subtitles with whisper.cpp and a locally stored English model (SRT output).
- Local video QA for streams, sustained black frames and sustained silence using FFmpeg/FFprobe.
- Optional SRT sidecar attachment and subtitle burn-in using FFmpeg with libass.
- Fail-closed approval-readiness report requiring confirmed rights, attached subtitles and passing media QA; never publishes.
- Deterministic script-to-scene planning: timed narration beats, visual prompts and asset placeholders.
- Approximate scene timing alignment to real narration using timestamps from a local Whisper SRT.
- Faceless-video JSON manifest validation.
- Local FFmpeg assembly of still-image scenes with per-scene audio or a continuous narration track; global narration supports FFmpeg loudness normalisation.
- Unit tests and GitHub Actions CI workflow.

No hosted LLM, TTS or media API is called by these local tools. There is no paid fallback. The MCP server does not connect to YouTube, upload, schedule or publish.

## Requirements

- Python 3.11+
- FFmpeg and FFprobe for rendering and Mac speech conversion
- Ollama installed locally, with a local model already downloaded, for script drafting
- macOS built-in `say` speech command, or eSpeak NG as an offline fallback
- whisper.cpp and an already-downloaded Whisper model for transcription
- ffmpeg-full (Homebrew) for subtitle burn-in; the regular FFmpeg build may not include libass

All software listed above is free/open source or included with macOS. Model weights and software licences remain subject to their own terms. Local model inference uses the Mac's own compute; no hosted API is used.

## Mac setup

The Agent 3.0 development environment uses Python 3.11+ and the Mac's existing FFmpeg and macOS Speech installations. Ollama is a free local runtime. Start it in a terminal when needed:

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

Check installed models:

```bash
ollama list
```

The default local script model is `qwen3.5:4b`. A model must already appear in `ollama list`; the adapter checks the local model list before every generation and rejects anything not installed. The server never downloads a model or uses cloud models.

## Python setup

```bash
cd agent-3/mcp-server
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
python server.py
```

The MCP server uses ./data/agent3.sqlite3 by default. Override with YOUTUBE_AGENT_DB. SQLite is local development storage only.

## MCP tools

- `agent3_status` — implemented capabilities, limitations and local provider status.
- `local_ai_status` — inspect Ollama, offline TTS, FFmpeg and FFprobe.
- `draft_video_script` — draft with local Ollama; accepts operator source notes and flags unsupported factual claims for verification.
- `synthesize_narration` — create a WAV file with macOS Speech or eSpeak NG.
- `plan_script_scenes` — write a timed scene-plan JSON draft from an approved/reviewed script; visual assets remain operator-supplied.
- `align_scene_plan_to_narration` — align scene boundaries approximately to actual narration using an SRT transcript from local Whisper; human review is required.
- `transcribe_audio_local` — create SRT subtitles using local whisper.cpp; defaults to the installed `base.en` model on this Mac.
- `inspect_video_quality` — inspect video/audio streams, sustained black frames and silence.
- `create_work_item` — persist a work item; no external action is run.
- `get_work_item` — retrieve a work item.
- `validate_video_project` — validate a local JSON video manifest and asset paths.
- `render_faceless_video` — assemble a local MP4, use per-scene or continuous narration, optionally normalise global narration, copy an SRT sidecar, optionally burn captions in, and run QA. Returns approval blockers; never uploads or publishes.

## Zero-cost guarantees

- Ollama requests are hard-coded to `http://127.0.0.1:11434`; the adapter does not accept a remote host.
- The Ollama server is started with `OLLAMA_NO_CLOUD=1`; inference is limited to models already present in the local model list.
- macOS Speech and eSpeak NG run locally.
- No provider keys, paid credits, subscriptions, trials, upgrades or hosted fallback are used.
- Model downloads are never started automatically by Agent 3.0.
- If Ollama is unavailable, script generation fails with a local-provider error rather than calling a cloud model.

## Tests

```bash
pytest -q
```

## Known limitations

The macOS Daniel voice is the default local narration voice; available voices depend on macOS. eSpeak NG is the portable fallback and sounds more synthetic. The local LLM can draft but does not independently research or fact-check claims. Visual assets remain operator-supplied or independently sourced with rights evidence. Automatic image/video generation, exact forced word alignment, crossfade transitions, comprehensive loudness/clipping and subtitle-timing QA, YouTube OAuth and publishing remain future work. Burn-in requires an FFmpeg build with libass (the Homebrew `ffmpeg-full` formula supplies it). The installed `base.en` speech model is English-only; choose another local Whisper model for other languages.

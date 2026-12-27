# Agent 3.0 MCP Server

Local-first MCP foundation for YouTube Agent 3.0.

## Current capabilities

- Local SQLite work-item persistence, idempotency and guarded state transitions.
- Fail-closed zero-cost policy: paid generation is denied and unknown actions fail closed.
- Local Ollama text generation through the fixed loopback address (127.0.0.1 only).
- Offline narration using eSpeak NG.
- Faceless-video JSON manifest validation.
- Local FFmpeg assembly of still-image scenes with optional narration.
- Unit tests and GitHub Actions CI workflow.

No hosted LLM, TTS or media API is called by these local tools. There is no paid fallback. The MCP server does not connect to YouTube, upload, schedule or publish.

## Requirements

- Python 3.11+
- FFmpeg and FFprobe for rendering and QA
- Ollama installed locally, with a local model already downloaded, for script drafting
- eSpeak NG for offline narration

All software listed above is free/open source. Model weights and software licences remain subject to their own terms. Local model inference uses the Mac's own compute; no hosted API is used.

## Mac setup

The Agent 3.0 development environment uses Python 3.11+ and the Mac's existing FFmpeg/eSpeak NG installations. Ollama is a free local runtime. Start it in a terminal when needed:

```bash
ollama serve
```

Check installed models:

```bash
ollama list
```

The default local script model is `qwen3.5:4b`. If that tag is not present, select an installed model explicitly in the MCP tool call. The server never downloads a model automatically.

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
- `local_ai_status` — inspect Ollama, eSpeak NG, FFmpeg and FFprobe.
- `draft_video_script` — draft a script with a local Ollama model; factual claims still require source verification.
- `synthesize_narration` — create a WAV file with offline eSpeak NG.
- `create_work_item` — persist a work item; no external action is run.
- `get_work_item` — retrieve a work item.
- `validate_video_project` — validate a local JSON video manifest and asset paths.
- `render_faceless_video` — assemble a local MP4 using FFmpeg; never uploads or publishes.

## Zero-cost guarantees

- Ollama requests are hard-coded to `http://127.0.0.1:11434`; the adapter does not accept a remote host.
- eSpeak NG runs as a local executable.
- No provider keys, paid credits, subscriptions, trials, upgrades or hosted fallback are used.
- Model downloads are never started automatically by Agent 3.0.
- If Ollama is unavailable, script generation fails with a local-provider error rather than calling a cloud model.

## Tests

```bash
pytest -q
```

## Known limitations

eSpeak NG is intentionally lightweight and may sound synthetic; it is a free offline baseline, not a studio voice. The local LLM can draft but does not independently research or fact-check claims. Visual assets remain operator-supplied or independently sourced with rights evidence. Automatic transcription, captions, scene generation, audiovisual QA, YouTube OAuth and publishing are future work.

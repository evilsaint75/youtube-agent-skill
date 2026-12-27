# Agent 3.0 MCP Server

Local-first MCP foundation for YouTube Agent 3.0.

## Current capabilities

- Local SQLite work-item persistence, idempotency and guarded state transitions.
- Fail-closed zero-cost policy: paid generation is denied and unknown actions fail closed.
- Local Ollama text generation through the fixed loopback address (127.0.0.1 only).
- Offline narration using macOS built-in Speech, Windows System.Speech, or eSpeak NG fallback.
- Offline speech-to-subtitles with whisper.cpp and a locally stored English model (SRT output).
- Local video QA for streams, sustained black frames and sustained silence using FFmpeg/FFprobe.
- Optional SRT sidecar attachment and subtitle burn-in using FFmpeg with libass.
- Fail-closed approval-readiness report requiring confirmed rights, attached subtitles, supported claim-ledger reviews (or explicit no-factual-claims attestation) and passing media QA; never publishes.
- Deterministic script-to-scene planning: timed narration beats, visual prompts and asset placeholders.
- Approximate scene timing alignment to real narration using timestamps from a local Whisper SRT.
- Faceless-video JSON manifest validation.
- Local FFmpeg assembly of still-image scenes with per-scene audio or a continuous narration track; global narration supports FFmpeg loudness normalisation.
- Unit tests and GitHub Actions CI workflow.

No hosted LLM, TTS or media API is called by these local tools. There is no paid fallback. The MCP server does not connect to YouTube, upload, schedule or publish.

## Requirements

- Python 3.11+
- FFmpeg and FFprobe for rendering and optional audio conversion
- Ollama installed locally, with a local model already downloaded, for script drafting
- macOS built-in `say`, Windows built-in System.Speech, or eSpeak NG as an offline fallback
- whisper.cpp and an already-downloaded Whisper model for transcription
- an FFmpeg build with libass and the subtitles filter for subtitle burn-in

The local runtimes are free to use or included with the operating system. Model weights and software licences remain subject to their own terms. Inference runs on the operator's own hardware; no hosted API is used.

## Local setup

The Agent 3.0 development environment uses Python 3.11+, local FFmpeg/FFprobe, and the operating system's built-in offline speech engine where available. Ollama is an optional free local runtime. On Windows, set the user environment variables OLLAMA_NO_CLOUD=1 and OLLAMA_HOST=127.0.0.1:11434 before starting the Ollama desktop application; on macOS, start it with those variables in the shell.

Check installed models with ollama list. The default local script model is qwen3.5:4b. A model must already appear in ollama list; the adapter checks the local model list before every generation and rejects anything not installed. Agent 3.0 never downloads a model or calls a cloud model.

## Python setup

Windows PowerShell:

```powershell
cd agent-3/mcp-server
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -q
python server.py
```

macOS/Linux:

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
- `synthesize_narration` - create a WAV file with Windows System.Speech, macOS Speech or eSpeak NG.
- `plan_script_scenes` — write a timed scene-plan JSON draft from an approved/reviewed script; visual assets remain operator-supplied.
- `align_scene_plan_to_narration` — align scene boundaries approximately to actual narration using an SRT transcript from local Whisper; human review is required.
- `transcribe_audio_local` - create SRT subtitles using local whisper.cpp; defaults to the installed `base.en` model. On Windows, the binary is read from %LOCALAPPDATA%/YouTubeAgent3/whisper/ and the model from %LOCALAPPDATA%/YouTubeAgent3/models/.
- `inspect_video_quality` — inspect video/audio streams, sustained black frames and silence.
- `create_work_item` — persist a work item; no external action is run.
- `get_work_item` — retrieve a work item.
- `validate_video_project` — validate a local JSON video manifest and asset paths.
- `render_faceless_video` — assemble a local MP4, use per-scene or continuous narration, optionally normalise global narration, copy an SRT sidecar, optionally burn captions in, and run QA. Returns approval blockers; never uploads or publishes.

## Zero-cost guarantees

- Ollama requests are hard-coded to `http://127.0.0.1:11434`; the adapter does not accept a remote host.
- The Ollama server is started with `OLLAMA_NO_CLOUD=1`; inference is limited to models already present in the local model list.
- Windows System.Speech, macOS Speech and eSpeak NG run locally.
- No provider keys, paid credits, subscriptions, trials, upgrades or hosted fallback are used.
- Model downloads are never started automatically by Agent 3.0.
- If Ollama is unavailable, script generation fails with a local-provider error rather than calling a cloud model.

## Tests

```bash
pytest -q
```

## Known limitations

The default voice is supplied by the operating system: macOS Speech (Daniel), Windows System.Speech (system default), or eSpeak NG where neither native engine is available. Voice names vary by installed speech packages. eSpeak NG is the portable fallback and sounds more synthetic. The local LLM can draft but does not independently research or fact-check claims. Visual assets remain operator-supplied or independently sourced with rights evidence. Automatic image/video generation, exact forced word alignment, crossfade transitions, comprehensive loudness/clipping and subtitle-timing QA, YouTube OAuth and publishing remain future work. Burn-in requires an FFmpeg build with libass and the subtitles filter. The installed `base.en` speech model is English-only; choose another local Whisper model for other languages.


## Source-backed claim ledger (v0.5.0)

- `identify_script_claims(script, model)`: local Ollama candidate suggestions. Returns only exact script substrings, does not persist them, and does not verify them. The candidate list may be incomplete.
- `create_claim(channel_id, claim_text, idempotency_key, project_id, category)`: saves a claim as unverified with channel/project scope.
- `add_claim_evidence(...)`: stores operator-supplied HTTP(S) source metadata, excerpt, relationship, locator and optional source snapshot SHA-256. No URL is fetched and no source is authenticated.
- `review_claim(...)`: appends a human review decision and rationale. Evidence is mandatory; unresolved opposing evidence blocks supported/contradicted decisions. New evidence resets the assessment to needs_review.
- `get_claim` and `list_claims`: read claims, evidence provenance and review history.

The source URL, publisher, dates, excerpt and reviewer label are supplied by the operator and are not independently authenticated. The source hash is optional and only meaningful if calculated from a preserved source snapshot. The reviewer label is not an authenticated identity. These tools provide an auditable editorial record, not an automated fact checker, source retriever, legal review or permission system. Claims remain unverified until a human reviews their captured evidence. No network, paid service or cloud model is used by this feature.


For approval readiness, each manifest must include a \`claim_review\` object with channel/project scope and claim IDs. All declared claims must be supported in the ledger. An explicit \`no_factual_claims_confirmed: true\` with an empty claim list is available for scripts that contain no factual claims. Missing claim review blocks readiness. The manifest cannot assert that a claim is supported; the renderer reads the SQLite ledger directly.

# Faceless video production

Faceless video creation is a first-class Agent 3.0 workflow: research, script, evidence review, narration, visual plan, assembly, quality checks, packaging and (later) approved publishing.

## Zero-cost local workflow

1. Prepare a topic brief and source URLs; research adapters are not yet implemented.
2. Draft the script with a local Ollama model through the MCP tool `draft_video_script`.
3. Review factual claims and collect evidence independently. The local model is not a research source.
4. Create narration with macOS built-in Speech (Daniel, UK English) or the eSpeak NG fallback using `synthesize_narration`.
5. Add original or rights-cleared still images to a project manifest.
6. Validate and render with `validate_video_project` and `render_faceless_video` using FFmpeg.
7. Check the output and prepare metadata manually.

All local generation happens on the operator's Mac. No hosted AI endpoint, paid API, subscription, trial, credit or paid fallback is used.

## Local AI components

- **Script drafting:** Ollama on `127.0.0.1:11434`, default model `qwen3.5:4b`; no automatic model downloads.
- **Narration:** macOS Speech (Daniel, UK English) converted to 48 kHz stereo WAV by FFmpeg; eSpeak NG is the fallback.
- **Assembly:** FFmpeg and FFprobe.
- **State:** Python 3.11+ and local SQLite.

See [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md) and [mcp-server/README.md](mcp-server/README.md).

## Working local video slice

The Python package includes a manifest validator and FFmpeg renderer for still-image scenes with optional per-scene narration. It does not fetch assets, generate images/video, verify copyright ownership or publish.

Each scene has an image path, duration_seconds, optional narration audio path and a source_note. Aspect ratios: 16:9, 9:16 and 1:1. Asset paths must remain inside the manifest directory.

A rights warning is surfaced unless rights_confirmed is true; this is an operator attestation, not an automated legal determination. Rendering never publishes.

## Still to build

- Script-to-scene planner and caption generation.
- Offline transcription/caption alignment and audiovisual QA.
- Free local visual generation or templated original graphics.
- Thumbnail generation and metadata packaging.
- Approval records and private YouTube upload adapter (subject to free API quotas and explicit approval).
- Cost ledger and quota policy for any optional hosted integrations.

Never assume an asset is safe to use because it was found online. Record licence/permission evidence with every project.

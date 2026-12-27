# Agent 3.0 MCP Server

Local MCP foundation for YouTube Agent 3.0, including a first working faceless-video assembly slice.

## Current capabilities

- Local SQLite work-item persistence, idempotency and guarded state transitions.
- Fail-closed policy classification for unknown, paid, public and sensitive actions.
- Faceless-video JSON manifest validation.
- Local FFmpeg assembly of still-image scenes with optional per-scene narration.
- Unit tests and GitHub Actions CI workflow.

This is not yet a complete autonomous creator. It does not generate images or video, synthesize narration, research topics, write/fact-check scripts, create captions, connect to YouTube, upload, schedule, publish, or run background workers.

## Requirements and setup

- Python 3.11+
- FFmpeg installed and available on PATH for rendering

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python server.py
```

The MCP server uses ./data/agent3.sqlite3 by default. Override with YOUTUBE_AGENT_DB. SQLite is local development storage only.

## MCP tools

- agent3_status — implemented capabilities and limitations.
- create_work_item — persist a work item; no external action is run.
- get_work_item — retrieve a work item.
- validate_video_project — validate a local JSON video manifest and asset paths.
- render_faceless_video — assemble a local MP4 using FFmpeg; never uploads or publishes.

## Faceless-video manifest

See examples/faceless-video-project.json and ../../VIDEO_PRODUCTION.md. A manifest defines a title, aspect ratio, rights-confirmation attestation and ordered scenes. Each scene has an image, duration, optional audio narration and a source note. Asset paths must remain within the manifest directory.

Supported aspect ratios: 16:9, 9:16 and 1:1. Use 16:9 for standard videos and 9:16 for Shorts. The renderer outputs a local MP4. It does not generate the assets; operators must supply original or rights-cleared media. A rights flag is only an operator attestation.

## Tests

```bash
pytest -q
```

## Next

Add provider contracts for research, script/claim review, TTS and generative visuals; then captions and audiovisual QA. YouTube OAuth, private upload, approval records and publishing reconciliation remain separate later milestones.

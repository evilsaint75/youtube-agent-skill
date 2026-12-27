# Faceless video production

Faceless video creation is a first-class Agent 3.0 workflow: research, script, evidence review, narration, visual plan, assembly, quality checks, packaging and (later) approved publishing.

## Workflow

1. Research a topic and produce a brief with source URLs, dates and audience angle.
2. Write a hook, narration, scene beats and ending; retain a claim ledger.
3. Review factual claims, attribution, sensitive topics and originality.
4. Generate narration and visuals through configured provider adapters; record provider, prompt, cost and asset provenance.
5. Assemble a project manifest and render from rights-cleared assets.
6. Run QA for duration, aspect ratio, audio peaks, silence, captions, black frames and continuity.
7. Prepare title, description, chapters, thumbnail brief and captions.
8. Upload privately first; public scheduling/publishing requires exact approval and a future YouTube integration.

## Working local slice

The Python package includes a manifest validator and FFmpeg renderer for still-image scenes with optional per-scene narration. It is deterministic assembly, not an AI media generator. It does not fetch assets, synthesize voices, generate images, spend money or publish.

Install FFmpeg separately, then install the package:

```bash
cd agent-3/mcp-server
pip install -e ".[dev]"
```

Copy examples/faceless-video-project.json, add an assets directory and replace sample paths with original or licensed files. Asset paths must remain inside the manifest directory.

MCP tools:
- validate_video_project(project_path)
- render_faceless_video(project_path, output_path)

The render output is a local MP4. A rights warning is surfaced unless rights_confirmed is true; this is an operator attestation, not an automated legal determination. Rendering never publishes.

## Manifest

Each scene has an image path, duration_seconds, optional narration audio path and a source_note. Aspect ratios: 16:9, 9:16 and 1:1. Use 16:9 for standard videos and 9:16 for Shorts.

## Next milestones

- Image, video and TTS provider contracts.
- Script-to-scene planner and caption generation.
- Audio loudness normalisation and continuous narration timeline.
- FFmpeg QA report for black frames, silence, clipping, resolution and duration.
- Thumbnail generation and metadata packaging.
- Approval records and private YouTube upload adapter.
- Cost ledger, per-channel budgets and provider retry policies.

Never assume an asset is safe to use because it was found online. Record licence/permission evidence with every project.

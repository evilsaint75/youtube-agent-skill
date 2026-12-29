# Faceless video production

Faceless video creation is a first-class Agent 3.0 workflow: research, script, evidence review, narration, visual plan, assembly, quality checks, packaging and (later) approved publishing.

## Zero-cost local workflow

1. Prepare a topic brief and source URLs; research adapters are not yet implemented.
2. Draft the script with a local Ollama model through the MCP tool `draft_video_script`.
3. Review factual claims and collect evidence independently. The local model is not a research source.
4. Create narration with the platform's built-in offline speech (Windows System.Speech or macOS Speech) or the eSpeak NG fallback using `synthesize_narration`.
5. Run `plan_script_scenes` on the reviewed script to create a timed scene manifest draft and per-scene visual prompts. Use `format_preset="long_form"` for 16:9 videos, `"shorts"` for 9:16 vertical videos, or `"square"` for 1:1. Save a channel identity once with `save_channel_style_profile_local`, then pass its path as `channel_style_profile_path` to reuse the visual style in future plans.
6. Generate individual scene stills with generate_scene_image_local, or generate selected/all scenes sequentially with generate_scene_images_local through ComfyUI. The batch is limited to 30 scenes, skips existing files by default, stops on the first error and records partial progress for safe retry. Alternatively, supply original/rights-cleared images. Review every generated image and its asset sidecar; rights remain unconfirmed until the operator checks the applicable terms and output.
7. Validate and render with `validate_video_project` and `render_faceless_video` using FFmpeg. For gentle fades between scenes, optionally set `transition_seconds` in the manifest (for example, `0.5`); leave it at `0` or omit it for hard cuts.
8. Attach the generated SRT as a sidecar or set `burn_subtitles: true` in the project manifest to burn captions into the MP4.
9. Run `align_scene_plan_to_narration` with the scene plan and Whisper SRT to replace estimated scene timings with approximate audio-derived timings. Review the cuts against the actual narration.
10. Review the automatic media QA and approval-readiness blockers. Rights must be explicitly confirmed, an SRT must be attached, and QA must pass before the report says the video is ready.
11. Create editable chapter timestamps with `generate_video_chapters_local` using the final SRT; review titles and confirm YouTube's chapter rules before adding them to the description.
12. Create a 1280x720 thumbnail frame draft with `create_video_thumbnail_local`, then optionally compose a local text-led JPEG draft from an existing image with `compose_thumbnail_local` (title text is automatically wrapped; an operator-supplied font is optional). Review the rendered layout, text fit, image rights and factual accuracy in an image viewer before use; this is a basic local composition, not subject-aware design or automatic thumbnail optimisation.

All local generation happens on the operator's own machine. No hosted AI endpoint, paid API, subscription, trial, credit or paid fallback is used.

## Local AI components

- **Script drafting:** Ollama on `127.0.0.1:11434`, default model `qwen3.5:4b`; no automatic model downloads.
- **Narration:** Windows System.Speech or macOS Speech; output is normalised/resampled by the video pipeline where configured. eSpeak NG is the portable fallback.
- **Assembly and captions:** FFmpeg/FFprobe; The selected FFmpeg build must include libass and the subtitles filter for burn-in.
- **Transcription:** local whisper.cpp with an already-downloaded model; Windows and macOS use the English `base.en`.
- **Visual generation:** local ComfyUI on 127.0.0.1:8188 with the Stable Diffusion 1.5 FP16 checkpoint. Generation is local, per-scene and zero-cost; no Comfy Cloud or hosted fallback is used. The adapter writes a provenance sidecar and keeps rights unconfirmed.
- **Quality gate:** checks streams, dimensions, duration, sustained black frames and silence; readiness fails closed when rights, captions, claim review or QA are missing.
- **State:** Python 3.11+ and local SQLite.

See [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md) and [mcp-server/README.md](mcp-server/README.md).

## Working local video slice

The Python package includes a manifest validator and FFmpeg renderer for still-image scenes with optional per-scene narration. The optional ComfyUI adapter generates individual stills on the local GPU, updates the manifest, and writes a prompt/model/seed/hash provenance sidecar. It can copy an SRT sidecar, optionally burn subtitles into the MP4, and run FFmpeg/FFprobe quality checks. It does not fetch assets, generate video, verify copyright ownership or publish.

Each scene has an image path, duration_seconds, optional narration audio path and a source_note. Aspect ratios: 16:9, 9:16 and 1:1. Asset paths must remain inside the manifest directory.

A rights warning is surfaced unless `rights_confirmed` is the boolean `true`; this is an operator attestation, not an automated legal determination. The readiness report requires confirmed rights, attached subtitles and passing media QA. Video QA checks stream presence, sustained black frames and silence, audio clipping/near-clipping, integrated loudness against -16 LUFS ±2 LU, a -1.5 dB peak ceiling, and (when an SRT is attached) cue syntax, chronological order, overlaps and timing beyond the rendered duration. The peak metric is reported as true peak when FFmpeg exposes dBTP, otherwise as sample peak in dBFS. These checks do not assess speech intelligibility, mix balance, caption transcription accuracy or creative quality. It is advisory and never publishes.

## Still to build

- Forced word-level alignment and manual scene-boundary editing.
- Subjective visual/editorial QA and reusable original graphic templates.
- Designed thumbnail composition, text/layout generation and metadata packaging.
- Approval records and private YouTube upload adapter (subject to free API quotas and explicit approval).
- Cost ledger and quota policy for any optional hosted integrations.

Never assume an asset is safe to use because it was found online. Record licence/permission evidence with every project.

## Script-to-scene planning

The MCP tool `plan_script_scenes` writes a JSON draft from a reviewed script. It groups sentences into narration beats, estimates durations using a configurable words-per-minute rate, assigns sequential start/end times, and supplies a visual prompt plus an expected still-image path for each scene. Timing is an estimate: operators should compare it with the actual narration waveform and adjust durations. The planner does not create or download images, infer sources, verify factual claims or rights, or mark rights as confirmed. The generated manifest is a planning artifact; it still needs operator-supplied assets and review before rendering.

## Narration-aware scene timing

The MCP tool `align_scene_plan_to_narration` accepts a scene-plan JSON file and an SRT produced from the actual narration audio. It maps cumulative script word progress to SRT cue timestamps and writes a new aligned plan. This is deterministic proportional alignment, not forced alignment: it does not compare phonemes or guarantee exact word-to-audio boundaries, and recognition errors or script changes can shift cuts. Review scene boundaries against the audio before rendering. The local end-to-end tests now cover Windows System.Speech, whisper.cpp transcription, scene alignment, FFmpeg rendering and subtitle burn-in; no hosted service or paid credit was used.


## Continuous narration and audio normalisation

A project manifest may set narration_audio to one audio file relative to the manifest directory. The renderer assembles the visual scenes with silent audio, then muxes the continuous narration track across the full scene timeline. audio_normalization accepts loudnorm (default, FFmpeg target -16 LUFS / -1.5 dBTP / 11 LU LRA) or none. Audio is resampled to 48 kHz stereo AAC. The narration is padded or trimmed to the scene timeline duration. Global narration and per-scene audio tracks cannot be combined in the same manifest; choose one mode. The input path is validated to exist inside the project directory. This is a deterministic render-time level treatment, not a guarantee that every listening environment or platform will perceive identical loudness. Review the final mix. Crossfades are optional and disabled by default. Set `transition_seconds` to a positive value to apply a fade to both picture and per-scene audio at every boundary. The transition must be shorter than each adjacent scene. The renderer extends the final frame (and pads per-scene audio if needed) by the accumulated overlap, preserving the manifest's total runtime and keeping continuous narration and SRT timestamps on the same overall timeline. This is a technical dissolve, not motion interpolation or semantic scene matching; review the result for pacing and continuity.


## Source-backed claim ledger

The MCP tool `identify_script_claims` uses the installed local Ollama model to suggest factual claim candidates. It returns only exact verbatim sentences that also occur in the supplied script. This is an incomplete candidate-finding aid: it can miss factual statements and must not be treated as exhaustive. Candidate extraction does not save, source, approve or verify claims.

Use `create_claim` to save each selected statement under a channel and project. The ledger starts every claim as unverified. `add_claim_evidence` records operator-supplied source metadata, an excerpt, its relationship to the claim (supports, contradicts or context), an optional locator and optional SHA-256 hash of a captured source snapshot. The tool does not fetch the URL or authenticate the excerpt; the operator must preserve and inspect the underlying source. URLs are restricted to HTTP(S), and source excerpts are hashed for change detection.

`review_claim` records an explicit review decision, reviewer label and rationale. A supported decision requires at least one supporting excerpt and no unresolved contradicting excerpt; a contradicted decision has the inverse requirement. Evidence must exist before any review. Adding new evidence after a decision resets the assessment to `needs_review`. The reviewer label is supplied by the caller and is not an authenticated identity, so this is an editorial record, not an access-control or approval service.

The ledger distinguishes evidence assessment from truth. A source excerpt can be misread, outdated, unreliable or unrelated; no automated source-quality or truth determination is made. Claims and evidence are scoped to a channel, and claims may additionally be scoped to a project. All records are stored in the existing local SQLite database. No network retrieval, hosted AI, credits, uploads or publication are involved.


## Claim-review gate in project manifests

The video renderer now checks the claim ledger when calculating approval readiness. Add a \`claim_review\` object to the manifest with \`channel_id\`, \`project_id\` and the exact \`claim_ids\` used by that project. Every listed claim must exist in that channel/project and have a human-recorded \`supported\` assessment. Missing, contradicted, inconclusive or newly changed claims block readiness. The renderer reads the same SQLite ledger used by the MCP tools; it does not trust a status copied into the manifest.

If the script genuinely contains no factual claims, an operator may instead supply an empty \`claim_ids\` list and set \`no_factual_claims_confirmed: true\`. This is an explicit operator attestation, not automated detection. Omitting the claim-review object blocks readiness. This gate only checks claims that the operator has declared; it cannot prove the candidate extractor found every factual statement. It is a stronger editorial checkpoint, not a guarantee of truth.


### Capturing source snapshots locally

When a source page has been saved by the operator as UTF-8 \`.txt\`, \`.md\`, \`.html\` or \`.htm\` inside the project folder, use \`add_claim_evidence_from_snapshot\`. The tool checks that the supplied excerpt appears in the saved text, computes SHA-256 over the original file bytes, and stores the relative snapshot path with the evidence. HTML script, style, noscript and SVG content is excluded from the excerpt check. Files are limited to 5 MiB. This is a local evidence-integrity check only: it does not download the URL, prove the page's origin, authenticate the publisher or establish that the source supports the claim.


## Local ComfyUI still-image generation

ComfyUI Desktop runs locally on the PC at http://127.0.0.1:8188. Agent 3.0 calls only this loopback endpoint; the adapter rejects non-local URLs and has no cloud fallback. The installed checkpoint is v1-5-pruned-emaonly-fp16.safetensors from the Comfy-Org Stable Diffusion 1.5 repository (https://huggingface.co/Comfy-Org/stable-diffusion-1.5). The 2.13 GB file's SHA-256 was checked against the hash published on the model file page.

The model is labelled CreativeML OpenRAIL-M, a licence with use-based restrictions and conditions; it is not an unrestricted permissive software licence. Read the actual licence and model card before commercial use or redistribution. The model licence does not guarantee that a particular output is free of third-party rights, accurate, or suitable for a particular use. Agent 3.0 therefore writes a .asset.json provenance sidecar, marks each generated asset for human review, and never sets rights_confirmed to true.

local_image_status checks the local ComfyUI version, GPU memory and available checkpoint. generate_scene_image_local(project_path, scene_index, ...) generates one scene image, uses the manifest's visual prompt by default, saves a PNG in the project, updates that scene's manifest entry and records prompt, seed, dimensions, checkpoint, model licence, timestamp and image hash. generate_scene_images_local(project_path, scene_indices=None, ...) runs a bounded sequential batch of up to 30 selected or all scenes. It skips existing files by default, rejects duplicate output paths and stops on the first failure while reporting completed/skipped scenes and the failed scene. It is not run automatically. Default sizes follow the project ratio: 768x432 (16:9), 432x768 (9:16), or 512x512 (1:1). The model is deliberately restricted to the installed, licence-tracked checkpoint. Other models are rejected until their provenance and licence are registered.

The PC has an NVIDIA RTX 3060 Ti with 8 GB VRAM. The 768x432 and 512x512 workflows were successfully generated locally. No paid service, credits or Comfy Cloud were used. ComfyUI's automatic backend updates have been disabled. The launch configuration also disables paid Partner Nodes on the next restart; the currently running instance is unchanged until then. Agent 3.0 does not automatically download checkpoints.


Comfy Desktop also includes an optional Comfy Agent chat feature. Comfy's own documentation states that Agent requests use Comfy services over the network and consume Comfy Credits, even when the image workflow itself runs locally. Agent 3.0 does not use that chat feature or its API. Do not use the Comfy Agent chat or Partner Nodes under the project's zero-spend rule; the Agent 3.0 adapter submits only ordinary workflows to the local ComfyUI API. See the [Comfy Agent cost and data-flow documentation](https://docs.comfy.org/agent-tools/in-app-agent).


## Technical scene-image QA

inspect_scene_assets_local(project_path) inspects each scene still before rendering. It rejects missing/empty/oversized files, unsupported formats, unreadable image streams, failed FFmpeg decoding, aspect ratios that materially differ from the project, obvious uniform black/white blank frames, and missing or inconsistent provenance for assets marked as locally generated. It checks generated image SHA-256 against the .asset.json sidecar and requires the provider, checkpoint, model licence, human-review flag and rights-unconfirmed state.

The same technical checks run as part of validate_video_project and therefore block rendering when an image fails. Low-resolution images produce a warning. This is not visual-semantic assessment: it cannot judge whether an image matches the narration, contains undesirable objects, is aesthetically suitable, or is legally cleared. A human must inspect every image and review licence/rights evidence. Operator-supplied images do not need a ComfyUI sidecar; generated assets do.


## Human scene-review contact sheet

create_scene_review_sheet_local(project_path, output_path="scene-review.html") writes a responsive, self-contained HTML review page inside the project directory. It displays local image thumbnails in a grid, with scene numbers, durations/timing, visual prompts, source/rights notes and asset status. Click a thumbnail to open the original local image. Missing or unsafe image paths are shown as placeholders rather than followed. The sheet uses no external scripts, fonts, images, analytics or hosted service and does not change the manifest or image files.

Open the generated HTML file in a browser on the PC. The sheet is a human review aid, not an approval mechanism: it does not save reviewer decisions, establish legal rights or mark any asset as approved. Inspect the image against the narration and check its model licence and source/permission evidence separately.


## Per-asset human review and rights ledger (v1.0)

The project-local SQLite ledger at .agent3/asset_reviews.sqlite3 records two separate decisions for each scene image. record_scene_review_local appends a visual decision (approved, rejected or needs_changes) with a reviewer-supplied label and rationale. record_scene_rights_local separately appends a rights attestation (cleared, restricted or uncleared), a rights basis, intended permitted use, evidence description, reviewer, optional evidence reference, attribution requirement/text and restrictions. get_scene_review_status_local reports the current state; get_scene_review_history_local returns the append-only history.

The manifest must set intended_use to monetized_youtube or noncommercial_youtube for a cleared rights record to satisfy the per-asset gate. The rights record's permitted use must match that manifest value. personal_only and unknown are intentionally not accepted for YouTube approval readiness. Visual approval never implies rights clearance, and rights clearance never implies visual approval.

Every record is bound to the image's SHA-256 at the time of review. Replacing or editing the image makes the previous decision stale and blocks readiness until the current bytes are reviewed again. The ledger is portable with the project folder; preserve .agent3 when moving or backing up a project. Reviewer labels are operator-supplied, not authenticated identities.

This ledger captures human attestations and evidence notes only. It does not fetch evidence, interpret licences, authenticate permissions, or determine legal rights. Read the actual model licence and any third-party terms yourself. The renderer can still create a draft MP4, but approval readiness now fails closed unless each scene has a current visual approval and a matching cleared rights record, in addition to the existing project-wide rights flag, claim review, captions and technical QA. Nothing is uploaded or published.

### Designed thumbnail drafts

The `compose_thumbnail_local` MCP tool and local `youtube_agent.publishing_assets.compose_thumbnail` helper can compose a 1280x720 JPEG from an existing still using FFmpeg's `drawtext` filter. It accepts a required title, an optional short kicker, and an optional operator-supplied font file. No remote image service or paid API is used. The helper creates temporary text files beside the output and removes them after rendering. Treat the result as a draft: review text fit, image rights, subject placement and factual accuracy before upload. FFmpeg must include the `drawtext` filter; otherwise composition fails clearly. The original frame-extraction helper remains available when no text treatment is wanted.

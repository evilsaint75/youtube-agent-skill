# Agent 3.0 MCP Server

Local-first MCP foundation for YouTube Agent 3.0.

## Current capabilities

- Local SQLite work-item persistence, idempotency and guarded state transitions. An optional PostgreSQL job-store backend is available with tenant-scoped row-level security; its create/read/transition inputs now share the SQLite store's strict identity, status, finite-JSON and 1 MiB payload checks. PostgreSQL remains a jobs-only backend and does not provide distributed worker execution.
- Single-host worker lease service with ownership-checked heartbeats, expired-lease recovery, retry limits (1–20 attempts), and exponential retry backoff with bounded delay; this is not a distributed worker queue.
- Executable local job runtime with an explicit handler allow-list, persisted JSON periodic lease heartbeats during long-running handlers, results committed atomically with successful lease completion (a worker that lost its lease cannot publish a stale result), and safe error summaries. The built-in handler allow-list executes `draft_script` (local Ollama), `plan_scenes` (local scene planner), `generate_local_scene_images` (local ComfyUI only), `generate_local_narration` (offline TTS), `transcribe_local_audio` (installed whisper.cpp), `render_local_video` (FFmpeg pipeline) and `inspect_local_video` (FFmpeg/FFprobe QA). Unknown job kinds fail closed.
- `youtube-agent3 worker` runs the local queue continuously and synchronises active workflow stages after each poll, and `youtube-agent3 --once worker` processes at most one available job. Public upload, scheduling, publishing and destructive operations have no runtime handlers.
- `create_video_workflow_from_editorial_topic_local` starts the existing approval-gated local production workflow from one explicitly operator-selected topic object returned by the editorial ranking tools. It carries the topic score, source provenance and analytics adjustment into workflow metadata so reviewers can see why the topic was shortlisted. It does not select a topic automatically, skip script/asset/final review, or publish.
- Local production workflow MCP tools: `create_video_workflow_local` queues script drafting (set `intended_use` to `monetized_youtube` or `noncommercial_youtube` and `generate_images=true` to opt in to local ComfyUI image generation); `get_video_workflow_local` reports and synchronises progress; `approve_video_workflow_script_local` records human script approval and queues scene planning; `approve_video_workflow_assets_local` requires current per-scene visual approvals and matching rights-clearance records from the append-only asset review ledger before queueing offline narration. `approve_video_workflow_final_local` records final operator review only after technical inspection passes; it does not publish or upload. A generic workflow-level attestation cannot bypass per-asset review. When enabled, the worker generates scene stills with local ComfyUI before pausing for human review. After the per-scene ledger gate, it chains local narration, Whisper transcription, FFmpeg rendering and technical inspection, persisting each stage in SQLite. It pauses for final human review. Image generation is opt-in; when disabled, the operator supplies the scene assets. In either mode, every asset requires operator review and rights clearance. Public upload and publication are not part of this workflow.
- Append-only local audit events and expiring, exact-scope approval records; approvals are bound to channel, job, action and canonical scope hash. Approval scopes must be strict JSON objects with string keys and finite JSON values; nested NaN/infinity, non-string keys, tuples, bytes and other non-JSON values are rejected before hashing. Approval expiry and reservation leases accept bounded integer seconds only (no booleans or fractional values). Audit actors, outcomes, optional job IDs, decision notes and reservation identities are type-checked and must not be blank; event details must be strict finite JSON objects (including nested values). Audit event listing also rejects blank/non-string channel or job filters and requires an integer limit from 1 to 1000 (booleans and fractional limits are rejected). Exact-approval lookup, claim and reservation require nonblank string channel, job and action identities.
- MCP tools to request, decide, check and inspect local audit/approval records; these record decisions but never execute external actions.
- Fail-closed zero-cost policy: paid generation is denied and unknown actions fail closed.
- Local Ollama text generation through the fixed loopback address (127.0.0.1 only).
- Offline narration using macOS built-in Speech, Windows System.Speech, or eSpeak NG fallback.
- Offline speech-to-subtitles with whisper.cpp and a locally stored English model (SRT output).
- Local video QA for stream integrity, sustained black frames/silence, clipped or near-clipped audio, integrated loudness/peak levels, and optional SRT cue timing against the rendered duration.
- Optional local narration-to-caption lexical verification: compare each scene's planned `narration_text` with the Whisper-generated SRT using a configurable word-error-rate threshold. This detects transcription drift but is not semantic verification or proof of audio truth; operator review remains required.
- Optional SRT sidecar attachment and subtitle burn-in using FFmpeg with libass.
- Editable YouTube chapter text generated from local SRT captions; heuristic titles require human editing.
- Local 1280x720 JPEG thumbnail frame extraction from rendered video; this creates a frame draft, not designed artwork.
- Fail-closed approval-readiness report requiring confirmed rights, attached subtitles, supported claim-ledger reviews (or explicit no-factual-claims attestation) and passing media QA; never publishes.
- Deterministic script-to-scene planning: timed narration beats, visual prompts and asset placeholders.
- Long-form (16:9), Shorts (9:16) and square (1:1) scene-planning presets, plus reusable local channel visual-style profiles stored under `.agent3/channel_styles/`.
- Approximate scene timing alignment to real narration using timestamps from a local Whisper SRT.
- Faceless-video JSON manifest validation.
- Local ComfyUI still-image generation through loopback-only API; writes PNG assets, updates the manifest and records prompt/model/seed/hash provenance.
- Scene image QA before rendering: supported format, bounded file size, FFprobe dimensions, FFmpeg decode, aspect-ratio fit, blank-frame signal and generated-sidecar hash/provenance checks.
- Local FFmpeg assembly of still-image scenes with optional configurable audio/video fade crossfades, per-scene audio or a continuous narration track; global narration supports FFmpeg loudness normalisation.
- Google desktop OAuth 2.0 authorization-code flow with PKCE, state-checked loopback callback, verified Google identity, authenticated YouTube channel listing, explicit channel selection, and channel-isolated refresh-token storage in supported OS keyrings.
- MCP tools for Google sign-in, channel selection, connection status, disconnect and bounded-scope access-token refresh; short-lived access tokens remain in process memory only.
- Read-only YouTube Data API tools for channel details/statistics and recent videos, plus public topic search via discover_youtube_topic_demand. Topic search samples up to 25 public videos for a query, retrieves their public view/like/comment counts and publication dates, and calculates views-per-day estimates. Search samples are not keyword search-volume measurements, forecasts or proof of demand; test several related queries and interpret the results cautiously. The tool uses the selected channel existing read-only OAuth credential and does not access or modify channel content.
- YouTube Analytics reporting for daily or selected-dimension views, watch time, engagement and subscriber metrics.
- Growth intelligence MCP tools: daily summaries, per-video date-range performance, retention curves, publication-month/runtime cohorts, weekly ISO-week reports and channel-level official content-type comparisons (Shorts, video on demand, livestreams and other reported types). Weekly reports mark partial weeks; all recommendations are descriptive prompts, not causal claims.
- Local channel-scoped experiment registry: record hypotheses, proposed changes, success metrics and baseline metrics, then append observations and outcome measurements. Experiment notes are append-only; the registry does not infer causality or automatically declare a winning variant.
- `get_youtube_growth_summary` - daily channel metrics and cautious period comparisons.
- `get_youtube_video_performance` - date-range per-video views/watch time with metadata enrichment.
- `get_youtube_video_retention` - official single-video audience-retention report; empty API results are reported as empty, not fabricated.
- `get_youtube_video_cohorts` - publication-month and runtime-band summaries; runtime bands are not format labels.
- `get_youtube_weekly_growth_report` - weekly ISO-week totals, partial-week flags, leading videos and investigation prompts for an explicit date range.
- `get_youtube_video_format_comparison` - channel-level content type totals from the official `creatorContentType` dimension; does not classify individual video IDs.
- `create_youtube_experiment`, `add_youtube_experiment_note`, `list_youtube_experiments` - local experiment planning and learning history.
- Separate opt-in consent for the YouTube upload scope and a guarded private/unlisted resumable upload MCP tool: exact approval bound to channel/job/file SHA-256/metadata, bounded chunk transfer and byte-offset reconciliation. The `youtube-agent3-approve-upload` command requires an interactive exact-hash confirmation and records approval only. The `upload_youtube_video_private_unlisted` MCP tool atomically consumes each exact approval once, checks the separate upload scope and approved file hash before transfer, and reuses the persisted session for retries rather than replaying approval. Every status probe and chunk PUT refreshes and sends a current OAuth bearer token as required by YouTube's resumable-upload protocol. Session URLs are kept in the OS credential vault and reconciled against Google's accepted byte range on retry. Disconnecting a channel also clears its indexed resumable session URLs. A live owner-authorised private-upload smoke test verified the resulting video resource, channel ownership, processed upload state and private privacy state; full non-production failure/recovery validation remains open.
- Analytics permission is opt-in: call `connect_google_account(include_analytics=True)` to request the additional `yt-analytics.readonly` scope. Default sign-in does not request Analytics access. `get_youtube_channel_analytics` refuses to run unless that separate scope is stored for the selected channel.
- Worker results are JSON-serialised and size-bounded before persistence (10 MiB default; configurable from 1 KiB to 50 MiB), preventing a single handler result from exhausting local SQLite storage. The lease store independently rejects non-object, malformed, non-finite or oversized result JSON and only accepts result data on successful completion. Oversized results fail closed and are not persisted. Worker lease duration, retry count and retry delay are also validated as bounded integers; fractional values and booleans are rejected rather than silently accepted as numeric settings. Heartbeats and completion calls require nonblank job/worker identities, completion requires an actual boolean success flag, and optional error codes must be strings.
- Job payloads are validated as strict finite JSON objects with string keys and valid Unicode, then size-bounded before persistence (1 MiB default; configurable from 1 KiB to 10 MiB), preventing oversized queued inputs from exhausting local SQLite storage. Job creation also requires nonblank string channel, kind and idempotency identities, plus an actual boolean blocked flag; truthy integers and strings are not accepted. Guarded job transitions require a nonblank job ID, a JobStatus enum value and an optional string error. Job lookups reject non-string or blank job IDs before querying the database.
- Unit tests and GitHub Actions CI workflow.

No hosted LLM, TTS or media API is called by these local tools. There is no paid fallback. The MCP server performs read-only YouTube Data API and YouTube Analytics requests, and can upload one explicitly approved video as private or unlisted after separate upload-scope consent. The upload tool requires the local exact-hash approval command first. Scheduling and public publishing are not implemented. Analytics access requires a separate opt-in scope; the default sign-in requests only OpenID/email and YouTube read-only access. Secure storage requires a supported OS keyring backend; unsupported/headless environments fail closed.

## Optional narration-to-caption verification

For a manifest whose scenes include the exact planned spoken words in
`narration_text`, enable the local lexical check:

```json
{
  "verify_caption_transcript": true,
  "max_caption_word_error_rate": 0.25,
  "subtitles": "captions.srt",
  "scenes": [
    {
      "image": "scene-01.png",
      "duration_seconds": 8,
      "narration_text": "The words intended to be spoken in this scene."
    }
  ]
}
```

Every scene must provide `narration_text`. The validator concatenates the
scene text in order and compares it with the SRT transcript using token-level
Levenshtein word error rate (WER). The threshold is between 0 and 1 and defaults
to 0.25. A mismatch above the threshold blocks manifest validation. This check
is opt-in because transcription errors, punctuation, ad-libs and legitimate
script changes can affect WER. It is a lexical consistency signal only: it
does not understand meaning, detect misleading edits, or prove what the audio
actually says. Human listening and caption review remain required.

## Release verification

Before using a release candidate or preparing a stable release, follow the [release gate checklist](RELEASE_GATE_CHECKLIST.md). It distinguishes CI checks from the live non-production YouTube validation, independent security review and operator-managed deletion checks that CI cannot prove. The future public/scheduled publishing design is documented separately in [PUBLISHING_APPROVAL_ADR.md](../PUBLISHING_APPROVAL_ADR.md); the current server does not implement those actions.

## Requirements

- Python 3.11+
- FFmpeg and FFprobe for rendering and optional audio conversion
- Ollama installed locally, with a local model already downloaded, for script drafting
- Optional ComfyUI Desktop running locally on 127.0.0.1:8188, with the supported Stable Diffusion 1.5 FP16 checkpoint installed, for scene stills
- macOS built-in `say`, Windows built-in System.Speech, or eSpeak NG as an offline fallback
- whisper.cpp and an already-downloaded Whisper model for transcription
- an FFmpeg build with libass and the subtitles filter for subtitle burn-in

The local runtimes are free to use or included with the operating system. Model weights and software licences remain subject to their own terms. Inference runs on the operator's own hardware; no hosted API is used.

## Local setup

The Agent 3.0 development environment uses Python 3.11+, local FFmpeg/FFprobe, and the operating system's built-in offline speech engine where available. Ollama is an optional free local runtime. On Windows, set the user environment variables OLLAMA_NO_CLOUD=1 and OLLAMA_HOST=127.0.0.1:11434 before starting the Ollama desktop application; on macOS, start it with those variables in the shell.

Check installed models with ollama list. The default local script model is qwen3.5:9b-q4_K_M (Q4_K_M quantisation); generation uses a 32K context by default. This larger model needs more RAM and may run mostly on CPU on systems with small VRAM. A model must already appear in ollama list; the adapter checks the local model list before every generation and rejects anything not installed. Agent 3.0 never downloads a model or calls a cloud model.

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

The MCP server uses ./data/agent3.sqlite3 by default. Override with YOUTUBE_AGENT_DB. SQLite is local development storage only. The upload-approval CLI authenticates a Google OIDC subject and checks selected-channel access, but the audit/approval store remains a single-process local foundation without independent approver roles, centralized identity policy, distributed coordination or production-grade tamper evidence.

## Command-line diagnostics and upload approval

After installing the package in the Python environment, run the read-only diagnostics:

```bash
youtube-agent3 status
youtube-agent3 doctor
youtube-agent3 --db ./data/agent3.sqlite3 --json doctor
youtube-agent3 workflows
youtube-agent3 --db ./data/agent3.sqlite3 --json workflows
youtube-agent3 queue
youtube-agent3 --db ./data/agent3.sqlite3 --json queue
```

`queue` reports job counts, active worker leases, expired leases awaiting recovery, and running jobs that have no lease record. The last category can indicate interrupted or inconsistent worker state; it is a read-only diagnostic and does not repair or requeue jobs. It is a snapshot, not a worker liveness guarantee. `recover` is safe by default: `youtube-agent3 --db ./data/agent3.sqlite3 --min-age-seconds 300 --json recover` previews eligible jobs without mutating the database. Only add `--apply` to perform the requeue: `youtube-agent3 --db ./data/agent3.sqlite3 --min-age-seconds 300 --json recover --apply`. It requeues only running jobs with no lease record whose last update is older than the threshold (1–604800 seconds; default 300). It does not touch jobs with active or expired lease records; expired leases are recovered by the normal worker claim path. Review the queue snapshot and dry-run output before applying. The command refuses to create a missing database. `workflows` lists persisted production workflows (newest updated first), including their current review/production state, title/topic, channel and each queued/completed/failed production-stage job; JSON output is available for scripting. It is read-only and does not create a missing database. `status` prints an informational summary. `doctor` exits non-zero if the database is missing, unreadable, fails SQLite integrity checking, or lacks the expected jobs/audit/approval tables. Diagnostics open an existing database in read-only mode and never create, migrate, repair, or delete data. Set `YOUTUBE_AGENT_DB` or pass `--db` to select the database.

To create a one-time private/unlisted upload approval, run the separate interactive command after preparing a local video file:

```bash
youtube-agent3-approve-upload --db ./data/agent3.sqlite3 --channel-id UC... --job-id job-123 --video ./output/final.mp4 --title "Reviewed video title" --privacy private --not-made-for-kids
```

Supply `--made-for-kids` or `--not-made-for-kids` explicitly. Before displaying the approval review, the command performs Google desktop OAuth sign-in, requires a verified Google email identity, and confirms that the authenticated account has access to the selected channel. The Google OIDC subject is recorded as the approval actor; no access or refresh token is written to the audit database. The command then displays the file SHA-256, metadata and privacy state and requires the exact phrase containing the hash prefix. A wrong answer records a rejection. A successful approval is consumed by one upload attempt; retries continue only through the matching persisted resumable session. It does not upload anything. This authenticates the Google account for the local approval step, but it is still a single-host local workflow, not a multi-user approval service with independent approver roles or centralized identity policy.

## Upload verification semantics

The upload tool distinguishes byte-transfer acceptance from YouTube-side verification. `uploaded=true` means the resumable transfer was accepted; it does not by itself prove that the video is visible to the channel owner. Only `verified=true` means a subsequent owner-authorized `videos.list` read found the exact video and confirmed the requested privacy state. Check `verification_status`, `video_privacy_status`, `upload_status` and processing fields before treating an upload as complete. `pending_or_not_visible`, `rejected_or_failed` and `privacy_mismatch` are unverified outcomes and require operator investigation in YouTube Studio. Never retry by creating a fresh approval until the prior resumable session and remote state have been reconciled.

## MCP authentication boundary (current)

The unauthenticated server is intentionally local-only. It starts with the
`stdio` transport by default. Set `YOUTUBE_AGENT_MCP_TRANSPORT` only to
`stdio` or `local`; any network transport is rejected until a trusted
ingress/authentication adapter and per-invocation principal binding have been
selected and tested. `YOUTUBE_AGENT_DEPLOYMENT_MODE=authenticated_shared`
is deliberately rejected. Static `YOUTUBE_AGENT_TENANT_ID` remains a local
namespace and is not caller identity.

The new `youtube_agent.security` module defines immutable request-principal
and deny-by-default authorization primitives for use by a future trusted
adapter. These primitives do not authenticate requests and are not yet wired
to MCP tools. MCP `Context` metadata is not an authenticated principal and
must not be used as one.

CI pins the patched `mcp==1.30.0` runtime, asserts the resolved version, and
audits installed dependencies with `pip-audit` and scans Python with Bandit. RSS/Atom
parsing uses `defusedxml`; the build backend requires patched
`setuptools>=84.1.0`. Runtime tests
verify FastMCP context dependency injection and explicitly assert that no
authenticated principal or tenant identity is provided by the context API.
The shared-service deployment boundary remains disabled.

## MCP tools

- inspect_scene_assets_local - inspect scene-image integrity, dimensions, decoding, aspect ratio and generated provenance before rendering.
- create_scene_review_sheet_local - create a responsive local HTML contact sheet with thumbnails, prompts and rights notes for human review.
- record_scene_review_local - append a human visual decision tied to the current asset SHA-256.
- record_scene_rights_local - append a separate rights attestation, evidence note, permitted-use scope and attribution details.
- get_scene_review_status_local - show per-scene review/rights status and detect stale decisions after image changes.
- get_scene_review_history_local - retrieve the append-only decision history for a scene.

- `agent3_status` — implemented capabilities, limitations and local provider status.
- `connect_google_account(include_analytics=True)` — optional separate Analytics permission consent; default is `False`.
- `connect_google_account(include_upload=True)` — optional separate YouTube upload permission consent; default is `False`. Upload consent alone does not initiate an upload.
- `upload_youtube_video_private_unlisted` — upload one local video only after exact terminal approval for the channel, job, file hash, metadata and private/unlisted state. It never schedules or publishes publicly.
- `clear_youtube_upload_session` — explicitly clear one stale local resumable-session capability after checking YouTube Studio and confirming no remote video exists. This does not cancel or delete a remote upload.
- `get_youtube_channel_analytics` — read-only report for a connected channel with the Analytics scope. Supports bounded date ranges, allowlisted metrics and dimensions, and an optional video filter.
- `local_ai_status` — inspect Ollama, offline TTS, FFmpeg and FFprobe.
- `draft_video_script` — draft with local Ollama; accepts operator source notes and flags unsupported factual claims for verification.
- `synthesize_narration` - create a WAV file with Windows System.Speech, macOS Speech or eSpeak NG.
- `search_operator_sources_local` — search a caller-supplied JSON source catalogue by metadata only; makes no network requests and does not authenticate sources or assess claim truth.
- `youtube_agent.research.SafeHttpSourceFetcher` — bounded library-only fetch of an operator-selected public text URL with pinned public-IP connections, redirect revalidation, TLS hostname verification and strict size/content-type limits; not automated search or truth assessment.
- `export_evidence_linked_scene_plan_local` — write a separate scene-plan JSON export with explicit scene-to-claim IDs from the local ledger; it blocks missing, cross-channel, wrong-project and not-reviewed-as-supported claims, and never infers links or verifies truth.
- `plan_script_scenes` — write a timed scene-plan JSON draft; set `format_preset` to `long_form`, `shorts` or `square`, or use `custom` with explicit timing options. Optionally pass a saved `channel_style_profile_path` to apply the same visual identity to every scene prompt.
- `save_channel_style_profile_local` — save a reusable visual identity JSON profile in the project's `.agent3/channel_styles/` folder.
- `list_channel_style_profiles_local` — list the profiles saved for a project.
- `align_scene_plan_to_narration` — align scene boundaries approximately to actual narration using an SRT transcript from local Whisper; human review is required.
- `transcribe_audio_local` - create SRT subtitles using local whisper.cpp; defaults to the installed `base.en` model. On Windows, the binary is read from %LOCALAPPDATA%/YouTubeAgent3/whisper/ and the model from %LOCALAPPDATA%/YouTubeAgent3/models/.
- `inspect_video_quality` — inspect video/audio streams, sustained black frames and silence.
- `generate_video_chapters_local` — create editable chapter timestamps/titles from an SRT file; review titles and ensure YouTube's chapter rules are met.
- `create_video_thumbnail_local` — extract a 1280x720 JPEG frame from a local video at a chosen timestamp; it does not add text or graphic design.
- `create_work_item` — persist a work item; no external action is run.
- `get_work_item` — retrieve a work item.
- `transition_work_item_local` — apply a guarded, channel-scoped state transition and append an audit event. This is bookkeeping only; it does not dispatch work or trigger external actions. The local operator label is not an authenticated identity.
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

GitHub Actions runs the full suite on Ubuntu and Windows, installs the optional
local vision extra, verifies the pinned MCP runtime, runs Ruff and bytecode
compilation, checks dependency consistency, and builds a wheel on both systems.

## Growth reporting boundaries

All reporting tools require the separately consented YouTube Analytics read-only scope. Date ranges are explicit and bounded. Weekly reports use ISO Monday-to-Sunday weeks and flag weeks with fewer than seven returned daily observations; missing days are not imputed. The official `creatorContentType` dimension is aggregated at channel level for the selected period and does not expose a reliable per-video classification in the implemented report. Runtime bands are only duration buckets. Audience-retention requests may legitimately return no points for a video; an empty response is not replaced with an estimate. Thumbnail impressions CTR is not currently available through the supported reporting surface, and advertising CTR must not be substituted.

## Known limitations

The default voice is supplied by the operating system: macOS Speech (Daniel), Windows System.Speech (system default), or eSpeak NG where neither native engine is available. Voice names vary by installed speech packages. eSpeak NG is the portable fallback and sounds more synthetic. The local LLM can draft but does not independently research or fact-check claims. Visual assets can be generated individually or in a bounded sequential batch through local ComfyUI, or supplied independently with rights evidence. Technical image QA checks file integrity, decoding, dimensions, project aspect ratio, obvious uniform black/white blanks and generated-asset provenance hashes; it cannot assess creative quality or legal rights. Local video generation, subjective visual/editorial QA, exact forced word alignment and semantic caption-to-speech verification remain future work. Guarded private/unlisted upload is implemented; scheduling and public publishing are not. Current technical QA measures integrated LUFS and peak levels, flags clipping/near-clipping, and checks SRT syntax, cue ordering, overlaps and video-duration bounds; it cannot judge mix quality, speech intelligibility or whether captions match the spoken words. Burn-in requires an FFmpeg build with libass and the subtitles filter. The installed `base.en` speech model is English-only; choose another local Whisper model for other languages.


## Source-backed claim ledger (v0.9.0)

- `identify_script_claims(script, model)`: local Ollama candidate suggestions. Returns only exact script substrings, does not persist them, and does not verify them. The candidate list may be incomplete.
- `create_claim(channel_id, claim_text, idempotency_key, project_id, category)`: saves a claim as unverified with channel/project scope.
- `add_claim_evidence(...)`: stores operator-supplied HTTP(S) source metadata, excerpt, relationship, locator and optional source snapshot SHA-256. No URL is fetched and no source is authenticated.
- `review_claim(...)`: appends a human review decision and rationale. Evidence is mandatory; unresolved opposing evidence blocks supported/contradicted decisions. New evidence resets the assessment to needs_review.
- `get_claim` and `list_claims`: read claims, evidence provenance and review history.

The source URL, publisher, dates and reviewer label are supplied by the operator and are not independently authenticated. Snapshot-backed evidence verifies the excerpt against the saved local file and records its SHA-256, but does not establish that the URL is genuine, the publisher is trustworthy or the saved page is current. The reviewer label is not an authenticated identity. These tools provide an auditable editorial record, not an automated fact checker, source retriever, legal review or permission system. Claims remain unverified until a human reviews their captured evidence. No network, paid service or cloud model is used by this feature.


For approval readiness, each manifest must include a \`claim_review\` object with channel/project scope and claim IDs. All declared claims must be supported in the ledger. An explicit \`no_factual_claims_confirmed: true\` with an empty claim list is available for scripts that contain no factual claims. Missing claim review blocks readiness. The manifest cannot assert that a claim is supported; the renderer reads the SQLite ledger directly.


## Local ComfyUI image generation

The supported PC setup uses ComfyUI Desktop at http://127.0.0.1:8188 and the v1-5-pruned-emaonly-fp16.safetensors checkpoint. local_image_status inspects the loopback API, GPU and available checkpoint. generate_scene_image_local generates a single scene PNG from the scene's visual_prompt (or an explicitly supplied prompt), saves a .asset.json sidecar and updates the manifest. Dimensions default to the manifest's aspect ratio. The adapter allows only the installed checkpoint with recorded CreativeML OpenRAIL-M provenance; it rejects unregistered models. It does not use Comfy Cloud, hosted image APIs or paid credits. The saved Desktop launch configuration disables paid Partner Nodes on the next restart; the currently running instance is unchanged until then.

Generated assets remain marked generated_local_review_required; rights_confirmed is never changed by image generation. Review the output, model card and full licence before commercial use. The model's licence has use-based restrictions and does not independently clear third-party rights in the generated output. See the Comfy-Org model card at https://huggingface.co/Comfy-Org/stable-diffusion-1.5 and model file/hash details at https://huggingface.co/Comfy-Org/stable-diffusion-1.5/blob/main/v1-5-pruned-emaonly-fp16.safetensors.


Comfy Desktop may show its separate Comfy Agent panel. Comfy Agent chat requests use Comfy's online services and consume Comfy Credits; Agent 3.0 does not call that feature. Do not use Comfy Agent chat or Partner Nodes for this zero-spend workflow. The local image adapter calls only the local ComfyUI workflow API.


## Bounded local scene-image batches

generate_scene_images_local(project_path, scene_indices=None, ...) generates selected scenes or all manifest scenes sequentially on the local ComfyUI instance. One run is limited to 30 scenes, processes one image at a time, skips existing image files by default, rejects duplicate output paths, and stops on the first failure. Completed scene records are committed one at a time, so a failure response reports completed/skipped scenes and the failing scene for a safe retry. Re-running with the default skip_existing=true does not regenerate files that already exist. Set skip_existing=false only when intentionally replacing existing assets.

The tool returns progress, generated asset metadata and explicit incremental_cost=0 / hosted_fallback=false. A successful batch is not an editorial approval: every generated asset is still marked for human review and project rights confirmation is reset to false. Generation is deliberately sequential to keep VRAM use bounded on an 8 GB GPU. No batch is started automatically; the operator invokes the MCP tool for the selected project.


## Per-asset review and rights gate

The project stores a portable SQLite decision ledger in .agent3/asset_reviews.sqlite3. Visual approval and rights attestation are separate records, each bound to the image SHA-256. A changed image invalidates both decisions until reviewed again. Set intended_use in the manifest to monetized_youtube or noncommercial_youtube, then record a matching cleared rights attestation. The renderer may create a draft, but its approval-readiness report requires current visual approval and compatible rights clearance for every scene. Reviewer labels are operator-supplied and not authenticated; the ledger does not interpret licences or verify legal rights. Preserve the .agent3 directory when moving or backing up the project.

## Operator-selected RSS and Atom research discovery

`discover_research_feed_candidates_local(feed_urls_json, limit_per_feed=20)` fetches only the public RSS/Atom feed URLs explicitly supplied by the operator. It uses the bounded HTTP fetcher (public-address DNS pinning, redirect revalidation, standard ports, strict response-size and timeout limits) and parses RSS 2.0 or Atom entries into source candidates with publisher, publication time and retrieval provenance. Relative entry links are resolved against the feed URL and unsafe/non-HTTP links are rejected.

This is deliberately a constrained discovery step, not general web search, automatic feed discovery, competitor monitoring or claim verification. Feed entries are untrusted leads: review each source and its contents before adding evidence to the claim ledger. No paid search provider, hosted LLM or external generation service is used.

After discovery, `score_research_candidates_local(candidates_json, operator_ratings_json)` ranks the returned candidate objects while retaining each source ID, URL, publisher and publication date. The ratings object maps each `source_id` to the same four 0–10 estimates and optional risk value used by `score_editorial_topic_local`. Every candidate must have operator ratings; no automatic ratings are inferred from feed titles. This is the bridge from feed discovery into the editorial shortlist, not autonomous topic selection or fact-checking.

`rank_editorial_topics_with_channel_analytics(account_subject, channel_id, start_date, end_date, topics_json, limit=50)` combines an already-scored topic shortlist with the channel's read-only, date-range video performance. It matches meaningful words in candidate titles against historical video titles and reports the matched videos, median period views and a capped adjustment of at most one point. At least two matching videos are required before an adjustment is applied. The tool requires the separately consented YouTube Analytics scope.

This is a deliberately weak, transparent signal, not semantic topic understanding or a prediction. Period views are affected by impressions, publication age, traffic and other factors; the result does not establish why a video performed well or guarantee a new topic will perform similarly. Treat the ranked list as an additional review aid, not an autonomous publishing decision.

## Local editorial planning

- `score_editorial_topic_local(topic_json)` scores an operator-supplied topic using four explicit 0–10 estimates: audience demand (30%), channel fit (30%), evidence readiness (25%) and production feasibility (15%), with a small risk deduction.
- `plan_editorial_series_local(topics_json, max_per_series)` groups topics by operator-supplied series and ranks each group using the same score. Ties preserve input order.

These are transparent prioritisation aids only. Scores are not measured demand, audience research, trend signals, competitor monitoring, channel analytics or view/revenue forecasts. No external calls are made.


## Evidence-linked scene-plan export (library API)

The `youtube_agent.evidence_scene_plan.write_evidence_linked_scene_plan` helper
creates a separate JSON scene-plan file annotated with claim IDs and the latest
human review status from the SQLite claim ledger. Supply an explicit mapping
from scene IDs to claim IDs, plus the channel and project IDs. Claims that are
missing, outside the channel/project scope, or not currently reviewed as
supported are reported as blockers; the output is retained as a blocked draft.
The helper never infers which narration is factual, never changes claim
assessments, and never treats an unlinked scene as fact-checked. Human editorial
review remains required. This helper is currently a Python library API, not an
MCP tool.


Thumbnail composition is available through the `compose_thumbnail_local` MCP tool and `youtube_agent.publishing_assets.compose_thumbnail`: it uses local FFmpeg `drawtext` to add a title and optional kicker to an existing image. An optional local font file may be supplied. This is a draft-generation helper, not a publishing action; inspect the output before use.\n\nDesigned thumbnail templates are available through `compose_designed_thumbnail_local`. Select `bold`, `editorial`, `cinematic` or `minimal`, then choose a `top`, `bottom`, `left` or `right` text region. The `auto` position option analyses a low-resolution local FFmpeg edge map and scores the approximate full text footprint for each candidate region, including the wider centre-reaching left/right layouts. When the optional `vision` extra is installed (`pip install -e .[vision]`), local OpenCV adds a visual-prominence estimate based on local colour contrast and saturation, plus strong overlap penalties for detected frontal and profile faces (including mirrored profile searches). Overlapping face boxes are deduplicated. These are low-level visual heuristics, not semantic object recognition: they may miss important objects or favour visually prominent background detail. Without OpenCV, placement falls back to edge density. Inspect the composition before publishing. An optional local font can be supplied, otherwise a system font is discovered where available.

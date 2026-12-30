# YouTube Agent 3.0 — Roadmap

## Phase 0 — Architecture and scaffold
- [x] Define product scope, target users, modular architecture and autonomy policy.
- [x] Add MCP server scaffold, job store, policy module, tests and CI workflow.
- [x] Define mandatory zero-cost operating policy and paid-generation denial.

## Phase 1 — Reliable core
- [x] Local SQLite job model, idempotent creation and guarded transitions.
- [x] PostgreSQL job store, migrations and row-level security for jobs; tenant scoping is implemented across jobs, claims, experiments and audit/approval stores. RLS applies to jobs only; claims, experiments and audit/approval remain SQLite-backed, and tenant identity is static per deployment rather than authenticated caller identity.
- [ ] Distributed durable queue and production worker orchestration.
- [x] Local-session worker supervisors for Windows Task Scheduler and Linux systemd user services, with restart backoff and bounded Windows log retention (Linux logs use host journald policy); this is not production process orchestration.
- [x] Local single-host SQLite worker leases, heartbeat ownership checks, attempt-count fencing across worker restarts (including reused worker IDs), expired-lease recovery and bounded retry backoff; not a distributed queue.
- [x] Executable local worker dispatch with an explicit handler allow-list, persisted results, bounded retries and one-shot/continuous CLI modes; built-in dispatch supports local Ollama script drafting, scene planning, offline narration, whisper.cpp transcription, FFmpeg rendering and FFmpeg/FFprobe inspection. Full topic-to-video orchestration and production supervision remain open.
- [x] Append payload-free audit events for each handled worker attempt, including outcome, job kind, worker ID, safe error code and stale-lease conflicts; report whether audit persistence succeeded.
- [x] Persisted local workflow controller with idempotent script and scene planning, explicit script approval, optional local ComfyUI scene-image generation, per-scene visual and rights-ledger gates, offline narration, Whisper subtitle generation, FFmpeg rendering, passing-QA gate and final human review. The local worker advances active stages automatically; public upload/publication remain separate approval-gated operations.
- [x] Local append-only audit log and expiring exact-scope approval store (channel/job/action/scope-hash bound); production identity, distributed storage and tamper-evident export remain future work.
- [x] Read-only CLI status/doctor diagnostics, persisted workflow listing, job/lease queue snapshot (text/JSON) and documented local database selection; deployment configuration remains future work.

## Phase 2 — Research and editorial
- [x] Provider-neutral research source contract and operator-supplied metadata adapter; feed candidates remain unverified.
- [x] Bounded operator-selected HTTP(S) text and RSS/Atom retrieval with public-IP DNS validation, pinned connections, redirect revalidation, TLS hostname checks, byte/time limits and strict content-type/UTF-8 handling; selected-feed discovery is exposed as an MCP tool, not general web search or claim verification.
- [x] Constrained RSS/Atom candidate discovery from explicitly operator-selected feeds, with source metadata, publication dates, provenance and safe URL validation. General web/topic discovery, competitor monitoring, source-quality scoring, production network sandboxing and operational security review remain outstanding.
- [x] Topic scoring and series planning (local operator-supplied scoring implemented; automated topic discovery, trend signals and competitor monitoring remain future work).
- [x] Research-to-editorial handoff: rank discovered RSS/Atom candidates using explicit operator ratings while preserving source IDs and provenance; automatic ratings and truth assessment remain out of scope.
- [x] Analytics-informed editorial review: add a capped, explainable title-overlap signal from read-only date-range video performance; at least two historical matches are required, and the heuristic is not causal learning or a forecast.
- [x] Editorial-to-production handoff: start the existing approval-gated local workflow from one explicitly selected ranked topic and preserve its score, source provenance and analytics signal for review; automatic topic selection remains out of scope.
- [x] Local script drafting, channel style profiles, deterministic structured scene plans and an MCP export tool for explicit evidence-linked claim references. Script drafting remains model-generated and requires operator fact review; claim links are never inferred and truth assessment is not automated.
- [x] Claim ledger MVP: local-model verbatim candidate suggestions, operator-supplied source evidence, provenance hashes, explicit review history and fail-closed contradictory-evidence checks. Automated source retrieval, source-quality scoring and truth assessment remain future work.

## Phase 3 — Faceless production
- [x] Video project manifest and local asset validation.
- [x] FFmpeg assembly of still-image scenes with optional narration audio.
- [x] Local Ollama script-drafting adapter (loopback only; no cloud fallback).
- [x] Offline narration with macOS Speech, Windows System.Speech and eSpeak NG fallback.
- [x] Local single-scene and bounded sequential batch still-image generation via ComfyUI and a licence-tracked SD 1.5 checkpoint; technical image integrity/decode/aspect/provenance QA and local HTML contact sheets for human review implemented.
- [x] Deterministic script-to-scene planner, word-count timing and operator-reviewed visual prompts.
- [x] Approximate scene-boundary alignment to local Whisper SRT timestamps.
- [x] Continuous narration timeline and configurable FFmpeg loudness normalisation.
- [x] Configurable FFmpeg video/audio fade crossfades between scenes; transition overlaps are included in the narration timeline.
- [x] Offline English speech transcription to SRT using local whisper.cpp and the installed base.en model.
- [x] SRT sidecar attachment and optional subtitle burn-in using FFmpeg/libass.
- [x] Editable YouTube chapter timestamps, 1280x720 JPEG frame extraction, and local FFmpeg text-composed thumbnail drafts with optional operator-supplied font files. Review remains required.
- [x] Initial FFmpeg/FFprobe QA: stream presence, dimensions, duration, sustained black frames and silence.
- [x] Extended technical QA: clipping/near-clipping, integrated loudness and peak ceilings, plus SRT syntax, cue order, overlap and video-duration checks. Added opt-in local lexical narration-to-caption comparison with configurable word-error-rate threshold; semantic verification and proof of spoken-word accuracy remain future work.
- [x] Per-asset visual review and rights-attestation ledger with append-only history and SHA-256 stale-record invalidation; automated legal/licence interpretation remains out of scope.
- [x] Long-form (16:9), Shorts (9:16) and square (1:1) planning presets, plus reusable project-local channel visual-style profiles applied to scene prompts.
- [x] Local FFmpeg designed thumbnail templates (bold, editorial, cinematic and minimal), operator-selected text positions, local font discovery and automatic placement scoring approximate full text footprints using low-edge-density, optional local OpenCV colour-contrast/saturation saliency, and frontal/profile-face avoidance (including mirrored profile searches and overlapping-box deduplication). Semantic object recognition and reliable non-face object collision avoidance remain open.

## Phase 4 — YouTube integration
- [x] OAuth security design and fail-closed OS credential-vault foundation (account/channel-isolated; no plaintext fallback).
- [x] Desktop OAuth 2.0 authorization-code flow with PKCE, state-validated loopback callback, verified Google identity, least-privilege read-only scopes and refresh-token storage.
- [x] MCP sign-in, authenticated channel discovery, explicit channel selection, channel credential status/disconnect and in-memory access-token refresh tools.
- [x] Read-only YouTube channel metadata/statistics and recent-video MCP operations with channel-scoped credential refresh.
- [x] Read-only YouTube Analytics reporting with separately consented analytics scope and bounded report parameters.
- [x] Private/unlisted resumable upload with separate upload-scope consent, single-use exact file/metadata approval, interactive terminal confirmation, MCP execution, immutable source snapshots, OS-vault-backed resumable session persistence and server-offset reconciliation. Authenticated multi-user approval and non-production end-to-end validation remain.
- [x] Publishing/scheduling approval design documented in [PUBLISHING_APPROVAL_ADR.md](PUBLISHING_APPROVAL_ADR.md). Internal exact-scope approval, precondition, trusted-provenance, reconciliation and injected-callback orchestration primitives are implemented with mocked regression tests; a narrow `videos.update` transport validator is also implemented. These pieces are deliberately not connected to one another or to a user-facing publishing tool.
- [ ] Complete the publishing integration: connect the internal approval orchestrator to the YouTube transport, expose a guarded operator workflow, complete the ADR's negative-path/concurrency test matrix, and run owner-authorised non-production immediate-public and scheduled-publication validation. Keep public publishing unavailable until all gates pass.

## Phase 5 — Growth intelligence
- [x] Deterministic daily analytics summaries with weighted view duration, half-period comparisons and cautious investigation prompts.
- [x] Per-video audience-retention curves using YouTube Analytics `elapsedVideoTimeRatio` with `audienceWatchRatio` or `relativeRetentionPerformance`.
- [x] Per-video watch-time and average-view-duration snapshots (included in date-range video comparisons).
- [ ] Thumbnail impressions CTR: not exposed as a supported metric in the current YouTube Analytics API reporting surface; do not substitute ad-impression CTR.
- [x] Per-video date-range views/watch-time comparisons with video title and metadata enrichment.
- [x] Publication-month video cohorts with date-range views, estimated watch time and weighted average view duration.
- [x] Channel-level format comparisons using the official YouTube Analytics creatorContentType dimension (Shorts, video on demand, livestreams, stories and unspecified); aggregates by selected date range, not per-video format labels.
- [x] Local channel-scoped experiment registry with hypotheses, change descriptions, success metrics, baselines and append-only outcome notes; no automatic causal attribution.
- [x] Weekly channel reports for explicit date ranges, grouped by ISO week with partial-week flags, period summary, leading videos and cautious investigation prompts.

## Phase 6 — Public release
- [x] Initial security threat-model baseline documented in [SECURITY_THREAT_MODEL.md](SECURITY_THREAT_MODEL.md); independent security review remains outstanding.
- [x] Proposed trusted caller identity and tenant-authorisation requirements documented in [TRUSTED_CALLER_IDENTITY_ADR.md](TRUSTED_CALLER_IDENTITY_ADR.md); implementation, provider/transport selection and verification remain outstanding.
- [x] Trusted-principal value object and deny-by-default authorisation primitives added; shared mode remains disabled and MCP tool handlers are not yet principal-bound.
- [x] MCP SDK runtime pinned to 1.30.0 (patched release covering published SDK advisories) with FastMCP context-injection compatibility tests; unauthenticated server startup is restricted to local stdio.
- [x] Confirm local single-operator trust boundary: local stdio only, protected by the operating-system account and filesystem permissions; no hosted ingress or multi-user identity adapter is required for the intended deployment. Autonomous agent work runs under that local OS account; explicit human review/upload-approval gates remain in force.
- [ ] If a hosted/shared deployment is ever pursued, separately select and implement trusted ingress authentication, per-invocation principals and tenant/resource authorisation at every tool and side-effect boundary. This is not a blocker for the local deployment.
- [x] Operator-facing retention and deletion baseline documented in [DATA_RETENTION_AND_DELETION.md](DATA_RETENTION_AND_DELETION.md); automated project-scoped erasure and backup lifecycle management remain outstanding.
- [x] Local setup/operations guide and non-secret environment example documented, including optional PostgreSQL job-store configuration; Docker and production deployment guide remain outstanding.
- [ ] Full end-to-end workflow and live non-production YouTube validation; synthetic approved-upload pipeline, concurrent approval-claim and runtime FastMCP tool-registration tests are implemented. See [YOUTUBE_UPLOAD_VALIDATION.md](YOUTUBE_UPLOAD_VALIDATION.md) for the live-account procedure.
- [x] Initial versioned prerelease published (`v1.0.0-rc.1`; historical release notes describe the earlier feature set and are not current installation/status guidance).
- [ ] Stable versioned release after current release gates pass.
- [x] Contributor guidance in the repository root [CONTRIBUTING.md](../CONTRIBUTING.md); stable release publication remains outstanding.
- [x] Synthetic local demo workflow documented in [DEMO_WORKFLOW.md](DEMO_WORKFLOW.md); live YouTube upload and production validation remain separate release gates.

## Release criteria

Do not label production-ready until tests and CI pass, OAuth/token isolation is reviewed, uploads and reconciliation are tested, approvals and budgets are enforced, failures are observable/recoverable, data deletion is documented, and an end-to-end run succeeds on a non-production channel.

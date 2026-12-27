# YouTube Agent 3.0 — Roadmap

## Phase 0 — Architecture and scaffold
- [x] Define product scope and target users.
- [x] Define modular architecture and video lifecycle.
- [x] Define autonomy tiers and approval policy.
- [x] Add initial MCP server scaffold.
- [x] Add unit tests and GitHub Actions test workflow (first hosted run still to verify).

## Phase 1 — Reliable core
- [x] Initial job model and local SQLite persistence (single-machine development only).
- [ ] SQLite local development store; PostgreSQL production store.
- [ ] Durable queue, idempotency and retry policy.
- [ ] Durable audit log and exact-scope approval records (policy classification exists; approval service remains pending).
- [ ] CLI for local setup and diagnostics.
- [x] Initial unit test harness for policy and job-state transitions.

## Phase 2 — YouTube integration
- [ ] OAuth 2.0 connection flow with least-privilege scopes.
- [ ] Channel/video read operations.
- [ ] YouTube Analytics reporting.
- [ ] Upload as private/unlisted draft by default.
- [ ] Reconciliation, resumable upload and scheduling.
- [ ] Explicit publish approval UI.

## Phase 3 — Research and editorial
- [ ] Provider-neutral web research interface.
- [ ] Topic candidate scoring and competitor monitoring.
- [ ] Source ledger and claim-level citations.
- [ ] Brief, script and fact-check pipeline.
- [ ] Channel-specific style profiles.

## Phase 4 — Production adapters
- [ ] Narration provider interface.
- [ ] Image/video generation provider interfaces.
- [ ] Editing/rendering adapter and FFmpeg pipeline.
- [ ] Captions, chapters, thumbnail variants.
- [ ] Asset provenance and rights manifest.

## Phase 5 — Growth intelligence
- [ ] CTR and retention snapshots.
- [ ] Video cohort and format comparisons.
- [ ] Experiment registry and learning notes.
- [ ] Weekly channel report and recommendations.

## Phase 6 — Public release
- [ ] Security review and threat model.
- [ ] Documentation, sample config and deployment guide.
- [ ] Docker image and hosted deployment instructions.
- [ ] MCP compatibility tests with supported clients.
- [ ] Versioned releases and contribution guide.
- [ ] Demo channel workflow using synthetic/sample data.

## Release criteria

Do not label the product production-ready until it has:
- passing tests and CI;
- working OAuth and token isolation;
- tested resumable uploads and publish reconciliation;
- an enforceable approval engine;
- cost and quota controls;
- observable failures and recoverable jobs;
- documented data retention and deletion;
- a successful end-to-end test on a non-production channel.

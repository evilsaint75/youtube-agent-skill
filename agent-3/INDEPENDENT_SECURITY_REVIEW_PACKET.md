# Agent 3.0 ? Independent Security Review Packet

**Purpose:** provide an independent reviewer with a bounded, evidence-led review plan. This packet is not a security certification, penetration-test report, or claim that the open findings are resolved.

**Review target:** repository commit `ec802c3a29e678c92ff69b4a4519e07a954dd174` (or the newer `main` commit if review begins later). Record the exact commit reviewed and the review date.

## 1. System boundary and intended deployment

Agent 3.0 is currently a local, single-operator Python/MCP application. It uses local SQLite and project files, local media/model providers, Google Desktop OAuth, channel-scoped credential storage in the supported Windows credential vault, read-only YouTube API access, and exact-approval-gated private/unlisted uploads. It is not a hosted multi-user service, trusted multi-user authorisation system, distributed worker service, scheduled publisher, or public-publishing agent.

Primary entry points and review areas:

- `agent-3/mcp-server/server.py` ? MCP tool surface, transport startup, authorisation and side-effect boundaries.
- `agent-3/mcp-server/youtube_agent/google_oauth.py`, `oauth.py`, `credentials.py` ? OAuth state/PKCE, identity and scope validation, OS credential storage.
- `agent-3/mcp-server/youtube_agent/youtube_upload.py` and `upload_approval_cli.py` ? exact-file approval, expiry, one-time consumption, resumable upload and reconciliation.
- `agent-3/mcp-server/youtube_agent/security.py`, `research.py` ? URL validation, SSRF and redirect protections.
- `agent-3/mcp-server/youtube_agent/store.py`, `audit.py`, `jobs.py`, `claims.py`, `asset_reviews.py`, `experiments.py` ? persistence, tenant filters, audit and state boundaries.
- `agent-3/SECURITY_THREAT_MODEL.md` ? threat model and known limitations.
- `agent-3/TRUSTED_CALLER_IDENTITY_ADR.md` and `agent-3/PUBLISHING_APPROVAL_ADR.md` ? intended identity and approval architecture; distinguish proposed controls from implemented controls.
- `agent-3/DATA_RETENTION_AND_DELETION.md` ? storage, retention and deletion gaps.
- `agent-3/mcp-server/RELEASE_GATE_CHECKLIST.md` ? current evidence and release blockers.

## 2. Evidence available (not a substitute for independent review)

- CI workflow `.github/workflows/agent3-ci.yml` runs on Ubuntu and Windows, pins checkout/setup-python actions to immutable commit SHAs, and runs lint, compile, tests, dependency consistency, `pip-audit`, Bandit, wheel build and clean-environment CLI smoke tests.
- Latest completed CI for the reviewed documentation baseline: `https://github.com/evilsaint75/youtube-agent-skill/actions/runs/52784776696` (Ubuntu and Windows jobs passed).
- Windows local verification on 2026-12-30: Ruff passed; compileall passed; `pip check` passed; `pip-audit` reported no known vulnerabilities; Bandit reported no medium/high findings; pytest reported 896 passed, 7 skipped, 82.76% coverage.
- Two live private test uploads on the dedicated non-production channel were verified by owner-authorised YouTube API readback. The second reached `uploadStatus=processed`, `processingStatus=succeeded`, and `privacyStatus=private`. These do not test interrupted live transfer, live changed-file/metadata rejection, or replay of a consumed approval.
- Windows filesystem ACL checks on the inspected repository, database and backup paths found FullControl entries only for SYSTEM, local Administrators and the operator account. This was point-in-time and did not cover all host paths or remote backups.
- The active SQLite database and the identified pre-OAuth backup passed read-only integrity checks; a temporary restore-copy test passed. External backup systems and other operator-created copies were not inventoried.

## 3. Required independent review questions

### A. Authentication, authorisation and caller identity

- Verify OAuth issuer, audience, state, PKCE, nonce, subject binding, channel ownership and upload-scope enforcement in implementation, not just tests.
- Determine whether any caller-supplied channel ID can cross the authenticated account/channel boundary.
- Assess the local approval actor label: it is not a cryptographically authenticated human identity. Determine whether that is acceptable for the stated single-operator threat model and what compensating controls are required.
- Verify tenant scoping across every store and tool. PostgreSQL RLS currently applies to jobs only; other stores remain SQLite-backed.

### B. Credential and session security

- Independently inspect Windows Credential Manager/keyring behavior, ACLs, credential naming, account/channel isolation, token refresh, revocation and rotation.
- Verify refresh tokens and resumable session URLs cannot fall back to plaintext storage and are not emitted to logs, tool results, crash output or audit events.
- Verify disconnect cleanup, including credential and resumable-session deletion. Distinguish local deletion from remote Google OAuth grant revocation.

### C. Upload approval and side effects

- Trace the final upload side-effect boundary. Verify approval binds action, channel, job, exact file bytes/hash, metadata, expiry and one-time consumption.
- Review concurrency, atomic consumption, replay rejection, retry semantics, session URL confidentiality and server-accepted byte-offset reconciliation.
- Test interruption/resume against a real non-production upload; test changed bytes, changed metadata, expired approval and replay against a live session. Keep all test uploads private and never schedule or publish publicly.
- Verify uncertain provider responses cannot produce duplicate uploads or false success.

### D. Network, SSRF and local service boundaries

- Review DNS resolution, address classification, connection pinning, redirects, proxy behavior, IPv4/IPv6 handling, timeouts and response-size limits.
- Verify local model/provider endpoints are loopback-bound and cannot be abused to reach host or LAN services.
- Assess production sandboxing and egress restrictions. These are not currently a complete deployment control.

### E. Filesystem, media and subprocesses

- Review project-root enforcement, symlink/reparse-point behavior, archive extraction, temporary files, hostile filenames, decoder invocation and subprocess arguments.
- Assess FFmpeg, speech/model, ComfyUI and other local provider execution under least privilege and resource limits.
- Verify database, WAL/SHM, backup and project-media ACLs across all configured locations, not just the inspected repository tree.

### F. Audit, retention and deletion

- Assess whether application-level append-only audit is sufficient; it is not tamper-proof against host administrators.
- Review project-scoped deletion limitations and whether manual procedures can safely preserve unrelated projects.
- Inventory Windows File History, cloud sync, snapshots, removable media, external drives, crash dumps and operator-created copies before asserting deletion or backup completeness.
- Confirm bounded backup rotation and restore procedures; a restore must not reintroduce intentionally deleted data.

### G. Supply chain and release integrity

- Review dependency pins/ranges, transitive dependencies, action SHAs, CI permissions, artifact provenance and build reproducibility.
- `pip-audit` and Bandit run in CI, but signed/reproducible release artifacts and independent supply-chain review remain outstanding.

## 4. Findings format

For each finding, record:

1. Unique ID and title.
2. Severity and confidence (with rationale).
3. Affected commit, file and line/function.
4. Preconditions and reproducible evidence.
5. Security impact and realistic threat actor.
6. Recommended remediation and compensating controls.
7. Owner, target date and status (`open`, `accepted`, `fixed`, `retest-passed`).
8. Retest evidence and the exact commit reviewed.

Do not mark a finding closed solely because a unit test passes. Re-test the actual security boundary where feasible.

## 5. Explicit non-claims and release gate

This review packet does not assert production security, complete deletion, authenticated multi-user approval, trusted caller identity, complete host/backup inventory, or successful live interrupted-upload recovery. Do not create or publish a stable release tag until an independent reviewer has recorded findings, owners have resolved or explicitly accepted each finding, and no unresolved critical/high finding remains.

The reviewer should not need access to OAuth tokens, client secrets, refresh tokens, resumable session URLs, private keys, or private media. Do not request or include these in the review record.

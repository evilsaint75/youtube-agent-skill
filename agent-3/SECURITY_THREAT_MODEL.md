# YouTube Agent 3.0 — Security Threat Model (Initial Baseline)

**Status:** engineering baseline for review, not a completed independent security assessment.  
**Scope:** current local-first Agent 3.0 repository, including MCP tools, SQLite state, local media providers, research retrieval, approvals, Google OAuth and guarded private/unlisted YouTube upload. The proposed trusted caller identity and tenant-authorisation design contract is documented in [TRUSTED_CALLER_IDENTITY_ADR.md](TRUSTED_CALLER_IDENTITY_ADR.md); it does not represent implemented controls.

## Security objectives

1. Keep channel data, project assets, credentials and approvals isolated by owner and channel.
2. Prevent unapproved external side effects, especially uploads, scheduling and public publication.
3. Treat scripts, source pages, model output, media metadata and provider responses as untrusted input.
4. Preserve provenance and auditability without recording secrets or unnecessary personal data.
5. Fail closed when permissions, evidence, rights, scope or provider outcomes are uncertain.

## Assets to protect

- YouTube OAuth access and refresh tokens, client secrets and local credentials.
- Channel identifiers, private/unlisted video metadata and analytics.
- Scripts, research notes, source excerpts, generated media and project files.
- Approval records, audit history, job state and idempotency keys.
- Local machine resources and filesystem contents reachable by the agent.
- Integrity of published metadata and the mapping between approved assets and uploaded bytes.

## Trust boundaries

- Chat/UI and MCP client → MCP server.
- MCP server → local filesystem, SQLite and subprocesses (FFmpeg, whisper.cpp, eSpeak, ComfyUI).
- Agent → local model endpoints (for example Ollama).
- Research fetcher → operator-selected public internet hosts and redirects.
- Agent → Google OAuth, YouTube Data API and resumable upload endpoints (implemented with bounded requests; production validation remains outstanding).
- Local stdio MCP client → single-process server; the configured deployment tenant scopes jobs, claims, experiments and audit/approval records. This is logical data partitioning, not authenticated multi-user isolation.

## Threats and required controls

| Threat | Example | Required controls / current posture |
|---|---|---|
| Credential theft | Token or secret exposed in logs, files or tool output | Never request passwords; redact secrets; use PKCE/state-validated desktop OAuth and least-privilege scopes. Refresh tokens and resumable session URLs are stored only through an allowlisted OS credential vault; unsupported backends fail closed. Independent review of OS-vault behavior, revocation and rotation remains outstanding. |
| Cross-channel data access | A caller supplies another channel ID to read or mutate its records | Tenant filters and cross-tenant denial tests exist across the local stores; tenant keys are validated. The server uses a static per-deployment tenant value and does not expose a trusted caller principal. This is not multi-user authentication or channel-ownership authorisation. |
| Prompt/content injection | A fetched page or script instructs the agent to reveal secrets or publish | Treat retrieved/model text as data, never policy; separate instructions from content; require deterministic policy checks and exact human approval for external side effects. |
| SSRF and redirect abuse | Research URL resolves to localhost or redirects to private infrastructure | Existing fetch library validates public DNS answers, pins the connection, revalidates redirects and bounds time/bytes. Keep it operator-selected; do not expose as unrestricted MCP fetch. Operational sandboxing and independent review remain outstanding. |
| Malicious media/project files | Crafted file exploits a decoder or path traversal overwrites data | Restrict paths to project roots; validate file type/size; use patched media tools; run subprocesses with minimal privileges and resource limits; avoid processing untrusted assets on privileged hosts. |
| Command injection | User text becomes shell syntax | Use argument arrays, never shell interpolation; validate executable paths and arguments; tests must cover hostile filenames and prompt strings. |
| Approval replay or scope drift | Approval for one video reused for another or after asset replacement | Bind approval to exact channel/action/asset hash/destination and expiry; atomically consume upload approvals once, and allow retries only through the matching OS-vault resumable session. The local actor label remains unauthenticated; the approval ledger is a local single-process mechanism and is not tamper-proof against host administrators. |
| Duplicate/uncertain publication | Network timeout causes a second upload | Private/unlisted uploads use resumable session URLs stored in the OS vault, server-offset reconciliation and a completed-upload recovery path to avoid blind duplicate retries. Session persistence and transfer have synthetic CI coverage. Two non-production private uploads have completed and were verified through the owner-authorised YouTube API; live interrupted-transfer recovery, changed-file/metadata rejection and replay prevention remain outstanding. |
| Audit tampering or leakage | Operator edits history or logs include tokens | Append-only application history, restricted file permissions, redaction and integrity-protected off-host export for production. Current local audit store is not tamper-proof against host administrators. |
| Resource exhaustion | Huge media, long jobs or hostile redirects consume disk/CPU/network | Bound request sizes/timeouts, retries, concurrency, media duration and disk usage; enforce quotas and cancellation. |
| Supply-chain compromise | Dependency/action update introduces malicious code | Pin and review dependencies/actions, enable automated vulnerability checks, use minimal permissions and review release artifacts. The Agent 3.0 CI workflow pins `actions/checkout` and `actions/setup-python` to immutable commit SHAs and runs `pip-audit` and Bandit; reproducible signed release artifacts and independent supply-chain review remain outstanding. |
| Local model/provider compromise | A compromised local service returns hostile output or reads local data | Bind local services to loopback, isolate processes and directories, validate outputs and do not treat model output as trusted. |

## Security invariants

- No secret, token, password or private key is placed in prompts, source records, audit events or ordinary logs.
- No external side effect occurs solely because a model requested it.
- Public publication and scheduling require a fresh approval for the exact action and final asset/metadata.
- Research retrieval must not access loopback, private, link-local, multicast, reserved or otherwise non-public destinations.
- Every filesystem write is constrained to an explicit project/work directory.
- A failed or ambiguous provider response is not represented as success.
- Untrusted source text cannot change tool permissions, policy or approval state.

## Verification plan before production

1. Independent review of authentication, authorisation, tenant isolation, secret storage and deletion paths.
2. Threat-driven tests for path traversal, command injection, prompt injection, SSRF/DNS rebinding, redirect chains, oversized inputs and malformed media.
3. Production network sandboxing for retrieval and provider workers; egress allowlists where practical.
4. OAuth review: verify PKCE/state/issuer/audience/scope enforcement, OS-vault isolation, account/channel binding, revocation and token rotation against a non-production Google account.
5. Still outstanding: upload tests on a non-production channel covering resumable transfer, hash/metadata binding, timeout reconciliation, duplicate prevention and resulting privacy-state verification.
6. Verify approval enforcement at the final side-effect boundary, including stale/replayed approvals, concurrent claims, resumable retries and asset changes.
7. Document backup, retention, export and deletion; verify deletion from databases, object storage, logs and backups.
8. Review dependency and CI supply-chain controls; verify pinned action SHAs and dependency vulnerability scanning; add reproducible signed release artifacts.
9. Run an end-to-end security test on a clean, least-privileged deployment and record findings with owners and remediation status.

## Known limitations

This document is a baseline derived from the current repository design. It is not proof that every control is implemented, and it is not an independent penetration test or formal security sign-off. Desktop Google OAuth, channel-scoped credentials and read-only API access are implemented. Two live owner-visible private uploads have passed owner-API verification and reached successful processing while remaining private; full non-production failure/recovery validation remains outstanding. The current approval actor is an unverified local-terminal label, not authenticated operator identity. Tenant-scoped job, claim, experiment and audit/approval stores are implemented and covered by tests. PostgreSQL RLS currently applies to jobs only; the other stores remain SQLite-backed. Trusted production identity/authorisation, authenticated multi-user approval, distributed workers, production network isolation, tamper-evident audit export, scheduling and public publishing are not complete. Do not describe the project as production-secure until the verification plan is completed.

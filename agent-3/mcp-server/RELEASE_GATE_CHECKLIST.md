# Agent 3.0 Release Gate Checklist

This checklist separates repository-verifiable work from checks that require a human operator, an independent reviewer, or a real YouTube account. A green CI run is necessary but is not a production-readiness decision.

## 1. Automated repository checks

- [x] Run the complete Ubuntu and Windows CI matrix on the current main commit (run 52779866244).
- [x] Confirm lint, compile, dependency consistency, MCP runtime registration, tests and wheel build all pass on Ubuntu and Windows.
- [x] Confirm `pip-audit` reports no known dependency vulnerabilities and Bandit reports no unresolved medium/high findings on Ubuntu and Windows.
- [x] Review the complete hardening and validation diffs; confirm no secrets, local data, generated media or credentials are committed.
- [x] Build and install the wheel in a clean Python 3.11+ environment and run CLI smoke checks on Ubuntu and Windows.
- [x] Confirm the release notes describe only capabilities present in the release commit.

## 2. Local operator security

- [ ] Complete independent review of the threat model and verify all host accounts, filesystem ACLs, keyring configuration and backup locations.
- [x] Inspect the connected Windows validation host's repository root, MCP server directory, default SQLite database and database directory ACLs. The observed ACL entries grant FullControl only to SYSTEM, local Administrators and the current operator; no broad Users/Everyone entry was present. This is a point-in-time inspection, not a review of every project or backup path.
- [x] Confirm the active Python keyring backend on the Windows validation host is `keyring.backends.Windows.WinVaultKeyring`. This identifies the configured backend; it does not independently verify Credential Manager ACLs, backup exposure or remote revocation.
- [x] Verify the server startup guard accepts `stdio` and rejects `sse`, `streamable-http`, `http` and `authenticated_shared` mode in a direct Windows check. The source defaults to `stdio` and fails closed for network transports.
- [ ] Inspect the actual external MCP client launch configuration and verify it invokes this server only through stdio; repository source checks cannot establish the operator client configuration.
- [x] At the 2026-12-30 host inspection time, no Agent 3 process and no Python-owned TCP listening socket were present. This is a point-in-time observation only; it does not prove the server launch configuration is restricted to stdio.
- [ ] Independently verify OAuth refresh tokens and resumable session URLs remain in the supported OS credential vault; verify no plaintext fallback or secret logging.
- [x] Confirm the YouTube upload scope is separately consented and upload approval is exact, expiring and single-use. The 2026-12-30 second live run verified the upload scope on the selected channel and recorded a one-time approval bound to the exact file hash, channel, job and metadata, with a 15-minute expiry.
- [x] Inventory SQLite/database and backup files inside the repository tree. The MCP data directory contains `agent3.sqlite3`, `agent3.sqlite3.pre-oauth-setup.bak` and their `-wal`/`-shm` sidecars. Both database files passed read-only SQLite `PRAGMA integrity_check`; the active database contains 15 tables and the pre-OAuth backup contains 5. A temporary restore-copy made from the backup with SQLite backup API also passed `integrity_check` and was removed automatically. The database, backup, sidecars, media validation files and approval helper files inherit ACLs granting FullControl only to SYSTEM, local Administrators and the current operator; no broad Users/Everyone entry was present.
- [ ] Complete the retention review: this inventory does not cover Windows File History, cloud sync, snapshots, removable media or operator-created copies. Confirm whether additional project/database files exist outside the repository and set a bounded backup rotation.

## 3. Non-production YouTube validation

Use a channel explicitly designated for testing. Never use a production channel or publish a public video during this validation.

- [x] Connect the test Google account and verify the selected channel identity.
- [x] Verify read-only channel and video metadata access.
- [x] Verify upload-scope consent is separate from default sign-in.
- [x] Upload harmless test assets as **private** on the dedicated non-production channel, using the exact-hash approval workflow. Two live uploads are recorded in `../YOUTUBE_UPLOAD_VALIDATION.md`; the 2026-12-30 second upload reached `uploadStatus=processed` and `processingStatus=succeeded`.
- [x] Verify the resulting video IDs, owning channel, metadata and private privacy state through the owner-authorised YouTube API. Both validation videos remain private.
- [ ] Exercise an interrupted upload and resume/reconcile it from the server-accepted byte offset.
- [ ] Verify changed source bytes or changed metadata invalidate the approval against a live upload.
- [ ] Verify a second attempt cannot replay a consumed approval against a live upload.
- [x] Disconnect the test channel during the first validation and confirm its stored refresh credential is cleared. No session index existed; zero session entries needed deletion. The channel was subsequently reconnected with fresh operator consent for the second validation; its credential is currently retained for further testing.
- [x] Record the test date, software commit, test channel identity (do not record secrets), results and any failures.

Synthetic CI coverage exists for interruption reconciliation, changed-file/metadata rejection, one-time approval/replay rejection and cleanup ordering. It does not replace the outstanding live failure/recovery checks.

Public publishing and scheduling remain deliberately unavailable. Do not work around that restriction by changing the privacy status manually through an unreviewed code path.

## 4. Data deletion and recovery

- [ ] Follow `../DATA_RETENTION_AND_DELETION.md` for operator-managed project and database deletion.
- [ ] Confirm project media, manifests, sidecars, generated outputs, local model caches and backups are included in the operator's retention plan.
- [ ] Confirm deletion of credentials and resumable upload session references after disconnect.
- [ ] Test backup restoration before treating backups as a recovery control.
- [ ] Automated project-scoped erasure and backup lifecycle management are not yet implemented; do not claim complete erasure until every copy is accounted for.

## 5. Independent review and release decision

- [ ] Obtain an independent security review of OAuth/token isolation, approval lifecycle, local network boundaries, SSRF protections, filesystem handling and dependency supply chain.
- [ ] Resolve or explicitly accept each finding with a documented owner and rationale.
- [ ] Confirm no unresolved critical/high findings remain.
- [ ] Confirm all non-production validation evidence is attached to the release record.
- [ ] Only then create and publish a stable version tag and release.

## Current boundary

The current product is a local single-operator prototype with read-only YouTube integration and exact-approval-gated private/unlisted uploads. It is not a hosted multi-user service, distributed worker platform, scheduled publisher or public-publishing agent. A passing CI run does not close the live-account, independent-review or deletion-lifecycle gates above.

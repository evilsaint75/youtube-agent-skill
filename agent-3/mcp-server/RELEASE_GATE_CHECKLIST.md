# Agent 3.0 Release Gate Checklist

This checklist separates repository-verifiable work from checks that require a human operator, an independent reviewer, or a real YouTube account. A green CI run is necessary but is not a production-readiness decision.

## 1. Automated repository checks

- [x] Run the complete Ubuntu and Windows CI matrix on the exact release commit `50c2393b282cec19ace01286e5a4451aab4200ea` (run 52776912573).
- [x] Confirm lint, compile, dependency consistency, MCP runtime registration, tests and wheel build all pass on Ubuntu and Windows.
- [x] Confirm `pip-audit` reports no known dependency vulnerabilities and Bandit reports no unresolved medium/high findings on Ubuntu and Windows.
- [x] Review the complete hardening and validation diffs; confirm no secrets, local data, generated media or credentials are committed.
- [x] Build and install the wheel in a clean Python 3.11+ environment and run CLI smoke checks on Ubuntu and Windows.
- [x] Confirm the release notes describe only capabilities present in the release commit.

## 2. Local operator security

- [ ] Review the threat model and verify the actual host account, filesystem ACLs, keyring backend and backup locations.
- [ ] Confirm the MCP server is started only over local stdio. Do not expose it through an unauthenticated network transport.
- [ ] Confirm OAuth refresh tokens and resumable session URLs remain in the supported OS credential vault; verify no plaintext fallback or secret logging.
- [ ] Confirm the YouTube upload scope is separately consented and upload approval is exact, expiring and single-use.
- [ ] Review project, audit, approval, claim and experiment database files for permissions and backup/retention policy.

## 3. Non-production YouTube validation

Use a channel explicitly designated for testing. Never use a production channel or publish a public video during this validation.

- [x] Connect the test Google account and verify the selected channel identity.
- [x] Verify read-only channel and video metadata access.
- [x] Verify upload-scope consent is separate from default sign-in.
- [x] Upload a harmless test asset as **private**, using the exact-hash approval workflow.
- [x] Verify the resulting video ID, owning channel, metadata and private privacy state in YouTube Studio/API.
- [ ] Exercise an interrupted upload and resume/reconcile it from the server-accepted byte offset.
- [ ] Verify changed source bytes or changed metadata invalidate the approval.
- [ ] Verify a second attempt cannot replay a consumed approval.
- [x] Disconnect the test channel and confirm its stored refresh credential is cleared. No session index existed; zero session entries needed deletion.
- [x] Record the test date, software commit, test channel identity (do not record secrets), results and any failures.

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

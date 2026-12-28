# Data Retention and Deletion Policy

**Status:** operational baseline for the current local-first prototype. This document does not claim that every deletion pathway is automated or that backups, host snapshots, or third-party systems are centrally managed.

## 1. Principles

- Collect and retain only data needed to operate, review, troubleshoot, or audit a creator workflow.
- Keep project data on the operator-controlled host by default.
- Never store passwords, OAuth tokens, client secrets, private keys, or other credentials in prompts, source records, ordinary logs, or audit event payloads.
- Make retention periods configurable and document the owner responsible for each storage location.
- Treat deletion as incomplete until all known active copies and relevant derived data have been considered.
- Do not promise deletion from systems the operator or project does not control.

## 2. Data categories and recommended defaults

These are recommended starting limits, not claims about automatic expiry in the current implementation.

| Data category | Examples | Recommended retention |
|---|---|---|
| Active project content | Scripts, scene plans, source notes, media, subtitles, thumbnails | While the project is active; delete or archive within 90 days after project closure unless the operator chooses otherwise |
| Generated/intermediate media | Temporary renders, extracted frames, model outputs | Delete after final QA and export; retain only assets needed for reproducibility |
| Research material | Operator-entered URLs, metadata, excerpts, evidence snapshots | While claims are under review; review at project closure and remove material no longer needed |
| Claim and asset review records | Claim decisions, rights attestations, asset hashes | Retain with the project while it is active; retain only as long as needed for the operator's documented editorial/legal accountability purpose |
| Job state and operational audit | Work-item state, transition events, worker diagnostics | Recommended 90 days after job completion, unless needed to investigate an incident |
| Application and host logs | Error and diagnostic logs | Recommended 30 days; redact secrets and avoid recording source contents |
| Credentials and tokens | Future YouTube OAuth refresh/access tokens | Not yet implemented. When added, store separately in an OS-backed or encrypted secret store, with revocation and rotation procedures; never put them in project exports |
| Backups and snapshots | Database backups, filesystem snapshots | Define a bounded rotation schedule; document that deleted data may persist until the relevant backup expires |

The operator should shorten these periods where practical and extend them only for a documented purpose.

## 3. Current prototype storage

Agent 3.0 currently uses local SQLite and project-local files. It is not a hosted multi-tenant service. Exact locations depend on the operator's configuration and invocation; consult the MCP server configuration and project manifest rather than assuming one global data directory.

Before deleting a project, stop its worker/processes and make a deliberate backup if one is required. Then remove the project directory and any separately configured SQLite database, WAL/SHM sidecar files, exported contact sheets, rendered outputs, temporary media, and operator-created copies. If multiple projects share a database, do not delete the whole database to remove one project; use a reviewed project-scoped procedure or retain the database until a supported scoped deletion operation exists.

The current local audit history is append-only at the application layer. It is not tamper-proof and does not currently provide a complete, verified per-project erasure workflow. Do not edit SQLite tables manually while the application is running. Preserve records subject to a legitimate hold or incident investigation, and document any exception.

## 4. Deletion procedure

1. Identify the project, owner, database path, project root, exports, and any configured backup locations.
2. Stop the MCP server and worker processes that may still write to those locations.
3. Confirm whether a legal, contractual, or incident-response hold applies.
4. Export only records that the operator is entitled and intends to retain; keep the export in a restricted location.
5. Remove the project files and generated derivatives, including temporary files and contact sheets.
6. Remove project-specific records from the local database using a supported application procedure. If no supported scoped deletion exists, do not improvise destructive SQL; document the limitation and use a carefully verified database recreation/migration plan that preserves other projects.
7. Remove relevant exports and rotate/expire backups according to the documented backup schedule.
8. Check for copies in sync folders, OS backups, removable drives, crash dumps, and manually shared locations.
9. Record completion, exceptions, date, and the responsible operator without copying deleted content into the deletion record.

## 5. Future YouTube integration

When OAuth and YouTube API integration are implemented, the release must define:
- Per-user and per-channel token isolation, encrypted storage, access controls, revocation, and rotation.
- How channel metadata, video metadata, analytics snapshots, upload sessions, and reconciliation records are retained.
- How to revoke credentials and delete locally stored account data when an operator disconnects.
- Which information remains in YouTube/Google systems and is therefore outside this project's deletion control.
- How deletion requests interact with audit, abuse prevention, legal holds, and backups.

Do not imply that deleting a local project deletes a YouTube video or removes data held by Google. Remote deletion must be a separate, explicitly authorised operation.

## 6. Security and verification

- Restrict filesystem and database permissions to the operator account.
- Keep secrets out of source control, logs, diagnostics, test fixtures, and project archives.
- Test deletion against disposable sample projects before using it on valuable data.
- Verify that no active process recreates deleted files.
- Document backup expiry and restore behaviour; a restore must not silently reintroduce data that was intentionally deleted.
- Review this policy before enabling multi-user hosting, cloud storage, OAuth, analytics collection, or public release.

## 7. Known gaps

The current prototype does not provide a complete automated retention scheduler, project-scoped erasure command, backup lifecycle manager, OAuth token deletion flow, or verified deletion from third-party services. These are release-readiness gaps, not features to infer from this policy. Until they are implemented and tested, operators remain responsible for storage locations and deletion execution.

# Publishing and Scheduling Approval ADR

**Status:** accepted design; implementation and live validation are not complete.  
**Scope:** the future transition of an already-uploaded YouTube video from private to public, or from private to scheduled publication.  
**Current behaviour:** private/unlisted resumable upload only. No publishing or scheduling tool is enabled.

## Context

The current upload path is intentionally narrow. It uploads a file using a resumable session, binds approval to the channel, job, file hash, metadata and privacy state, and stores the session URL as a sensitive OS-vault capability. It does not update an existing video after upload.

Enabling `public` in the upload metadata validator would be unsafe and incomplete. The existing approval action is `upload_private`; its scope explicitly contains `scheduled_at: null`; and the transfer result does not establish the final state of a separately updated video. Publishing must therefore be a distinct operation with its own approval and reconciliation.

## Decision

Implement publishing only as a separate, post-upload state transition. Do not add public or scheduled states to the existing upload primitive.

### 1. Preconditions

A publishing request must identify:

- the authenticated Google account subject and exact selected channel;
- the exact YouTube video ID returned by the completed upload;
- the expected current privacy state, which must be `private`;
- the complete proposed title, description, tags and category if metadata will change;
- the intended final state: `public` now, or `private` with a valid future `publishAt` timestamp;
- the exact operator-reviewed project/job reference.

The tool must read the video from YouTube immediately before requesting approval and verify that its `snippet.channelId` matches the selected channel. It must reject missing, deleted, inaccessible, already-public, or wrong-channel videos. A caller-supplied channel ID is not proof of ownership.

### 2. Approval scope

Use a new action name, distinct from `upload_private`, such as `publish_video`. The canonical approval scope must include:

- channel ID, account subject and video ID;
- expected current privacy state and the observed current resource fingerprint;
- target privacy state;
- exact UTC `publishAt` timestamp (null only for immediate public publication);
- complete resulting snippet metadata, including title, description, tags and category;
- any declared made-for-kids setting;
- job/project ID and a unique operation/idempotency ID.

Changing any field, including the schedule timestamp or metadata, requires a new approval. Approval must expire, be single-use, and be atomically reserved/consumed using the existing approval lifecycle. The confirmation phrase must identify the video and the irreversible/public nature of the action, not merely repeat an upload hash.

### 3. State transition

The initial implementation must support only:

- `private -> public` for immediate publication; and
- `private -> private + publishAt` for a future scheduled publication.

Do not permit `unlisted -> public` or edits to an already-public video in the first release. Do not silently reschedule or retry a changed operation.

Immediately before the side effect, re-read the video and compare its channel, privacy, metadata and relevant status against the approved precondition. If the resource changed, stop and require a fresh review. Apply the exact approved update using a fixed Google API origin and a strict `videos.update` request allow-list. Never accept arbitrary URLs, API resource names, or raw request bodies from tool arguments.

For scheduled publication, validate a timezone-aware timestamp, normalize it to UTC, require a meaningful future lead time, and use the YouTube API's documented `publishAt` semantics. The video must remain private until YouTube publishes it. Do not claim that scheduling succeeded solely because the update request returned successfully: read the resource back and report the actual returned privacy state and `publishAt`.

### 4. OAuth scope and API semantics

The current YouTube Data API `videos.update` reference lists these accepted scopes:

- `https://www.googleapis.com/auth/youtube`
- `https://www.googleapis.com/auth/youtubepartner`
- `https://www.googleapis.com/auth/youtube.force-ssl`

The existing `youtube.upload` scope is **not** listed for `videos.update`; an upload grant must never be treated as publishing permission. For the local desktop client, use the specifically requested `youtube.force-ssl` scope for the first implementation, after a separate explicit operator consent action. This is still a broad permission (it includes editing and permanently deleting YouTube videos, ratings, comments and captions), so explain that breadth in the consent prompt. Do not silently broaden existing credentials. Preserve default read-only sign-in and the separate upload consent path.

The official `videos.update` contract also has important destructive defaults: when updating the `status` part, omitted writable fields such as `embeddable`, `license` and `publicStatsViewable` are reset to defaults. The implementation must read the complete current status, preserve supported writable values in the update body, and compare the exact precondition again immediately before the write. It must not send arbitrary status fields or silently change unrelated settings.

YouTube documents `status.publishAt` as settable only while a video is private and has never been published. A scheduling update must explicitly include `status.privacyStatus = private`, even when it is already private. A timestamp in the past publishes immediately, so reject timezone-naive, past and insufficiently-future timestamps before approval and again before the side effect. The API response must be read back and checked; a successful HTTP response alone is not proof of the intended state.

These requirements were checked against the official [videos.update method](https://developers.google.com/youtube/v3/docs/videos/update), [Video resource](https://developers.google.com/youtube/v3/docs/videos), and [OAuth scope guidance](https://developers.google.com/youtube/v3/guides/authentication). Re-check them when implementation begins because Google API behaviour can change.


### 4a. Proving that a video has never been published

Do not infer first-publication eligibility from `status.privacyStatus = private`, an absent `status.publishAt`, or `snippet.publishedAt` in isolation. The current Video resource reference says `snippet.publishedAt` is output-only and, for a video that has never been published (including private and unlisted uploads), represents its creation/upload time. That field therefore is not a standalone boolean history flag.

For videos created by this agent, scheduling eligibility must be backed by a durable, channel- and video-bound upload provenance record created from the successful private-upload response. Preserve the initial `snippet.publishedAt` value, video ID, channel ID, account subject, upload operation ID, and upload audit reference. Before scheduling, read the video again and require that its current `snippet.publishedAt` still exactly matches the trusted initial value, that the current privacy state is private, and that there is no existing scheduled `publishAt`. Any mismatch, missing provenance, or ambiguous history must fail closed. A private video that was previously public and later made private should have a publication timestamp distinct from its original upload timestamp; the comparison is a consistency check against the agent's own trusted baseline, not a substitute for provenance.

For videos not uploaded and tracked by this agent, the API read response does not provide enough trustworthy history to prove the never-published condition. Do not offer scheduling for those videos in the first implementation. Immediate private-to-public publication may use a separately approved transition, but it must still require the normal exact-channel and exact-resource preconditions.

The upload implementation now records an append-only provenance row after a verified private upload, provided the upload audit event was also persisted and YouTube returned a timezone-qualified `snippet.publishedAt`. The side-effect-free `publishing.py` module also builds a canonical exact-scope approval payload: it hashes the account subject, binds tenant/channel/video/job/operation identity, records the complete projected pre-transition resource fingerprint, and includes the target privacy state and normalized UTC schedule. The builder first applies the same fail-closed transition validation used for update-body construction. Unit tests verify identity and resource changes produce different scopes and invalid transitions cannot reach approval. The generic `AuditApprovalStore` now has regression coverage proving that a `publish_video` approval is isolated from private-upload approval, tenant/channel/action/schedule mismatches do not authorize it, and exact-scope approvals can be reserved and consumed once without replay. Reservation finalization also re-checks the approval request's own expiry, not just the reservation lease, so an approval that expires during a live lease cannot be consumed. These tests exercise the existing generic approval store using a publication-shaped scope; the new `request_publish_approval` and `reserve_publish_approval` adapters now connect the scope builder to the existing local approval store for request and exact-scope reservation. The reservation adapter also re-validates scheduled `publishAt` values as canonical UTC timestamps with the minimum future lead time, rather than trusting a caller-supplied approval-scope dictionary. Tests cover timezone-naive, non-canonical, past and too-soon schedule values. The operator decision still uses the store's generic decision method; finalization uses its expiry-checked one-time reservation method. A separate side-effect-free `validate_publish_precondition` helper now models the mandatory last-moment gate: it verifies the authenticated account subject hash, exact channel/video IDs, complete projected resource fingerprint, private precondition, and still-valid exact schedule before returning the narrow status body. Tests exercise identity, account, metadata, privacy and schedule drift. A separate `require_trusted_schedule_provenance` gate now requires an exact tenant/account/channel/video match to immutable private-upload provenance, including the original `snippet.publishedAt` and verified upload audit reference, and rejects changed timestamps, non-private state or existing schedules. Tests cover the trusted path and tenant/account/timestamp/privacy mismatches. A side-effect-free `classify_publish_reconciliation` helper also classifies a fresh post-error read as exact target completed, exact original precondition unchanged, or manual intervention. It requires the non-status resource projection to remain identical to the approved baseline; the unchanged classification is explicitly not retry authorization, because approval expiry and reservation validity must be checked separately. Tests cover immediate and scheduled targets, unchanged preconditions, missing resources and third-state/identity/metadata drift. An injected-callback `execute_publish_transition` coordinator now exercises the intended one-attempt flow: fresh precondition read, exact scope validation, one update callback, mandatory read-back, and reconciliation. It never retries, even when the first update raises an ambiguous network error; an unchanged state is returned for manual intervention rather than automatic replay. Mocked tests cover successful read-back, ambiguous update with target applied, unchanged state, precondition drift and failed read-back. The coordinator is not connected to the YouTube API client or a user-facing tool. A separate `update_video_status` transport primitive now builds only a fixed-origin `PUT videos?part=status` request, requires the explicitly supplied `youtube.force-ssl` granted scope, validates the narrow status body, disables redirects, bounds the response, sanitizes transport errors and checks the returned video ID. For scheduled private updates, the transport also parses the canonical UTC timestamp and rejects values less than ten minutes ahead of its current UTC clock immediately before opening the request; tests cover expired, too-soon and valid future schedules. Mock tests verify exact URL/method/body, rejection of upload-only scope before network access, invalid body shapes, identity mismatch and sanitized failures. Additional negative tests require a valid, canonical UTC schedule for private scheduled updates and make malformed reconciliation read-backs fail closed. This transport is not called by the coordinator and is not connected to any user-facing tool. The caller must still obtain and reserve explicit approval, check the granted OAuth scope and (for schedules) verify trusted provenance before invoking it. This remains a local approval workflow only, with no YouTube API write connected. No YouTube API write is connected. The record is bound to tenant, hashed account subject, channel, video, job and deterministic upload operation ID. Before inserting, storage verifies that the referenced append-only audit event exists and matches the same tenant, channel, job and video, with the exact private-upload action and `uploaded_verified` outcome. Duplicate matching writes are idempotent and conflicting writes fail closed. The integration test exercises this successful path and verifies that an unverified upload receives no provenance. Missing timestamps, audit failures and provenance-write failures leave the upload complete but unschedulable. This closes the persistence prerequisite for tracked private uploads; scheduling itself remains unimplemented, and the full negative-path and non-production validation matrix below is still required.

### 5. Failure and reconciliation

Treat the update request as a side effect with an ambiguous-outcome failure mode. If the network fails after sending the update, do not blindly replay it. Re-read the exact video and reconcile the observed state against the approved target:

- exact target state observed: record the operation as completed;
- exact precondition still observed: stop and require operator reconciliation; the first implementation never automatically retries a publication update, even when the approved precondition remains unchanged;
- any third state, missing video, wrong channel, changed metadata, or expired approval: stop and require operator intervention.

Audit events must contain operation ID, video ID, channel ID, approved scope hash, observed transition and outcome, but never access tokens, refresh tokens, or resumable session URLs.

### 6. Tests required before enabling

- approval mismatch for every scope field, including timestamp, metadata, account and video ID;
- expired, rejected, replayed and concurrently claimed approvals;
- wrong-channel, deleted, inaccessible, already-public and externally modified video;
- invalid, timezone-naive, too-soon and past schedule timestamps;
- request body and API-origin allow-list enforcement;
- API success followed by read-back mismatch;
- ambiguous network failure with reconciliation (no blind duplicate side effect);
- token scope denial before any API request;
- mocked end-to-end upload-private -> approve-publish -> update -> verify workflow;
- live owner-authorised non-production channel test for immediate public and scheduled publication, with an explicit cleanup procedure and no production channel.

## Consequences

This design keeps upload approval and publication approval independent. A private upload is not consent to make the video public. Scheduling and public publishing remain unavailable until the implementation, test matrix, scope review, and non-production validation above are complete. No existing privacy restriction should be relaxed as a shortcut.


### 7. Local approved-transition orchestration status

A further injected-callback boundary, `execute_approved_publish_transition`, now joins the local exact-scope approval store to the one-attempt coordinator. It requires the explicit `youtube.force-ssl` grant, reserves the exact approved scope, performs a preflight resource read and full scope revalidation, checks immutable private-upload provenance for scheduled publication, then delegates to the single-attempt/read-back coordinator. A verified target finalizes and consumes the reservation. Failures proven to occur before a write release it; any outcome after the update callback may have run retains the reservation for manual reconciliation so an ambiguous publication cannot be replayed. Mock tests cover successful consumption, ambiguous outcome lockout and rejection of upload-only OAuth scope.

This is still an internal orchestration primitive only. It accepts injected read/update callbacks and does not obtain credentials, call the YouTube transport, expose an MCP publication tool, or perform a live channel operation. The transport and orchestrator remain deliberately disconnected pending the independent security review and owner-authorised non-production validation. The ADR's required test matrix and release gates remain in force.


The approved-orchestration test suite now also exercises the scheduled path end to end with a local store: it records a verified private-upload audit event and immutable provenance, obtains a separate exact-scope schedule approval, verifies the trusted original upload timestamp during preflight, applies one mocked private-with-publishAt transition, and consumes the approval only after exact read-back. A paired negative test confirms that an otherwise approved schedule with no trusted upload provenance is stopped before the update callback and its proven pre-write reservation is released. These remain mocked repository tests, not live YouTube scheduling validation.

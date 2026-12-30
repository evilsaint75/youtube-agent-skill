# YouTube Agent 3.0 — Non-production upload validation

**Purpose:** validate the guarded private/unlisted upload path against a real Google account and a channel explicitly designated for testing.

**Status:** two live private-upload smoke tests have completed successfully on the dedicated non-production channel. Both videos were verified through the owner-authorised YouTube API; the second reached `uploadStatus=processed` and `processingStatus=succeeded`. Both assets remain private. The successful upload path and local credential cleanup were exercised; the channel was subsequently reconnected with fresh operator consent for the second test. Interrupted-transfer recovery, changed-file/metadata rejection and replay prevention have automated synthetic-response coverage; they have not yet been exercised against a live interrupted session. CI does not contact YouTube.
## Recorded live result (2026-12-30)

- The verified private upload was initiated on 2026-12-28 using software commit `390447cace0da57156b28357f941b53c8ff40e1a`.
- The target was the operator-designated non-production channel. Its identity was checked against the authenticated owner API; the exact channel ID, video ID and file hash remain in the operator-local audit store and are intentionally omitted here.
- The local audit records an exact-scope approval, interactive terminal confirmation after Google OIDC sign-in, one-time approval consumption and a completed private upload.
- On 2026-12-30, the stored OS-vault credential was refreshed and the owner API readback matched the approved channel, title, description, tags, category, made-for-kids declaration and private visibility. YouTube reported `uploadStatus=processed` and `processingStatus=succeeded`.
- The completed job has no remaining resumable-session capability or channel-index entry in the OS vault. The video remains private; no public publication or schedule was created.
- After validation, `disconnect_google_channel` removed the selected channel refresh credential from the OS vault. No resumable session index existed; zero session entries needed deletion. The Google OAuth grant itself was not remotely revoked.
- This confirms the successful upload path and local disconnect cleanup. Live interruption/resume, source or metadata mutation and replay attempts against a second YouTube upload remain outstanding.

## Preconditions

- Use a dedicated test channel that you control. Do not use a production channel or valuable content.
- Enable **YouTube Data API v3** in the Google Cloud project associated with the OAuth client.
- Create a Google OAuth **Desktop app** client ID. The desktop PKCE flow does not use a client secret.
- Configure the local environment variable `YOUTUBE_AGENT_GOOGLE_CLIENT_ID` with the client ID. Do not put credentials in Git, issue comments, logs or chat.
- Install Agent 3.0 and its dependencies on the desktop where the supported OS credential vault is available. Headless/unsupported keyring environments must fail closed.
- Set `YOUTUBE_AGENT_DB` to the same local SQLite path for the MCP server and approval CLI.

## First connection

1. Start the Agent 3.0 MCP server locally.
2. Invoke `connect_google_account(include_upload=True)`. This is an explicit request for the YouTube upload scope; the default connection does not request it.
3. Complete the Google browser consent flow. Confirm that the account shown in the browser is the dedicated test account.
4. Review the returned authenticated channel list and select only the intended test channel with `select_google_channel(account_subject, channel_id)`.
5. Confirm the channel credential status with `google_channel_status(account_subject, channel_id)`. Do not continue unless the upload scope is shown and secure OS-vault storage succeeded.

## Private upload smoke test

The completed live smoke test confirms that an approved private upload can be read back by the channel owner and that YouTube reports the requested private state. It does not establish the full acceptance criteria below, particularly interruption/recovery and duplicate-prevention behavior.

1. Prepare a small, original, non-sensitive MP4. Keep a local copy for verification.
2. Choose a unique job ID and the exact metadata to upload. Use `privacy_status=private`; do not choose public or schedule anything.
3. Create the approval using the local interactive command, with the same channel, job ID, file path and metadata that will be passed to MCP:

   ```bash
   youtube-agent3-approve-upload \
     --db "$YOUTUBE_AGENT_DB" \
     --channel-id "YOUR_TEST_CHANNEL_ID" \
     --job-id "nonprod-upload-001" \
     --video "./test-assets/nonprod-smoke.mp4" \
     --title "Agent 3.0 private upload smoke test" \
     --description "Temporary private validation upload" \
     --privacy private \
     --not-made-for-kids
   ```

4. Read the displayed SHA-256, size, title, description, tags and privacy setting. Type the exact hash-bound confirmation phrase only if every field is correct.
5. Invoke `upload_youtube_video_private_unlisted` with the same `account_subject`, `channel_id`, `job_id`, `video_path`, title, description, tags, `privacy_status="private"` and `made_for_kids=False`.
6. Confirm the tool reports a video ID, `privacy_status="private"`, `scheduled=False`, `publicly_published=False` and an audit record.
7. Open YouTube Studio directly and verify the uploaded video is private and belongs to the intended test channel. Do not change it to public or schedule it.

## Automated recovery coverage (synthetic responses)

The Windows and Ubuntu CI suites exercise these paths without contacting YouTube:

- Reconcile the server-accepted byte range after a simulated interruption and continue from that offset.
- Reject changed source bytes before sending upload data; transfer uses an immutable approved snapshot if the path changes mid-transfer.
- Bind resumable sessions to the exact approval scope, rejecting changed metadata or job scope.
- Consume an exact approval once and reject replay after completion; verify a fresh approval is required for a new upload.
- Clear indexed resumable-session references before deleting a channel credential, with failure/rollback coverage for session storage.

These tests do not replace a second live interruption/recovery upload.

## Failure and recovery checks

- Change one metadata field after approval. The upload must refuse before token refresh or network upload.
- Change the source file after approval. The upload must refuse and require a new approval.
- Remove or revoke the upload scope. The upload must fail closed before initiation.
- For an interrupted transfer, retain the same approved file, metadata, channel and job ID. A retry should load the session from the OS vault and reconcile Google's accepted byte range before continuing, even if the original approval's time limit has since elapsed.
- Once the upload has completed and the session is deleted, replaying the same approval must fail. A genuinely new upload requires a new job ID and a fresh interactive approval.
- If the tool reports an ambiguous result, do not create a new job or approval immediately. Inspect the audit log and test channel first to rule out a completed upload whose response was lost.
- If a resumable session is demonstrably stale or expired, first inspect YouTube Studio and the audit log for that exact job. Only after confirming no remote video exists, call `clear_youtube_upload_session(account_subject, channel_id, job_id, confirmed_no_remote_video=True)`. This clears only the local OS-vault session URL; it does not cancel or delete anything on YouTube. Then create a new job ID and fresh exact-hash approval for a new attempt.

## Cleanup

- Delete the private test video in YouTube Studio after recording the result.
- Disconnect the test channel with `disconnect_google_channel(account_subject, channel_id)` when validation is complete.
- Remove the local test video and any disposable project data according to the repository retention guide.
- Keep the test result free of tokens, session URLs, client secrets and personal account details.

## Acceptance criteria

- OAuth upload scope was explicitly consented to and is present on the selected channel credential.
- Approval is bound to the exact channel, job, file hash, size, MIME type, metadata and private state, and can be consumed only once.
- Wrong/missing approval, changed file, changed metadata or missing scope prevents initiation.
- Successful upload is verified in YouTube Studio as private on the selected test channel.
- Audit records show the approved upload outcome without token or resumable session material.
- Retry/reconciliation behavior is observed and no duplicate video is created.

**Never use a public visibility setting for this validation.** Public publishing and scheduling are separate future capabilities with separate approval requirements.

## Second live private-upload validation (2026-12-30)

A second operator-approved upload was completed on the dedicated non-production channel `Hidden Engineering` to exercise the current release's exact-file approval and upload path. The uploaded asset remains private.

- Job ID: `hidden-engineering-validation-v2-20261230`.
- Video ID: `G_YDChpkjU8`.
- Title: `Hidden Engineering ? private upload recovery test`.
- Approved file: `hidden-engineering-validation-v2.mp4`; SHA-256 `06541264eb4b900fe3a1a6eda0424c347b91bfacf375506c58455cec5ae14b9d`; size 6,112,066 bytes.
- The exact-hash terminal approval was recorded after Google OIDC identity verification and authenticated access to the selected channel. The upload function initially failed closed because a Unicode dash was normalized differently in the command-line encoding; no bytes were uploaded by that attempt. Re-running with the exact approved Unicode metadata succeeded.
- Owner-authorised YouTube Data API readback confirmed the exact channel ID, title, `uploadStatus=processed`, `processingStatus=succeeded`, `privacyStatus=private`, and `selfDeclaredMadeForKids=false`. No processing failure or rejection reason was returned.
- The upload result recorded audit evidence and upload provenance. The API response explicitly reported `scheduled=false` and `publicly_published=false`.
- The video is still private and was not deleted. No public publication or scheduling occurred.

This second run confirms successful upload and processing for this exact private asset. It does not test live interruption/resume, changed-file/metadata rejection or approval replay against a live interrupted session; those checks remain outstanding. The connected channel credential was retained after the test so the operator can continue the dedicated-channel recovery validation.

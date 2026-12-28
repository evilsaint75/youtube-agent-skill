# YouTube Agent 3.0 — Non-production upload validation

**Purpose:** validate the guarded private/unlisted upload path against a real Google account and a channel explicitly designated for testing.

**Status:** procedure only. CI uses synthetic responses and does not contact YouTube. Do not treat this document as evidence that a live upload has been tested.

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
8. Verify that a successful upload removed its resumable session entry from the OS credential vault by retrying the same exact request: the approval is one-time/expiring and the tool should not silently create a duplicate upload. If the retry behavior is ambiguous, stop and inspect audit records before proceeding.

## Failure and recovery checks

- Change one metadata field after approval. The upload must refuse before token refresh or network upload.
- Change the source file after approval. The upload must refuse and require a new approval.
- Remove or revoke the upload scope. The upload must fail closed before initiation.
- For an interrupted transfer, retain the same approved file, metadata, channel and job ID. A retry should load the session from the OS vault and reconcile Google's accepted byte range before continuing.
- If the tool reports an ambiguous result, do not create a new job or new approval immediately. Inspect the audit log and the test channel first to rule out a completed upload whose response was lost.

## Cleanup

- Delete the private test video in YouTube Studio after recording the result.
- Disconnect the test channel with `disconnect_google_channel(account_subject, channel_id)` when validation is complete.
- Remove the local test video and any disposable project data according to the repository retention guide.
- Keep the test result free of tokens, session URLs, client secrets and personal account details.

## Acceptance criteria

- OAuth upload scope was explicitly consented to and is present on the selected channel credential.
- Approval is bound to the exact channel, job, file hash, size, MIME type, metadata and private state.
- Wrong/missing approval, changed file, changed metadata or missing scope prevents initiation.
- Successful upload is verified in YouTube Studio as private on the selected test channel.
- Audit records show the approved upload outcome without token or resumable session material.
- Retry/reconciliation behavior is observed and no duplicate video is created.

**Never use a public visibility setting for this validation.** Public publishing and scheduling are separate future capabilities with separate approval requirements.

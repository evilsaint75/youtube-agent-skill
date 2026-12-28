# YouTube OAuth and API Integration Design

Status: design baseline; no OAuth flow, token storage, YouTube API client, upload, or publishing is implemented by this document.

## Goals and non-goals

The first YouTube integration slice must authenticate one local operator, identify the channel(s) they can access, and enable read-only channel/video and non-monetary analytics queries. Upload and publishing are separate later capabilities. The existing zero-cost policy remains in force: no paid OAuth broker, hosted token vault, cloud LLM, hosted media generation, trial, or paid fallback.

This design is for the local desktop/CLI MCP server. It is not a multi-tenant hosted service and must not imply that a local operator label is an authenticated identity.

## OAuth client and flow

- Register a Google OAuth client as a **Desktop app**. Treat the installed application as a public client; do not rely on an embedded client secret for confidentiality and never commit client credentials or user tokens.
- Use the installed-app authorization-code flow with PKCE, a cryptographically random state value, and a short-lived loopback redirect listener bound only to 127.0.0.1 on an ephemeral port. Validate state, redirect URI, issuer/token endpoint, and the returned scopes before accepting credentials.
- Open the system browser for consent. Do not collect Google passwords, use an embedded web view, or implement the device authorization flow for Analytics: Google documents that the YouTube Analytics/Reporting APIs do not support that flow.
- Request offline access only when refresh-token persistence is available. Handle cancellation, denied consent, missing refresh token on subsequent grants, revocation, expiration, and scope mismatch explicitly.
- Never log authorization codes, access tokens, refresh tokens, PKCE verifiers, client secrets, or full token responses. Redact Authorization headers and sensitive query/body values in diagnostics and exceptions.

## Scope separation

Use incremental authorization and request only the scope needed for the selected feature.

| Capability | Scope | Policy |
| --- | --- | --- |
| Read authenticated channel and video metadata | `https://www.googleapis.com/auth/youtube.readonly` | Initial read-only integration |
| Non-monetary Analytics reports | `https://www.googleapis.com/auth/yt-analytics.readonly` | Request only when analytics is enabled; pair with `youtube.readonly` where group-item listing is needed |
| Video upload | `https://www.googleapis.com/auth/youtube.upload` | Separate opt-in authorization, not requested by read-only setup |
| Monetary/revenue Analytics | `https://www.googleapis.com/auth/yt-analytics-monetary.readonly` | Out of initial scope; never request by default |
| Broad channel management | `https://www.googleapis.com/auth/youtube` | Do not request for the initial integration |

Do not silently upgrade scopes. Persist the exact granted scope set and check it before every operation. A missing scope must produce a clear reauthorization-required result, not a broader fallback.

## Token isolation and storage

- Store credentials separately for each Google account and verified YouTube channel identity. Never share a refresh token across channels, jobs, or tenants.
- Store refresh tokens in the operating system credential vault (macOS Keychain, Windows Credential Locker, or an equivalent supported Linux secret service). Use a namespaced key containing the application, Google account subject, and channel ID; store only non-secret metadata in SQLite.
- If a supported secure credential store is unavailable or locked, fail closed rather than writing refresh tokens to plaintext files, environment variables, SQLite, project manifests, logs, or backups.
- Keep short-lived access tokens in process memory only. Refresh under a per-credential lock to prevent concurrent refresh races. Replace rotated tokens atomically when Google returns a new refresh token.
- Provide an explicit disconnect/revoke operation that removes the local vault entry and attempts remote token revocation. Report remote revocation failure without retaining or printing the token.
- Ensure backups, audit events, crash reports, test fixtures, and support bundles never contain credentials. Tests use synthetic tokens and mocked HTTPS; no live user token belongs in CI.

## API client boundaries

- Use HTTPS only and send access tokens in the Authorization: Bearer header, never in URL query parameters.
- Pin API hosts to the documented Google YouTube Data API and YouTube Analytics API origins. Do not accept arbitrary request URLs or redirect bearer-authenticated requests to another host.
- Set bounded connect/read timeouts, response-size limits, retry only safe/idempotent reads, and honour quota/rate-limit responses. Do not retry non-idempotent uploads blindly.
- Keep read-only API methods in a separate client surface from upload and publishing methods. Do not expose a generic arbitrary Google API request tool.
- Channel identity must be confirmed using the authenticated account's channel response. Persist the returned channel ID and reject cross-channel operations unless the operator explicitly selects another authorized channel.
- Analytics queries must validate date ranges, dimensions, metrics and channel identity. Revenue metrics remain unavailable unless the separate monetary scope is explicitly granted in a future feature.

## Upload and publishing safety (future phase)

- Upload is initially private or unlisted only, uses resumable upload, persists an upload session/reconciliation record without exposing session URLs, and reconciles uncertain outcomes before retrying.
- Scheduling and public publishing remain disabled unless an approval record is exact-scope bound to the channel, video/job, requested action, and canonical payload hash, and is still valid at execution time.
- Approval is a separate human action. OAuth consent alone is never approval to upload, schedule, or publish.
- Any upload, scheduling, or publish tool must be blocked by the zero-cost/policy layer where appropriate and must not be callable through the read-only client.

## Required tests before enabling the integration

1. PKCE/state generation and callback validation, including invalid state, wrong redirect, replay, and malformed callback.
2. Scope minimization, scope mismatch, incremental consent, cancellation, revoked credentials, and missing refresh token.
3. Token-vault isolation between two synthetic accounts/channels; locked/unavailable vault fails closed; no plaintext fallback.
4. Token redaction in logs, exceptions, audit events, diagnostics, and serialized tool results.
5. Refresh serialization, token rotation, expiry, invalid_grant, and concurrent refresh behavior.
6. API host allowlist, HTTPS enforcement, bounded responses/timeouts, safe retry rules, and Authorization-header redaction.
7. Read operations enforce selected channel identity and read-only scopes.
8. Upload and publish remain unavailable in the read-only release; later tests must cover resumable upload reconciliation and exact-scope approval.

## Rollout gates

1. Implement and test the credential-store abstraction before implementing consent.
2. Implement desktop OAuth and read-only channel lookup; do not enable uploads.
3. Add read-only video and Analytics queries with explicit scopes and quota handling.
4. Complete security review and Google OAuth verification/compliance requirements applicable to the app before external release.
5. Implement private/unlisted resumable upload and reconciliation separately.
6. Implement exact approval-gated scheduling/publication only after upload recovery and security review pass.

## Official references

- [YouTube Data API authorization](https://developers.google.com/youtube/v3/guides/authentication)
- [YouTube Analytics API authorization and scopes](https://developers.google.com/youtube/reporting/guides/authorization)
- [YouTube Analytics reports.query](https://developers.google.com/youtube/analytics/reference/reports/query)
- [OAuth 2.0 for desktop applications](https://developers.google.com/identity/protocols/oauth2/native-app)
- [Google OAuth 2.0 security best practices](https://developers.google.com/identity/protocols/oauth2/resources/best-practices)

The scope list and flow constraints above are based on the official Google documentation. Re-check the linked references before implementation because Google may change API requirements.

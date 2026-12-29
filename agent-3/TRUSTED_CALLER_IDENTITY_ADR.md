# Trusted Caller Identity and Tenant Authorisation — Architecture Decision Record

**Status:** accepted for the local single-operator deployment boundary; hosted shared authentication remains a future decision.
**Scope:** Agent 3.0 MCP server, tool calls, tenant-scoped state, Google channel credentials and human approval.
**Decision:** operate Agent 3.0 as a local, single-operator process over MCP stdio. The operating-system account and filesystem permissions define the local trust domain; no hosted ingress, OIDC caller-token adapter or multi-tenant identity service is required for this deployment. Do not expose it as a shared service unless a separate trusted caller-identity boundary is selected, implemented and independently tested. Never treat a tenant ID, account subject, channel ID, actor label, or other MCP tool argument as proof of identity.

## Context

The current server is a single-process local prototype. `YOUTUBE_AGENT_TENANT_ID` is static deployment configuration. Several tool arguments identify Google accounts and channels, but those values originate in the MCP request. Google OAuth verifies a Google account and grants channel/API access; it does not authenticate the person or service invoking the MCP server, nor prove that caller's membership in an application tenant.

Tenant filters and PostgreSQL row-level security on the jobs table are useful data-partition controls, but they do not establish a trusted principal. The remaining claims, experiments and audit/approval stores are SQLite-backed. The local approval actor is explicitly unverified.

## Decision drivers

1. Establish the caller principal at a boundary the caller cannot forge through ordinary tool arguments.
2. Authorise every operation against server-controlled tenant membership and resource ownership.
3. Preserve least privilege and fail closed when identity, membership or channel binding is missing or ambiguous.
4. Bind approval creation, reservation, consumption and side effects to the same authenticated principal and authorised resource.
5. Keep the existing local stdio single-operator mode distinct from any future hosted multi-user mode.
6. Avoid selecting an identity provider, ingress proxy, token format or deployment topology before operational requirements and threat model review.

## Required request contract

A future authenticated request context must be produced by a trusted ingress/authentication adapter, not assembled from MCP tool parameters. It should carry, at minimum:

- a stable issuer-qualified subject identifier;
- authenticated tenant membership (or a server-side lookup key for it);
- authentication method and relevant assurance/expiry metadata;
- request/correlation identifier;
- explicitly authorised roles/permissions, derived server-side.

The context must be immutable for the lifetime of a request and unavailable for client override. If the selected MCP transport/runtime cannot securely bind such context to each tool invocation, that deployment mode must remain single-operator/local-only.

## Authorisation requirements

- Authenticate before executing tenant-scoped tools; reject absent, expired, malformed or untrusted credentials.
- Resolve tenant membership from a trusted server-side source. Never accept a caller-supplied tenant as the authority.
- Derive tenant scope from the authenticated context and apply it to every database read, write, background task and audit event.
- Authorise account and channel access separately. A Google OAuth account subject or channel ID supplied in a tool call is a resource selector, not caller identity. Verify that the authenticated principal is entitled to use the stored credential and selected channel.
- Apply deny-by-default permissions per operation (read, edit, connect/disconnect credentials, approve, upload, administer).
- Require a distinct permission for approval actions. Record the authenticated approver principal; do not trust a free-form `approved_by` or actor string.
- Re-check authorisation at the final external side-effect boundary, including resumable-upload initiation, session reuse and transfer. Bind the approval to principal, tenant, channel, exact action, file hash, metadata and expiry.
- Prevent confused-deputy and cross-tenant IDOR paths, including direct object references, exports, diagnostics and error messages.
- Background jobs must persist the originating principal and tenant as server-issued data, then re-authorise execution; never reconstruct authority from job payload fields alone.

## Storage and database requirements

- Use tenant-scoped composite keys/foreign keys where appropriate and test that identifiers cannot cross tenant boundaries.
- For PostgreSQL, set transaction-local tenant/principal context from the trusted request context, use a least-privilege runtime role, and apply RLS to every tenant-owned table before claiming database-enforced isolation. The current jobs-only RLS must not be represented as complete isolation.
- SQLite/local mode remains a single-operator trust domain protected by OS account and filesystem permissions; static tenant labels are namespacing, not multi-user security.
- Store credential ownership bindings separately from caller-provided account/channel selectors. Ensure disconnect, revocation and deletion operate only on resources the principal is authorised to manage.
- Audit security-relevant allow/deny decisions with stable principal, tenant, resource and correlation identifiers while excluding bearer tokens, refresh tokens, session URLs and other secrets.

## Approval and upload invariants

- Approval creation records an authenticated approver and a server-derived tenant/resource scope.
- An upload caller must have upload permission for the selected channel and must present an approval created by an authorised approver under the configured approval policy.
- The approval must be bound to the exact file digest and complete upload metadata. Any changed input requires a new approval.
- Reservation, persistence, finalisation and resumable retry must preserve the same tenant, principal/approval binding and scope. A different caller must not inherit a saved session merely by guessing account, channel or job identifiers.
- Re-check caller and resource authorisation before every transfer/resume operation; fail closed if membership or credential ownership has been revoked.
- Audit records distinguish authenticated caller, approver and service execution identity where those differ.

## Verification gates before shared deployment

1. Document the chosen trust topology and prove how identity reaches each MCP tool call without client override.
2. Test missing, expired, malformed, wrong-issuer, wrong-audience and replayed credentials.
3. Test tenant A against tenant B's jobs, claims, experiments, approvals, audit records, credentials, sessions, exports and filesystem assets.
4. Test forged tenant/account/channel/actor parameters and direct-object-reference attacks.
5. Test role separation: viewer, editor, credential manager, approver, uploader and administrator.
6. Test approval replay, concurrent reservation, cross-principal session reuse, membership revocation during a resumable upload and background-job execution after revocation.
7. Verify database RLS for every tenant-owned table using the actual least-privilege runtime role, including connection pooling and transaction context reset.
8. Verify audit redaction, tamper resistance, retention and deletion for identity data.
9. Complete independent security review and record findings/remediation before enabling shared access.

## Explicit non-decisions

This ADR does not select an OIDC provider, proxy, gateway, token/session mechanism, database migration, hosted platform or multi-tenant deployment design. Those choices require a separate deployment requirements decision and validation against the actual MCP transport. It does not claim that any authentication or authorisation control described above is currently implemented.

## Current safe operating boundary

Agent 3.0 is a local, single-operator agent process. Autonomous planning and production work execute under the local operating-system account; they do not create a second authenticated human identity. The local OS account and filesystem permissions are the trust boundary. Human review and exact-scope upload approval remain required where the workflow says so.

Continue to describe Agent 3.0 as a local, single-operator prototype. Keep the MCP server and local provider ports off untrusted networks. Do not use static tenant configuration as a user identity, and do not market PostgreSQL jobs-table RLS as complete tenant isolation. A shared hosted deployment remains out of scope until all verification gates pass.

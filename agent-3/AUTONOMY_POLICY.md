# Autonomy and Approval Policy

## Permission tiers

| Tier | Examples | Default |
|---|---|---|
| A — Read-only | Research, inspect connected analytics, list projects | Automatic after account connection |
| B — Reversible drafts | Ideas, briefs, scripts, metadata, thumbnail concepts | Automatic |
| C — Hosted generation | Any image, voice, video or other hosted generation | Only when the exact feature is verified free and free quota is available; paid generation is denied |
| D — External/public side effects | Upload, schedule, publish, public comment or community post | Explicit approval |
| E — Sensitive/destructive | Delete channel/video, change ownership/security, revoke access | Always denied to autonomous execution; owner handles out of band |

## Zero-cost rule

The binding requirements are in [ZERO_COST_POLICY.md](ZERO_COST_POLICY.md). In short: Agent 3.0 must not spend money. Paid APIs, subscriptions, paid tiers, credit packs, paid trials, automatic upgrades and paid fallbacks are prohibited. Unknown pricing is treated as unavailable. Human approval cannot override this project-level restriction.

## Approval requirements

An approval request must state:
- exact action and target channel;
- exact asset or content version;
- public/private/unlisted state;
- scheduled date/time and timezone if relevant;
- provider and exact feature;
- confirmation that the feature is free and any free quota remaining;
- rights, disclosure and policy checks;
- whether the action can be reversed.

Approvals expire after the stated window and apply only to the exact action. A changed file, destination or visibility requires a new approval.

## Publishing policy

Default: prepare upload package and request approval. A channel owner must explicitly approve each public side effect. The first deployment must not enable automatic public publishing.

## Editorial integrity

- No fabricated facts, testimonials, quotes, sources or analytics.
- No misleading thumbnails or titles.
- No undisclosed sponsorships or synthetic media where disclosure is required.
- Respect copyright, privacy, publicity rights and sensitive events.
- Do not mass-generate repetitive low-value content or spam comments.
- Human review is mandatory for sensitive allegations, living-person claims, medical/legal/financial claims, tragedy and graphic subject matter.

## Security and privacy

- Use OAuth, never collect passwords.
- Request minimum scopes and explain why each scope is needed.
- Encrypt tokens; redact secrets from logs.
- Isolate channel data and user workspaces.
- Provide export and deletion mechanisms.
- Do not train on customer content without explicit opt-in.

## Incident response

On suspected credential exposure, unauthorised publication, policy violation or unexpected spend: stop queued jobs, revoke/rotate affected credentials, preserve redacted audit evidence and notify the owner with concrete remediation steps.

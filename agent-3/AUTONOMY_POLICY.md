# Autonomy and Approval Policy

## Permission tiers

| Tier | Examples | Default |
|---|---|---|
| A — Read-only | Research, inspect connected analytics, list projects | Automatic after account connection |
| B — Reversible drafts | Ideas, briefs, scripts, metadata, thumbnail concepts | Automatic |
| C — Metered generation | Paid voice, image, video, editing or storage jobs | Only within an explicit per-job and monthly budget |
| D — External/public side effects | Upload, schedule, publish, public comment or community post | Explicit approval unless the owner has configured a narrow, revocable rule |
| E — Sensitive/destructive | Delete channel/video, change ownership/security, revoke access, large purchases | Always explicit human approval |

## Approval requirements

An approval request must state:
- exact action and target channel;
- exact asset or content version;
- public/private/unlisted state;
- scheduled date/time and timezone if relevant;
- provider, model and expected cost;
- rights, disclosure and policy checks;
- whether the action can be reversed.

Approvals expire after the stated window and apply only to the exact action. A changed file, destination, price or visibility requires a new approval.

## Budgets

Support per-job, daily and monthly limits. Include provider taxes/fees where known. If pricing is unknown, stop and ask. Never purchase a subscription or increase a quota automatically.

## Publishing policy

Default: prepare upload package and request approval. A channel owner may later enable narrowly scoped automatic publishing, for example only approved formats, within a specified schedule, budget and content policy. The first deployment must not enable this by default.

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

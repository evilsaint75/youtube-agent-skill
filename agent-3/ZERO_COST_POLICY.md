# Zero-Cost Policy

## Non-negotiable operating rule

Agent 3.0 must be usable without purchasing software, subscriptions, credits, API usage, storage, compute or upgrades. The default operating mode is **$0 / £0 incremental spend**.

This policy applies to individual creators, teams and agencies using the open-source project. Operators may run it locally or self-host it, but must not be required to buy a particular provider's service.

## Allowed by default

- Open-source software running on hardware the operator already owns.
- Local processing, including Python, FFmpeg and FFprobe.
- Free software editions, provided the required feature is genuinely included at no cost.
- Public information and APIs whose use is free and permitted by their terms.
- A provider's verified free allowance, only while the allowance is available and without starting a trial, paid plan or automatic upgrade.
- Operator-supplied media and properly licensed free assets.

## Prohibited by default

- Paid APIs, pay-as-you-go usage, subscriptions, paid tiers and credit packs.
- Free trials that require payment details or automatically convert to paid plans.
- Automatic purchases, top-ups, upgrades or subscription activation.
- Paid fallbacks when a free provider fails or reaches its quota.
- Any provider or feature with unclear pricing, unclear quota status or unavoidable future charges.

Human approval does not override this policy. A user asking to approve a paid action is not sufficient to enable spending in zero-cost mode.

## Provider admission rules

Every provider adapter must declare:

1. Whether it runs locally, is open source, or is a hosted service.
2. Whether the specific feature used is free without a trial or payment method.
3. Its quota and reset behaviour, if applicable.
4. Whether it requires a credit card, subscription or paid account.
5. What happens when the free allowance is exhausted.

The adapter must fail closed if any required cost information is unknown. A provider being listed in the application, having a free account, or advertising free credits does not make every feature free.

## Runtime behaviour

- Set the default maximum monetary spend per job, day and month to zero.
- Treat unknown pricing as unavailable, not as free.
- Check free quota before starting a hosted generation job.
- Never retry through a paid provider or paid model.
- Stop cleanly when a quota is exhausted; offer a local or genuinely free alternative if one exists.
- Do not initiate a free trial, even if it is advertised as a way to obtain credits.
- Log the provider, feature, cost classification and quota decision without recording secrets.
- Keep paid integrations disabled unless a future version deliberately changes this project policy with an explicit, documented project-level decision. Per-job approval alone cannot bypass the zero-cost rule.

## Costs outside the software

Zero-cost software cannot guarantee that electricity, internet access, computer hardware, domain names, or third-party platform policies are free. The project must not represent these incidental/operator costs as included or paid for by Agent 3.0.

YouTube API access is subject to Google's terms, quotas and account requirements. Upload and publishing must remain approval-gated; any feature with a charge or paid dependency must be disabled.

## Implementation checklist

- [x] Paid media generation denied by the core action policy.
- [x] Free-quota generation requires a verified available allowance.
- [ ] Provider adapters expose cost and quota metadata.
- [ ] Runtime checks provider metadata before every hosted request.
- [ ] UI clearly displays free quota and refuses paid upgrades.
- [ ] CI tests cover unknown pricing, exhausted quotas and paid fallback attempts.

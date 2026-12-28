# Contributing

Thank you for considering a contribution to YouTube Agent 3.0.

The project is an active prototype. Small, testable contributions are more useful than broad rewrites.

## Before starting

1. Read the [README](README.md), [architecture](agent-3/ARCHITECTURE.md), [agent specification](agent-3/AGENT_SPEC.md) and [autonomy policy](agent-3/AUTONOMY_POLICY.md).
2. Check the [roadmap](agent-3/ROADMAP.md) so work fits the current direction.
3. Keep changes local-first and provider-neutral where practical.
4. Avoid introducing paid APIs, mandatory hosted services, telemetry or cloud fallbacks.

## Development setup

Use Python 3.11 or newer.

```bash
cd agent-3/mcp-server
python -m venv .venv
# Activate the environment, then:
python -m pip install -e ".[dev]"
pytest -q
ruff check .
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`. On macOS/Linux, use `source .venv/bin/activate`.

## Contribution expectations

- Add or update tests for behaviour changes.
- Keep network access, provider calls and filesystem effects explicit.
- Validate paths and reject traversal outside the project directory.
- Make operations idempotent where appropriate and safe to retry.
- Treat missing approvals, evidence and rights records as unapproved.
- Record provenance for generated or externally sourced assets.
- Document costs, licences, quotas and what happens when a provider is unavailable.
- Do not add automatic paid fallback, paid trials, subscriptions, credit purchases or silent upgrades.
- Never commit credentials, tokens, private footage, personal data or large model weights.
- Do not describe human attestations as independent fact verification or legal clearance.

## Pull requests

Please include:

- A clear problem statement and proposed behaviour.
- Tests and the exact commands used to run them.
- Any new dependencies and why they are needed.
- Network, privacy, cost and licence implications.
- Known limitations and migration notes, if applicable.

Keep pull requests focused. If a change affects approvals, publishing or destructive actions, explain the safety boundary and failure behaviour.

## Scope boundaries

Google desktop OAuth, read-only YouTube Data API access, opt-in YouTube Analytics and approved private/unlisted resumable uploads are implemented. Scheduling and public publishing are not implemented. Bounded operator-selected HTTP(S) text retrieval exists, but automated source discovery, source-quality scoring and independent fact verification do not. The current SQLite service is a single-operator prototype, not a production multi-user deployment. Keep documentation aligned with the current implementation and its validation limits.

Thanks for helping make creator tooling more transparent and controllable.

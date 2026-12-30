# YouTube Agent 3.0 — v1.0.0 release candidate 1

**Status:** Release candidate for testing, not a production-stability guarantee.

## Included

- Local-first production workflow using Ollama, ComfyUI, offline narration, whisper.cpp, FFmpeg and FFprobe; no hosted generation fallback.
- Script-to-scene planning, optional local image generation, asset provenance, per-asset human visual review and rights-attestation history.
- Caption generation, subtitle attachment/burn-in, thumbnail drafts, technical media QA and an approval-readiness report.
- Operator-selected RSS/Atom research feeds, bounded safe retrieval, evidence-linked claim records and editorial ranking; these do not provide automated fact verification.
- Local SQLite job/workflow persistence, single-host worker leases, bounded retries and append-only local audit/approval records. PostgreSQL is an optional jobs-only backend, not a distributed worker platform.
- Google desktop OAuth with PKCE, explicit channel selection and channel-isolated refresh-token storage in a supported operating-system credential vault.
- Read-only YouTube channel/video metadata and YouTube Analytics reporting, with Analytics access separately consented.
- Private/unlisted resumable YouTube uploads with separately consented upload scope, exact file/metadata approval, single-use approval consumption and resumable-session reconciliation.
- Growth summaries, retention reports, weekly reports, content-type comparisons and a local experiment registry. These are descriptive analytics, not causal predictions.
- Internal, side-effect-free publishing/scheduling approval primitives and a narrow API transport validator. These are not connected to a user-facing publishing workflow.

## Install

Requires Python 3.11 or newer.

```powershell
git clone https://github.com/evilsaint75/youtube-agent-skill.git
cd youtube-agent-skill/agent-3/mcp-server
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
pytest -q
```

macOS/Linux: replace the venv activation command with `source .venv/bin/activate`.

## Automated validation

The GitHub Actions run for the current repository head validates both Ubuntu and Windows on Python 3.11. The completed matrix includes lint, compilation, the test suite, dependency consistency, wheel building, and installation of the wheel into a clean environment followed by CLI smoke checks.

See the [latest CI run](https://github.com/evilsaint75/youtube-agent-skill/actions).

Automated CI is repository-level evidence only. It does not replace live non-production account validation or an independent security review.

## Important limitations

- This remains a local single-operator release candidate, not a hosted multi-user service or distributed worker platform.
- Public publishing and scheduled publication are not available. The internal publishing primitives are deliberately not exposed as an MCP tool.
- A live owner-authorised private-upload smoke test has been recorded, but the full non-production upload failure/recovery validation remains outstanding.
- Production readiness still requires operator-host security and credential-vault review, deletion/backup lifecycle validation, a complete non-production YouTube test sequence, and independent security review. See [the release gate checklist](../agent-3/mcp-server/RELEASE_GATE_CHECKLIST.md).
- Automatic web-wide source discovery, independent fact verification, semantic caption verification and automated legal/licence interpretation are not provided.
- Claim and rights decisions are human-reviewed records, not proof of truth or legal clearance. Model and generated-asset licences must be checked separately before commercial use.
- Local production tools, model weights and external executables are separate prerequisites and are not downloaded by this package.

## Cost policy

The core local workflow does not require paid services, trials, subscriptions, credit purchases or automatic paid fallbacks. Hardware, electricity and internet access may still incur costs. Stop when a free quota is exhausted; do not silently upgrade.

Please report reproducible issues through the repository's issue templates.

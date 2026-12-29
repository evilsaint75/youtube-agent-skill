# YouTube Agent 3.0

[![Agent 3.0 CI](https://github.com/evilsaint75/youtube-agent-skill/actions/workflows/agent3-ci.yml/badge.svg)](https://github.com/evilsaint75/youtube-agent-skill/actions/workflows/agent3-ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**An open-source, local-first YouTube production workflow for individual creators and small teams.**

YouTube Agent 3.0 explores how an AI-assisted creator workflow can run on local hardware, keep evidence and approvals visible, and avoid mandatory paid APIs or cloud-generation credits.

<p align="center">
  <a href="docs/demo-video/youtube-agent-3-demo.mp4"><strong>Watch the narrated overview (2m 19s)</strong></a>
  ·
  <a href="docs/demo-video/live-workflow-demo.mp4"><strong>Watch the live local workflow (30s)</strong></a>
</p>

![Locally generated sample scene](docs/assets/agent3-local-scene-demo.png)

> **Project status:** active prototype — not production-ready. The demos show specific working local steps, not a finished autonomous YouTube uploader.

## Why this project?

Creator workflows often depend on several hosted services, recurring subscriptions and opaque automation. Agent 3.0 takes a different direction:

- **Local-first:** use local models and tools where available.
- **Self-hostable:** keep project files and evidence on your own machine.
- **Human-governed:** distinguish drafts, technical checks, human reviews and public actions.
- **Fail-closed:** missing evidence, stale reviews, unknown actions and paid fallbacks do not silently pass.
- **Provider-neutral:** keep the workflow logic separate from individual local tools.

The zero-spend policy means the project will not initiate paid trials, subscriptions, upgrades, credit purchases or automatic paid fallbacks. Hardware, electricity and internet access may still have costs.

## What works today?

| Capability | Current implementation |
|---|---|
| Local AI-assisted drafting | Ollama adapter |
| Offline narration | Windows System.Speech, macOS Speech, or eSpeak NG |
| Local transcription | whisper.cpp |
| Script-to-scene planning | Deterministic scene manifest generation |
| Narration timing | Approximate alignment against local Whisper SRT |
| Local visual generation | ComfyUI adapter with provenance sidecars |
| Video assembly | FFmpeg, continuous narration, loudness normalisation and subtitles |
| Technical media checks | FFprobe/FFmpeg asset, picture, audio loudness/clipping and subtitle-timing QA |
| Factual claim records | Source-backed claim ledger and human evidence review |
| Asset review | Per-asset visual and rights decisions bound to SHA-256 |
| Review workflow | Local HTML scene contact sheet and fail-closed readiness report |

See the [Agent 3.0 overview](agent-3/README.md), [architecture](agent-3/ARCHITECTURE.md), [video production guide](agent-3/VIDEO_PRODUCTION.md) and [roadmap](agent-3/ROADMAP.md).

## Watch the demos

1. **[Narrated overview](docs/demo-video/youtube-agent-3-demo.mp4)** — a feature and architecture walkthrough. See the [video notes](docs/demo-video/README.md).
2. **[Live local workflow](docs/demo-video/live-workflow-demo.mp4)** — a short recording of a real local run covering planning, offline narration, transcription, approximate alignment and technical QA.

The sample generated image in this README is a technical preview. It still requires human review; its presence does not mean its rights are cleared. Review the [demo asset provenance and licence notes](agent-3/DEMO_ASSETS.md).

## Quick start

Requirements: Python 3.11+, Git, and the relevant local tools/models for whichever workflow steps you want to run. Agent 3.0 does not automatically download large models.

**Windows PowerShell**

```powershell
git clone https://github.com/evilsaint75/youtube-agent-skill.git
cd youtube-agent-skill/agent-3/mcp-server
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
pytest -q
python server.py
```

**macOS / Linux**

```bash
git clone https://github.com/evilsaint75/youtube-agent-skill.git
cd youtube-agent-skill/agent-3/mcp-server
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest -q
python server.py
```

For local production setup, follow the [MCP server README](agent-3/mcp-server/README.md) and [video production guide](agent-3/VIDEO_PRODUCTION.md). Install only the local providers you intend to use.

## Important limitations

This project is a prototype. In particular:

- Google desktop OAuth with PKCE, verified identity, explicit channel selection and OS-vault-backed credentials is implemented.
- Read-only YouTube channel/video access and opt-in YouTube Analytics reporting are implemented.
- Private/unlisted resumable upload is implemented behind separate upload-scope consent and single-use exact-hash approval, with OS-vault-backed resumable session recovery, authenticated status/chunk requests and explicit stale-session cleanup. Synthetic CI coverage and one live owner-visible private-upload smoke test have passed; full non-production failure/recovery validation remains outstanding. Scheduling and public publishing are **not implemented**.
- Automatic web research/source retrieval and independent fact verification are **not implemented**.
- Claim evidence is operator-supplied and must be assessed by a person.
- Asset rights records are human attestations, not legal advice or legal clearance.
- Generated image models have their own licences and use restrictions; check them before commercial or monetised use.
- Tenant scoping is implemented across jobs, claims, experiments and audit/approval stores using a static per-deployment tenant setting. PostgreSQL row-level security currently covers the jobs table only; the other stores remain SQLite-backed. The configured tenant is not authenticated caller identity, so this is not a production multi-user security boundary. Legacy claim/source databases are upgraded by the tenant-aware table-rebuild migration; back up existing databases before upgrading.
- Distributed workers, authenticated independent approver roles, trusted identity propagation, production deployment controls, live PostgreSQL isolation validation and independent security review remain outstanding.

## Safety and cost rules

- No paid API, paid trial, subscription, upgrade, credit purchase or automatic paid fallback.
- If a free quota is exhausted, stop rather than silently switching to a paid route.
- Public actions require explicit human approval.
- Unknown, destructive or paid actions fail closed.
- Unreviewed claims and assets do not become approved by default.
- A changed asset invalidates prior SHA-256-bound review decisions.

Read the [zero-cost policy](agent-3/ZERO_COST_POLICY.md) and [autonomy policy](agent-3/AUTONOMY_POLICY.md) before configuring the system.

## Contributing

Bug reports, reproducible test cases, documentation improvements and carefully scoped provider adapters are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [contribution roadmap](agent-3/ROADMAP.md).

The repository also retains the original Claude-oriented YouTube skills under [skills/](skills/). Agent 3.0 is a separate, newer prototype in [agent-3/](agent-3/).

## Project links

- [Agent 3.0 documentation](agent-3/README.md)
- [Architecture](agent-3/ARCHITECTURE.md)
- [Roadmap](agent-3/ROADMAP.md)
- [Free GitHub-only launch and outreach pack](docs/OUTREACH.md)
- [Demo video notes](docs/demo-video/README.md)
- [Release candidate notes](docs/RELEASE_NOTES_v1.0.0-rc.1.md)

## Licence and independence

See [LICENSE](LICENSE). Individual models, tools and generated assets may have separate terms and restrictions; review them independently.

This is an independent community project and is not affiliated with, endorsed by or sponsored by YouTube, Google, Anthropic, or any model/tool provider.
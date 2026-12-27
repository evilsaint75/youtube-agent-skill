# YouTube Agent

Open-source tools for building a creator-owned YouTube workflow â€” from research and planning through production checks. The repository contains the original Claude-oriented YouTube skills and a newer, local-first **YouTube Agent 3.0** prototype.

**Project:** [evilsaint75/youtube-agent-skill](https://github.com/evilsaint75/youtube-agent-skill)  
**Agent 3.0 status:** active prototype; not production-ready  
**Cost policy:** no paid APIs, subscriptions, credits, trials, upgrades or automatic paid fallback  
**License:** see [LICENSE](LICENSE) and the model/licence notices in Agent 3.0 documentation.

## What is in this repository?

### YouTube Agent 3.0 â€” local-first production prototype

Agent 3.0 is designed for individual creators as well as teams and agencies who want a transparent, self-hostable workflow.

Implemented capabilities include:

- Local AI script drafting through Ollama.
- Offline narration using Windows System.Speech, macOS Speech or eSpeak NG.
- Local transcription and subtitle generation with whisper.cpp.
- Script-to-scene planning and approximate narration-aware timing.
- Local still-image generation through ComfyUI, with sequential batches and technical asset QA.
- FFmpeg video assembly, continuous narration, loudness normalization and optional burned-in subtitles.
- A source-backed factual-claim ledger with locally stored evidence snapshots and human review records.
- Local HTML scene contact sheets.
- Per-asset visual review and rights-decision history, with SHA-256 stale-record detection.
- Fail-closed approval-readiness checks and an explicit zero-incremental-spend policy.

**Important limitations:** YouTube OAuth, upload and analytics are not implemented. Automated source retrieval and independent fact verification are not implemented. The asset and rights records capture human attestations; they do not establish legal clearance. The current SQLite/MCP implementation is a prototype, not a multi-user production service.

#### Local generation preview

![Example scene image generated locally through ComfyUI](docs/assets/agent3-local-scene-demo.png)

A real one-scene local-generation smoke-test asset. It is shown as a technical preview only: human review is required and rights are not confirmed. See [demo asset notes](agent-3/DEMO_ASSETS.md) for provenance and limitations.

Watch the [YouTube Agent 3.0 demonstration video](docs/demo-video/youtube-agent-3-demo.mp4) (139 seconds), with [video notes and scope](docs/demo-video/README.md).
Watch the [live local workflow recording](docs/demo-video/live-workflow-demo.mp4) showing the actual Windows run, including planning, offline narration, Whisper transcription, alignment and technical QA.`n`nStart here: [Agent 3.0 overview](agent-3/README.md).

### Original YouTube skills

The repository also retains the original Claude-oriented skills under `skills/`. They provide focused helpers for scripting, hooks, titles, thumbnails, Shorts, SEO, comment-reply drafting, retention review, ideas, stats, planning and humanising copy. See the individual skill instructions for their prerequisites and limits.

## Quick start: Agent 3.0

Requirements: Python 3.11+, Git, and (for the local production path) the relevant local tools/models already installed. Agent 3.0 does not automatically download models.

**Windows PowerShell**

```powershell
cd agent-3/mcp-server
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -q
python server.py
```

**macOS / Linux**

```bash
cd agent-3/mcp-server
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
python server.py
```

See [the MCP server README](agent-3/mcp-server/README.md) and [video production guide](agent-3/VIDEO_PRODUCTION.md) for setup and workflow details.

## Zero-cost operating rules

Agent 3.0 prioritises local and open-source tools. It must not initiate a paid trial, subscription, upgrade, credit purchase or paid fallback. Any hosted free allowance must be verified for the exact feature and must stop when the free quota is exhausted. Local hardware, electricity and internet access may still have costs.

Read the binding [zero-cost policy](agent-3/ZERO_COST_POLICY.md) before configuring providers.

## Safety and editorial controls

- Drafting and local preparation are distinct from public actions.
- Public publishing requires explicit, exact human approval.
- Unknown, destructive or paid actions fail closed.
- Claims remain unverified until reviewed against evidence by a person.
- New or changed image files invalidate earlier asset decisions through content hashes.
- A recorded rights decision is an operator attestation, not a legal opinion or automated licence check.

## Roadmap and contribution

Read the [architecture](agent-3/ARCHITECTURE.md), [behaviour specification](agent-3/AGENT_SPEC.md), [autonomy policy](agent-3/AUTONOMY_POLICY.md), [roadmap](agent-3/ROADMAP.md) and [decisions](agent-3/DECISIONS.md).

Contributions should include tests, documented permissions, cost classification, quota handling, idempotency and failure handling. Do not commit credentials, private media or personal data.

## Disclaimer

This is an independent community project and is not affiliated with, endorsed by or sponsored by YouTube, Google, Anthropic or any model/tool provider. Provider APIs, models and licences have their own terms; review them before use, especially for monetised or commercial work.

Promotion: [free outreach pack, Dev.to article, Show HN draft and community checklist](docs/OUTREACH.md).

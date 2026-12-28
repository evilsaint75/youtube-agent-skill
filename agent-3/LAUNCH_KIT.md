# YouTube Agent 3.0 — launch and promotion kit

Project: https://github.com/evilsaint75/youtube-agent-skill  
Positioning: local-first, open-source YouTube production workflow for individual creators and teams.  
Status wording: active prototype, not production-ready.  
Cost promise: no paid APIs, subscriptions, credits, trials, upgrades or automatic paid fallback. Do not imply that electricity, hardware or internet are free.

## LinkedIn launch post

I’m building YouTube Agent 3.0: an open-source, local-first production workflow for creators who want more control over how their videos are planned and made.

The current prototype brings together:
- Local AI-assisted script drafting
- Offline narration and transcription
- Script-to-scene planning and local image generation
- FFmpeg video assembly, captions and basic technical checks
- A source-backed claim ledger and human review records
- Per-asset visual review and rights-decision tracking

The guiding principle is simple: keep the workflow transparent, self-hostable and free from mandatory paid APIs or cloud credits.

It is an active prototype, not a finished autonomous YouTube publisher. It supports read-only YouTube analytics and explicitly approved private/unlisted uploads. Scheduling, public publishing and automated fact verification are not implemented; human review remains essential.

Explore the code, inspect the roadmap or contribute:
https://github.com/evilsaint75/youtube-agent-skill

#OpenSource #LocalAI #CreatorTools #YouTube #Python

## X post

Building YouTube Agent 3.0 — an open-source, local-first YouTube production workflow.

Local drafting, offline voice/transcription, scene planning, ComfyUI visuals, FFmpeg assembly, evidence-led claims and human asset reviews.

Prototype, not an autonomous publisher. Private/unlisted uploads require explicit human approval; public publishing and scheduling are not implemented. No paid API/credit dependency.

https://github.com/evilsaint75/youtube-agent-skill

## Reddit / developer community post

**Title:** I’m building an open-source, local-first YouTube production agent — feedback and contributors welcome

I’m working on YouTube Agent 3.0, a self-hostable prototype for creators and small teams who want a transparent production workflow without mandatory paid APIs or cloud-generation credits.

The current local workflow covers script drafting, offline narration, transcription/subtitles, scene planning, local image generation, FFmpeg assembly, technical asset checks, a source-backed claim ledger and per-asset human review/rights records.

A few important boundaries: it is still a prototype. Google OAuth, read-only YouTube analytics and explicitly approved private/unlisted uploads are implemented; public publishing, scheduling, automated source discovery and automated fact verification are not. Rights records are human attestations, not legal clearance. The zero-cost policy blocks paid fallback rather than silently upgrading.

Repository and implementation details: https://github.com/evilsaint75/youtube-agent-skill

I’d especially value feedback on architecture, local deployment, test coverage and which creator workflow should be tackled next. Please check each community’s self-promotion rules before posting.

## Short demo video — 60–75 seconds

**Format:** 16:9 screen recording, 1080p, clear cursor movement, no personal accounts or credentials visible. Use a synthetic/demo project only.

1. **0–6s — Hook:** “A YouTube production workflow you can run locally — without mandatory paid AI APIs.”
   On screen: repository landing page and Agent 3.0 title.
2. **6–15s — Local-first stack:** Show local Ollama, offline narration/transcription and ComfyUI/FFmpeg components. Do not expose private paths, tokens or account data.
3. **15–27s — Plan:** Show a sample script converted into a scene manifest and approximate narration timing.
4. **27–39s — Visuals:** Show a locally generated sample scene, its technical QA and the local contact sheet. Label generated images as requiring human review.
5. **39–51s — Evidence and review:** Show a sample claim with source evidence and a per-asset review/rights record. State clearly these are human assessments, not independent verification or legal advice.
6. **51–63s — Render:** Show the sample MP4 with subtitles and narration; show technical QA output.
7. **63-75s - Honest close:** "Still a prototype: private/unlisted uploads require exact human approval; no public publishing or scheduling. Open source - inspect it, test it and help shape what comes next." Show repository URL.

**Recording checklist:** use synthetic material; hide Windows username and private folders; do not show credentials, API keys, private videos or personal account details; do not claim legal clearance or fully automated fact-checking; show actual current outputs only.

## Suggested posting sequence

- Day 1: LinkedIn launch post and X post.
- Day 2: Publish the short demo clip with a link to the repository.
- Day 3: Share the Reddit/developer-community post only in communities whose rules allow project announcements.
- Day 5–7: Post a concrete engineering update (for example, the asset review ledger and its SHA-256 stale-record behaviour), with a short screen capture and a link to the relevant code.

## Channel and publishing note

Only publish to accounts that are actually owned/authorised for this project. The currently connected Buffer Instagram channel is named `velaplanners`; do not use it for this project unless its owner confirms it is the intended channel. Do not buy Buffer credits or upgrade a plan for this campaign.


## Recorded local demo

The first narrated local demo is available at [docs/demo-video/youtube-agent-3-demo.mp4](../docs/demo-video/youtube-agent-3-demo.mp4). It is a designed feature overview, not a live screen recording; see its README for exact scope and limitations.

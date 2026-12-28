# YouTube Agent 3.0 — free launch and outreach pack

Project: https://github.com/evilsaint75/youtube-agent-skill

## Positioning

An open-source, local-first YouTube production workflow for individual creators and small teams. The current prototype combines local drafting, offline narration and transcription, script-to-scene planning, local ComfyUI image generation, FFmpeg assembly, source-backed claim records, technical asset QA, and human visual/rights review.

**Be precise:** this is an active prototype, not a finished autonomous publisher. Google OAuth, read-only YouTube analytics and explicitly approved private/unlisted uploads are implemented. Public publishing, scheduling, automated source retrieval, independent fact verification and legal rights clearance are not. Human rights records are attestations, not legal determinations. Do not imply that the hardware, electricity or internet have zero cost; the promise is no mandatory paid API or cloud-credit dependency.

## Demo links

- [Narrated overview (2m 19s)](https://github.com/evilsaint75/youtube-agent-skill/blob/main/docs/demo-video/youtube-agent-3-demo.mp4)
- [Live local workflow (30s)](https://github.com/evilsaint75/youtube-agent-skill/blob/main/docs/demo-video/live-workflow-demo.mp4)
- [Video notes](https://github.com/evilsaint75/youtube-agent-skill/blob/main/docs/demo-video/README.md)

## Dev.to article draft

### I’m building a local-first YouTube production agent — and keeping the workflow inspectable

Most creator automation tools lean on hosted APIs and subscriptions. I wanted to explore a different approach: a self-hostable production workflow that runs its AI-assisted steps on local hardware and makes important decisions visible to the human operator.

That experiment is **YouTube Agent 3.0**, an open-source Python project for individual creators and small teams.

The current prototype brings together:

- Local model integration through Ollama
- Offline narration and local transcription
- Script-to-scene planning and approximate narration alignment
- Local image generation through ComfyUI, with provenance sidecars
- FFmpeg video assembly, audio normalisation and subtitles
- A source-backed claim ledger with human evidence review
- Per-asset visual review and rights-decision records
- Technical asset checks and fail-closed readiness gates

A design principle runs through the project: a missing approval must not silently become an approval. If an image changes, its SHA-256 changes and the earlier review record becomes stale. If a claim lacks reviewed evidence, readiness stays blocked. If a paid service or hosted fallback would be required, the local workflow stops rather than silently upgrading.

There are important limits. This is an active prototype, not a one-click YouTube business. Private/unlisted uploads require exact human approval; public publishing and scheduling are not implemented. The claim ledger stores operator-supplied evidence; it does not independently verify facts. Rights records are human attestations, not legal clearance. Generated images still need human review, including review of the model licence and intended use.

I’ve published two demos: a narrated overview and a short recording of the local workflow running on a Windows development PC. The latter shows the actual script-planning, offline narration, Whisper transcription, approximate alignment, technical asset QA and local review-sheet steps.

- Repository: https://github.com/evilsaint75/youtube-agent-skill
- Overview video: https://github.com/evilsaint75/youtube-agent-skill/blob/main/docs/demo-video/youtube-agent-3-demo.mp4
- Live workflow video: https://github.com/evilsaint75/youtube-agent-skill/blob/main/docs/demo-video/live-workflow-demo.mp4

I’d value feedback from creators and developers on three questions:

1. Which part of a creator’s workflow should be made easier next?
2. What would make a local install genuinely straightforward on Windows, macOS and Linux?
3. Are the evidence, human-review and rights gates understandable and useful?

Contributions, testing feedback and constructive criticism are welcome.

## Short social post

I’m building YouTube Agent 3.0: an open-source, local-first YouTube production workflow for creators and small teams.

Local drafting, offline narration/transcription, scene planning, ComfyUI visuals, FFmpeg assembly, evidence records and human asset review.

It is an active prototype, not an autonomous YouTube publisher. Private/unlisted uploads require exact human approval; public publishing and scheduling are not implemented. No mandatory paid APIs or cloud credits; no silent paid fallback.

See the actual local workflow: https://github.com/evilsaint75/youtube-agent-skill

## Hacker News — Show HN draft

**Title:** Show HN: YouTube Agent 3.0 – a local-first, open-source video production workflow

**Body:**

I’m building a self-hostable YouTube production workflow for creators and small teams. The current Python prototype combines local Ollama drafting, offline narration/transcription, scene planning, local ComfyUI image generation, FFmpeg assembly, evidence-backed claim records and per-asset human review.

The interesting part is the fail-closed approach: missing evidence or review blocks readiness; changing an asset invalidates its prior SHA-256-bound review; paid/hosted fallback is not silently invoked.

It is still a prototype. Google OAuth, read-only YouTube analytics and explicitly approved private/unlisted uploads are implemented; public publishing, scheduling and automated fact verification are not. Evidence and rights records are human attestations, not independent fact or legal verification.

Repo: https://github.com/evilsaint75/youtube-agent-skill

Live local workflow demo: https://github.com/evilsaint75/youtube-agent-skill/blob/main/docs/demo-video/live-workflow-demo.mp4

I’d especially appreciate feedback on local deployment and which creator workflow to prioritise next.

## Community posting checklist

Before posting anywhere, read the community's current self-promotion rules and use its designated showcase thread/category. Do not cross-post identical copy in multiple communities at once. Participate in discussion and answer technical questions.

Potential free channels to evaluate:
- Dev.to — publish the article above as a technical build log.
- Hacker News — use Show HN only when the repository's quickstart is reproducible and you can stay to answer comments.
- Relevant Reddit communities — choose a community whose rules explicitly allow project showcases; lead with the engineering problem and limitations.
- Python and local-AI community forums — share a concrete reproducible workflow rather than a generic product pitch.
- Curated developer newsletters — submit a concise project description and demo links; editorial inclusion is not guaranteed.
- Awesome lists — only submit to lists whose scope genuinely matches the project and whose contribution rules are met.

Useful starting points:
- https://github.com/dailydotdev/awesome-open-source-promotion
- https://github.com/topics/python
- https://dev.to/
- https://news.ycombinator.com/submit
- https://www.reddit.com/

## Publishing status

This file is a submission pack, not proof of external publication. Do not publish through an account unless it is confirmed to be owned/authorised for this project. The currently connected Buffer channel is an Instagram business account named `velaplanners`; it is not assumed to be the project's account. No Buffer credits, subscriptions or paid promotions are authorised.

# Agent 3.0 Synthetic Demo Workflow

**Purpose:** demonstrate the local research-to-video preparation path with synthetic,
non-sensitive inputs. This is an operator walkthrough, not a production deployment
or proof that YouTube publishing works.

## Safety and scope

- Use only the synthetic text and locally created media in this walkthrough.
- Do not connect a real YouTube account or invoke upload, scheduling, or public-publishing
  operations during the demo.
- Keep the workflow local. Do not enable cloud/paid generation providers.
- Treat generated scripts, claims, images, narration and captions as drafts. A human
  must review factual claims, visual quality and rights before any real use.
- Do not use the sample material as evidence of factual verification or rights clearance.

## 1. Prepare a clean demo project

1. Install the MCP server using the steps in [DEPLOYMENT.md](DEPLOYMENT.md).
2. Start the server with a new, disposable local database and an empty project directory.
3. Confirm the server's read-only status and doctor diagnostics report the expected
   local environment. Resolve reported missing prerequisites before continuing.
4. Use a project name such as `agent3-synthetic-demo`; do not place private media or
   credentials in this directory.

Synthetic brief:

> Create a short educational explainer about why the sky appears blue. Audience:
> curious beginners. Tone: clear and calm. Target length: about 60 seconds.
> Use no named people, brands, current events, or claims requiring live research.

This brief is deliberately simple. It is a workflow fixture, not a substitute for
research or source verification.

## 2. Draft and inspect the editorial plan

1. Use the local script-drafting capability with the synthetic brief.
2. Review the returned script manually. Reject unsupported specifics and revise any
   wording that implies certainty beyond the brief.
3. Create a structured scene plan from the reviewed script using the scene-planning
   capability.
4. Keep the scene prompts descriptive and generic. Do not include copyrighted
   characters, logos, real-person likenesses or instructions to imitate a living artist.
5. If the claim ledger is demonstrated, enter only synthetic example claims and
   explicitly operator-supplied evidence. Do not treat a model suggestion as evidence.

Expected review artefacts: a draft script, a scene plan and an operator review record.
The content remains unverified until a human has checked it.

## 3. Create local production assets

1. If local narration is available, generate narration from the reviewed script using
   an installed offline speech engine.
2. If ComfyUI is installed and configured locally, generate a small number of still
   images from the reviewed scene prompts. Otherwise use simple locally-created
   placeholder images.
3. Record the origin and licence status of every image. Mark generated assets as
   requiring human review; do not mark rights as cleared merely because an image was
   generated locally.
4. Build a contact sheet and inspect every scene image. Replace malformed, irrelevant
   or unsuitable assets before rendering.

Do not download models or enable a paid provider as part of this zero-spend demo.

## 4. Render and run technical QA

1. Assemble the scene images and optional narration into a local video using the
   FFmpeg pipeline.
2. If a local transcription tool is installed, create an SRT sidecar and inspect
   cue order, timing and text. Semantic agreement between captions and speech still
   needs human review.
3. Run the available video/audio QA checks. Review stream presence, dimensions,
   duration, black frames, silence, clipping and loudness results.
4. Play the rendered MP4 from beginning to end. Technical QA does not establish
   factual accuracy, accessibility, creative quality or legal rights.

Expected output: a local MP4, optional SRT, scene contact sheet and QA report.

## 5. Demonstrate review gates without publishing

1. Inspect the asset-review and rights-attestation history for the demo assets.
2. Confirm the review state accurately reflects what a human has and has not checked.
3. Inspect the upload approval readiness/reporting path only if needed to show the
   gate. Do not create an upload approval and do not call an upload tool.
4. Do not connect an account, grant upload scope, or publish anything during this
   synthetic workflow.

## 6. Capture a reproducible demo record

Record the following in a local notes file (not in source control if it contains
private paths):

- Git commit and Python version.
- Which optional local providers were available.
- Whether narration, image generation and transcription were used.
- Output video dimensions and duration.
- QA results and any warnings.
- Human review decisions and unresolved rights/factual checks.

For repository screenshots, use synthetic content only and hide usernames, private
paths, account identifiers and tokens.

## What this demo proves — and does not prove

A successful run demonstrates a local synthetic editorial and media-preparation
workflow on the operator's machine. It does **not** demonstrate production hosting,
multi-user isolation, PostgreSQL, distributed workers, automated source discovery,
automated truth assessment, YouTube OAuth isolation, upload reconciliation, scheduling,
public publishing, or a successful non-production YouTube end-to-end upload.

See [ROADMAP.md](ROADMAP.md) and
[YOUTUBE_UPLOAD_VALIDATION.md](YOUTUBE_UPLOAD_VALIDATION.md) for the remaining
release gates.

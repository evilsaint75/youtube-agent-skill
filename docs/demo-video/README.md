# YouTube Agent 3.0 — demonstration video

[Watch the 139-second demonstration video](youtube-agent-3-demo.mp4)

![YouTube Agent 3.0 demo opening frame](preview-01.png)

This demonstration was assembled locally on the Windows development PC using Windows System.Speech, FFmpeg and a locally generated scene asset. It uses a synthetic project narrative and does not contain private creator footage or account credentials.

## Chapters

1. Project goal and local-first design.
2. Script-to-scene planning and approximate narration alignment.
3. Local ComfyUI image generation and technical asset QA.
4. Offline narration, whisper.cpp transcription, subtitles and FFmpeg assembly.
5. Claim evidence, per-asset human review and fail-closed readiness.
6. Current prototype limitations and invitation to contribute.

## Important scope notes

- The scene image shown is a smoke-test asset and is not rights-cleared.
- Human review and rights decisions are attestations, not legal clearance.
- Claim evidence is operator-supplied; independent fact verification is not implemented.
- YouTube OAuth, upload and analytics are not implemented.
- This is a narrated feature overview with designed slides, not a live screen recording of every tool operation.
- The video uses local Windows System.Speech narration and FFmpeg subtitle burn-in. The SRT file is included alongside it.
## Live workflow recording

[Watch the 30-second live local workflow recording](live-workflow-demo.mp4).

This is a genuine desktop capture of the Agent 3.0 Python workflow running on the Windows development PC. The recording shows the actual terminal output for script planning, offline narration, Whisper transcription, approximate narration alignment, technical scene asset QA and creation of the local review sheet. The captured terminal region is enlarged for readability and has locally generated narration and captions added.

The capture shows a single-scene smoke test using an existing generated image asset. The review sheet reports approval as false: no human visual approval or rights clearance is implied. The accompanying [repeatable workflow runner](live_workflow_demo.py) executes the same local steps.

# YouTube Agent 3.0 — Master Project Handover

Last updated: 2026-12-31 (UTC)
Repository: https://github.com/evilsaint75/youtube-agent-skill
Local project root (Windows): `C:\Users\markg\Developer\youtube-agent-skill\agent-3`
MCP server: `agent-3\mcp-server`
Python environment: `agent-3\mcp-server\.venv\Scripts\python.exe`
Entry point: `agent-3\mcp-server\server.py`
SQLite database: `agent-3\mcp-server\data\agent3.sqlite3`

## Operating requirements
- Preserve the existing local installation and data. Do not reinstall, rebuild, delete, or reset unless a verified issue requires it.
- Zero incremental spend: no paid APIs, subscriptions, trials, credits, or paid fallbacks.
- Local-first production using the user's hardware and local models.
- Do not upload, publish, schedule, authorize OAuth, or change public channel state without explicit approval.
- Never describe the product as complete until the local end-to-end production pipeline has been run and verified.
- Keep human review gates for scripts, scene assets, factual claims, and final video.
- Make progress without repeatedly asking the user to restate context. Keep this handover updated at milestones.

## Local machine and tool access
- Windows workstation: `markpc`, Desktop Commander device ID `194ba9f7-ce31-4bc5-a0fa-39c08a7bc794`.
- Desktop Commander reported monthly usage at 99% and paused/disabled calls. Do not retry until availability resets.
- MacBookPro was online; DESKTOP-8NSPK4N was offline at last check.
- ChatGPT-to-local Agent 3 MCP connection is not verified. A Codex config previously recognized 66 tools, but ChatGPT desktop `/mcp` did not show a confirmed connection.
- GitHub integration is available and can read/write the repository and inspect Actions. Cloud CI cannot validate local Ollama, ComfyUI, or RTX 3060 Ti behavior.
- Do not claim that GitHub changes have been deployed to the local workstation.

## Local implementation and evidence already recorded
- Worker/runtime: lease and attempt store, orphan scan/recovery dry-run, transactional job claiming, lease heartbeat/fencing, bounded retries/backoff, validated result persistence and audit.
- Runtime handlers allowlist local work: draft script, plan scenes, generate local scene images, generate narration, transcribe audio, render video, inspect video. No upload/publication/scheduling/deletion handlers.
- Workflow state: narration -> transcription validation -> manifest update -> render -> inspect -> awaiting final review; QA failure -> qa_failed.
- Research: feeds from ScienceDaily, NASA, Smithsonian, BBC Science/Environment. Candidate selection remains explicit/manual with editorial ratings; no automatic topic selection.
- ComfyUI: existing Comfy Desktop found and started (no reinstall/model downloads); backend `127.0.0.1:8188`, ComfyUI 0.50.0/app 1.4.0. RTX 3060 Ti 8GB. SD1.5 and DreamShaper checkpoints. A local 512x512, 10-step SD1.5 image smoke test succeeded, seed 314159, output and sidecar created, temporary files cleaned. Rights still require human review.
- Qwen local script smoke test: structural validation passed once, but 1-minute script was 203 spoken words (target 90–175) and correctly held. Duration validation now blocks out-of-range scripts. Prompt target 125–140 spoken words/minute, hard range 90–175.
- Scene planner local patch extracts spoken narration from Opening Hook, Scene N, Closing, excludes visual suggestions and factual checklist, and falls back for legacy free-form scripts.
- Synthetic integration test only: selected synthetic feed candidate -> local Qwen draft -> held for script review; test-only reviewer advanced to scene review. No real candidate selected and no real production workflow run.

## Test evidence
- Before the latest scene-planner patch: full suite 938 passed, 7 skipped.
- After local planner patch: focused suite 69 passed; Ruff passed on six changed source/test files.
- The full suite has not yet been rerun after the final planner change.
- No real end-to-end video production run has been verified.
- No public upload, publication, scheduling, or OAuth action has occurred.

## Current GitHub work — PR #96
PR: https://github.com/evilsaint75/youtube-agent-skill/pull/96
Branch: `fix/structured-script-scene-planning`
Base: `main` at `96c4e1a3d33637518630c747ec57cd730160cdef`
Latest branch commit: `6494be92fae5c6646be07b756b097feb4716714`
Purpose: fix structured-script scene planning so only spoken narration is split and counted; exclude title/promise/visual suggestions/factual notes; retain legacy free-form fallback; add regression test. Also committed durable project handover and new-chat starter files.
- Original CI failure: Ruff FURB167 flagged `re.I` aliases in `scene_planner.py`; both were fixed to `re.IGNORECASE` in commit `08e1ae63486e9d86494c747124d0350c0f52984d`.
- Latest branch-head CI run `53030400742`: **passed on Ubuntu and Windows**. Both jobs completed successfully, including install, exact MCP runtime check, lint, compile, test, dependency consistency, security audit, static security scan, wheel build, and clean-environment CLI smoke test.
- Duplicate run `53030403412`: Ubuntu passed; Windows was still running at the last poll. The fully green run above is sufficient evidence for the current branch head.
- Earlier failed runs `53030006495` and `53029996800` were for the pre-lint-fix commit and are superseded.
- PR remains open, draft, unmerged; GitHub reports mergeable. Do not merge blindly: local installation contains additional work not necessarily present on GitHub main.
- CI: https://github.com/evilsaint75/youtube-agent-skill/actions/runs/53030400742

## Next actions (continue without asking user)
1. Review the complete PR diff and check all four changed files, including continuity docs, for correctness and accidental scope.
2. Check branch CI after any further commit; preserve the green result for current commit `6494be92fae5c6646be07b756b097feb4716714`.
3. Continue improving coverage for structured narration and duration validation; add regression tests and run full GitHub CI.
4. Once Desktop Commander is available again, resume local workstation checks without reinstalling or disturbing data: confirm local changes, run full pytest/Ruff, verify MCP connection, then exercise a real local workflow through script -> scene plan -> image/narration -> transcription -> render -> inspect. Keep human approval gates.
5. Keep PR draft/unmerged until local/main divergence and deployment implications are understood.
6. Update this handover and the new-chat starter at every material milestone.

## New-chat starter
Continue the existing YouTube Agent 3.0 project from this handover. Do not ask the user to repeat context. Work proactively and report only verified outcomes. Preserve the existing local installation and SQLite data. Maintain zero incremental cost. Do not publish/upload/schedule or make OAuth/public-channel changes. First check PR #96 CI and continue from the latest branch commit. Be explicit about what is verified in GitHub CI versus what remains unverified on the local Windows workstation.

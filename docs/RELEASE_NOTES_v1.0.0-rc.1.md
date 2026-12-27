# YouTube Agent 3.0 — v1.0.0 release candidate 1

**Status:** Release candidate for testing, not a production-stability guarantee.

## Included

- Local Ollama integration and local-only provider status.
- Offline narration and whisper.cpp transcription.
- Script-to-scene planning and approximate narration alignment.
- Local ComfyUI image generation with provenance sidecars and bounded batches.
- FFmpeg video assembly, continuous narration, loudness normalisation and subtitles.
- Technical image/video QA.
- Source-backed claim ledger with human evidence review and local source snapshots.
- Local HTML scene review sheets.
- Per-asset, SHA-256-bound visual review and rights-decision history.
- Fail-closed readiness checks and a zero-paid-fallback policy.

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

## Validation

- Fresh Windows clone and editable install completed successfully on Python 3.11.
- 121 automated tests passed.
- Package import succeeded.

## Important limitations

- This is a prototype and release candidate.
- YouTube OAuth, upload, publication and analytics are not implemented.
- Automatic web source retrieval and independent fact verification are not implemented.
- Claim and rights decisions are human-entered attestations, not legal clearance or independent verification.
- Model and generated-asset licences must be checked separately before commercial use.
- SQLite storage is local development persistence, not a production multi-user database.
- Local production tools and model weights are separate prerequisites and are not downloaded by this package.

## Cost policy

No paid services, trials, subscriptions, credit purchases or automatic paid fallbacks are used or required by the core local workflow. Hardware, electricity and internet access may still incur costs. Stop when a free quota is exhausted; do not silently upgrade.

Please report reproducible issues through the repository's issue templates.

# Agent 3.0 MCP Server

This is the first executable foundation for YouTube Agent 3.0.

## Current capabilities

- MCP server bootstrap.
- Local SQLite persistence for work items.
- Idempotent work-item creation.
- Guarded job-state transitions.
- Fail-closed classification of action types.
- Tests and GitHub Actions CI.

The server can record a plan but **does not execute it**. It does not connect to YouTube, create media, upload, schedule, publish, spend money or run background jobs. Public, paid and sensitive work items are stored as blocked.

## Requirements

- Python 3.11+
- Virtual environment

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python server.py
```

Windows PowerShell:

```powershell
.venv\\Scripts\\Activate.ps1
```

The MCP server uses `./data/agent3.sqlite3` by default. Override with `YOUTUBE_AGENT_DB`. The database is local development storage; do not use it as a shared production database.

## Tools

- `agent3_status` — capability status and limitations.
- `create_work_item` — persist a JSON work item; no external action is run.
- `get_work_item` — retrieve a work item by ID.

Example work-item kinds include `research`, `analytics_read`, `draft_script`, `draft_metadata`, `draft_thumbnail`, `generate_media`, `upload_private`, `schedule_publication`, `publish_public` and `post_comment`. Unknown kinds are rejected. Paid/public/sensitive kinds are blocked.

## Tests

```bash
pytest -q
```

## Next

Implement a durable worker and approval service, then PostgreSQL/migrations, OAuth and read-only YouTube integrations. Only after reconciliation and end-to-end tests should upload/publishing tools be exposed.

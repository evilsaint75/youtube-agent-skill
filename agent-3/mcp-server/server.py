"""YouTube Agent 3.0 MCP server.

The initial server persists planning work items locally. It does not execute
jobs or connect to YouTube. Public, paid and sensitive work items are blocked
until a future approval service and execution worker are implemented.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from youtube_agent.domain import JobStatus
from youtube_agent.policy import action_tier
from youtube_agent.store import JobStore

mcp = FastMCP("YouTube Agent 3.0")
DEFAULT_DB = Path(os.environ.get("YOUTUBE_AGENT_DB", "./data/agent3.sqlite3"))
store = JobStore(DEFAULT_DB)


@mcp.tool()
def agent3_status() -> dict[str, Any]:
    """Report implemented capabilities and honest implementation boundaries."""
    return {
        "name": "YouTube Agent 3.0",
        "version": "0.2.0",
        "status": "foundation_scaffold",
        "implemented": [
            "MCP server bootstrap",
            "SQLite local job persistence",
            "idempotent work-item creation",
            "guarded job state transitions",
            "fail-closed action policy classification",
            "unit tests and GitHub Actions CI workflow",
        ],
        "not_implemented": [
            "YouTube OAuth and API integration",
            "research provider adapters",
            "media generation and rendering",
            "durable production worker/scheduler",
            "human approval service and UI",
            "production PostgreSQL storage and migrations",
            "upload, scheduling and public publishing",
            "analytics collection and experiments",
        ],
        "side_effects_enabled": False,
        "database": str(DEFAULT_DB),
    }


@mcp.tool()
def create_work_item(
    channel_id: str,
    kind: str,
    payload_json: str,
    idempotency_key: str,
) -> dict[str, Any]:
    """Persist a plan/work item; this tool never executes external actions.

    Read-only and draft work is queued. Paid, public or sensitive action types
    are stored as blocked. A duplicate idempotency key returns the original
    item rather than creating a second one.
    """
    try:
        payload = json.loads(payload_json)
    except json.JSONDecodeError as exc:
        raise ValueError("payload_json must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("payload_json must decode to a JSON object")

    tier = action_tier(kind)
    if tier is None:
        raise ValueError("Unknown work-item kind; policy fails closed")
    blocked = tier in {"metered", "public", "sensitive"}
    job = store.create_job(
        channel_id=channel_id,
        kind=kind,
        payload=payload,
        idempotency_key=idempotency_key,
        blocked=blocked,
    )
    return job.to_dict()


@mcp.tool()
def get_work_item(job_id: str) -> dict[str, Any] | None:
    """Read a persisted work item by its ID."""
    job = store.get_job(job_id)
    return job.to_dict() if job else None


if __name__ == "__main__":
    mcp.run()

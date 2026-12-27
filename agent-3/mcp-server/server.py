"""YouTube Agent 3.0 MCP server.

Planning and local video assembly only. It does not connect to YouTube or
execute paid generation, uploads, scheduling, or public publishing.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
from typing import Any
from mcp.server.fastmcp import FastMCP
from youtube_agent.policy import action_tier
from youtube_agent.store import JobStore
from youtube_agent.video_pipeline import load_project, render_project, validate_project

mcp = FastMCP("YouTube Agent 3.0")
DEFAULT_DB = Path(os.environ.get("YOUTUBE_AGENT_DB", "./data/agent3.sqlite3"))
store = JobStore(DEFAULT_DB)

@mcp.tool()
def agent3_status() -> dict[str, Any]:
    """Report implemented capabilities and honest implementation boundaries."""
    return {
        "name": "YouTube Agent 3.0", "version": "0.3.0",
        "status": "local_video_assembly_slice",
        "implemented": [
            "MCP server and local SQLite work-item persistence",
            "idempotent work-item creation and guarded state transitions",
            "fail-closed action policy classification",
            "faceless-video manifest validation",
            "local FFmpeg assembly of still-image scenes with optional narration",
            "unit tests and GitHub Actions CI workflow",
        ],
        "not_implemented": [
            "AI image/video generation and text-to-speech providers",
            "automated research, scripting and claim-level fact checking",
            "caption generation and automated audiovisual quality analysis",
            "YouTube OAuth, upload, scheduling and public publishing",
            "durable production workers, approval service and UI",
            "production PostgreSQL storage and analytics",
        ],
        "side_effects_enabled": False, "database": str(DEFAULT_DB),
    }

@mcp.tool()
def create_work_item(channel_id: str, kind: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    """Persist a plan; this tool never executes external actions."""
    try:
        payload = json.loads(payload_json)
    except json.JSONDecodeError as exc:
        raise ValueError("payload_json must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("payload_json must decode to a JSON object")
    tier = action_tier(kind)
    if tier is None:
        raise ValueError("Unknown work-item kind; policy fails closed")
    job = store.create_job(channel_id=channel_id, kind=kind, payload=payload,
        idempotency_key=idempotency_key, blocked=tier in {"metered", "public", "sensitive"})
    return job.to_dict()

@mcp.tool()
def get_work_item(job_id: str) -> dict[str, Any] | None:
    """Read a persisted work item by its ID."""
    job = store.get_job(job_id)
    return job.to_dict() if job else None

@mcp.tool()
def validate_video_project(project_path: str) -> dict[str, Any]:
    """Validate a faceless-video JSON manifest and report missing assets/rights notes."""
    project = load_project(project_path)
    return validate_project(project).to_dict()

@mcp.tool()
def render_faceless_video(project_path: str, output_path: str) -> dict[str, Any]:
    """Render a local MP4 from still-image scenes and optional narration.

    Requires FFmpeg. Uses only local project assets. This does not publish,
    upload, generate media, or verify copyright ownership.
    """
    return render_project(project_path, output_path)

if __name__ == "__main__":
    mcp.run()

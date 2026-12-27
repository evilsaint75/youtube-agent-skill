"""YouTube Agent 3.0 MCP server.

Local-first planning, script drafting, narration and video assembly. No paid
providers, uploads, scheduling or public publishing are executed here.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from youtube_agent.local_media import DEFAULT_WHISPER_MODEL, inspect_video, transcribe_audio
from youtube_agent.local_providers import (
    DEFAULT_LOCAL_MODEL,
    LocalNarrator,
    OllamaLocalTextProvider,
    local_stack_status,
)
from youtube_agent.policy import action_tier
from youtube_agent.scene_alignment import write_aligned_scene_plan
from youtube_agent.scene_planner import write_scene_plan
from youtube_agent.store import JobStore
from youtube_agent.video_pipeline import load_project, render_project, validate_project

mcp = FastMCP("YouTube Agent 3.0")
DEFAULT_DB = Path(os.environ.get("YOUTUBE_AGENT_DB", "./data/agent3.sqlite3"))
store = JobStore(DEFAULT_DB)


@mcp.tool()
def agent3_status() -> dict[str, Any]:
    """Report implemented capabilities and honest implementation boundaries."""
    return {
        "name": "YouTube Agent 3.0", "version": "0.4.0",
        "status": "local_ai_production_slice",
        "implemented": [
            "MCP server and local SQLite work-item persistence",
            "idempotent work-item creation and guarded state transitions",
            "fail-closed zero-cost action policy",
            "local Ollama script drafting over loopback only",
            "offline macOS Speech, Windows Speech or eSpeak NG narration",
            "faceless-video manifest validation",
            "deterministic script-to-scene timing and visual prompt planning",
            "approximate scene-boundary alignment to local Whisper SRT narration timestamps",
            "local FFmpeg assembly of still-image scenes with optional narration",
            "local whisper.cpp SRT transcription adapter (installed base.en model)",
            "automated black-frame and silence QA via FFmpeg/FFprobe",
            "optional SRT sidecar attachment and subtitle burn-in",
            "fail-closed approval-readiness report from rights, captions and QA",
            "unit tests and GitHub Actions CI workflow",
        ],
        "not_implemented": [
            "local image/video generation and automatic visual asset creation",
            "automated research and claim-level fact checking",
            "YouTube OAuth, upload, scheduling and public publishing",
            "durable production workers, approval service and UI",
            "production PostgreSQL storage and analytics",
        ],
        "local_stack": local_stack_status().to_dict(),
        "side_effects_enabled": False, "database": str(DEFAULT_DB),
    }


@mcp.tool()
def local_ai_status() -> dict[str, Any]:
    """Inspect local Ollama, offline TTS, FFmpeg and FFprobe; no external calls."""
    return local_stack_status().to_dict()


@mcp.tool()
def draft_video_script(topic: str, audience: str, target_minutes: int = 5,
                       style: str = "documentary", source_notes: str = "",
                       model: str = DEFAULT_LOCAL_MODEL) -> dict[str, Any]:
    """Draft a script with local Ollama; source notes and factual claims need review."""
    text = OllamaLocalTextProvider(model).draft_video_script(
        topic=topic, audience=audience, source_notes=source_notes,
        target_minutes=target_minutes, style=style,
    )
    return {
        "script": text,
        "provider": "ollama-local",
        "model": model,
        "incremental_cost": 0,
        "hosted_fallback": False,
        "fact_check_required": True,
    }


@mcp.tool()
def plan_script_scenes(script: str, output_path: str, title: str = "Untitled video",
                      aspect_ratio: str = "16:9", target_scene_seconds: int = 8,
                      words_per_minute: int = 150) -> dict[str, Any]:
    """Create a deterministic timed scene plan and visual prompts from a reviewed script.

    This writes a manifest draft only. It does not generate/download images,
    verify facts or rights, render, upload, or publish.
    """
    return write_scene_plan(script, output_path, title=title, aspect_ratio=aspect_ratio,
                            target_scene_seconds=target_scene_seconds,
                            words_per_minute=words_per_minute)


@mcp.tool()
def align_scene_plan_to_narration(scene_plan_path: str, transcript_srt_path: str,
                                  output_path: str) -> dict[str, Any]:
    """Align scene cuts approximately to actual narration timing from a local Whisper SRT.

    This is proportional word-progress alignment, not forced alignment; review
    the resulting cuts against the narration before rendering.
    """
    return write_aligned_scene_plan(scene_plan_path, transcript_srt_path, output_path)


@mcp.tool()
def synthesize_narration(text: str, output_path: str,
                         voice: str = "auto", speed: int = 175) -> dict[str, Any]:
    """Create a WAV file using platform built-in speech or offline eSpeak NG."""
    return LocalNarrator().synthesize(
        text, output_path, voice=voice, speed=speed,
    )


@mcp.tool()
def transcribe_audio_local(audio_path: str, output_srt_path: str,
                          model_path: str = str(DEFAULT_WHISPER_MODEL),
                          language: str = "en") -> dict[str, Any]:
    """Create SRT subtitles with an already-installed local whisper.cpp model; no downloads."""
    return transcribe_audio(audio_path, output_srt_path, model_path, language)


@mcp.tool()
def inspect_video_quality(video_path: str, black_threshold: float = 0.10,
                          black_min_duration: float = 1.0,
                          silence_threshold_db: int = -45,
                          silence_min_duration: float = 2.0) -> dict[str, Any]:
    """Run local FFmpeg/FFprobe checks for streams, black frames and sustained silence."""
    return inspect_video(video_path, black_threshold=black_threshold,
                         black_min_duration=black_min_duration,
                         silence_threshold_db=silence_threshold_db,
                         silence_min_duration=silence_min_duration)


@mcp.tool()
def create_work_item(channel_id: str, kind: str, payload_json: str,
                     idempotency_key: str) -> dict[str, Any]:
    """Persist a plan; this tool never executes external actions."""
    try:
        payload = json.loads(payload_json)
    except json.JSONDecodeError as exc:
        raise ValueError("payload_json must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise TypeError("payload_json must decode to a JSON object")
    tier = action_tier(kind)
    if tier is None:
        raise ValueError("Unknown work-item kind; policy fails closed")
    job = store.create_job(
        channel_id=channel_id, kind=kind, payload=payload,
        idempotency_key=idempotency_key,
        blocked=tier in {"paid", "free_quota", "public", "sensitive"},
    )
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
    """Render a local MP4, attach/burn optional SRT subtitles, then run media QA.

    Approval readiness fails closed unless operator-confirmed rights, subtitles,
    and automated QA pass. This does not publish, upload, or verify rights.
    """
    return render_project(project_path, output_path)


if __name__ == "__main__":
    mcp.run()

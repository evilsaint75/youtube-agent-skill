"""Read-only command-line diagnostics for the local Agent 3.0 database."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from .domain import utc_now

DEFAULT_DB = Path(os.environ.get("YOUTUBE_AGENT_DB", "./data/agent3.sqlite3"))
REQUIRED_TABLES = {"jobs", "audit_events", "approval_requests", "approval_decisions"}


def inspect_database(database: str | Path) -> dict[str, object]:
    """Inspect an existing SQLite database without creating or migrating it."""
    path = Path(database).expanduser()
    report: dict[str, object] = {
        "database": str(path),
        "exists": path.is_file(),
        "readable": False,
        "integrity": "not_checked",
        "tables": [],
        "missing_tables": sorted(REQUIRED_TABLES),
        "ok": False,
    }
    if not path.is_file():
        report["error"] = "Database file does not exist; diagnostics did not create it."
        return report

    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=5) as db:
            report["readable"] = True
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            report["integrity"] = integrity
            tables = sorted(row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ))
            report["tables"] = tables
            report["missing_tables"] = sorted(REQUIRED_TABLES.difference(tables))
            report["ok"] = integrity == "ok" and not report["missing_tables"]
    except (sqlite3.Error, OSError, ValueError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    return report


def list_workflows(database: str | Path) -> list[dict[str, object]]:
    """Return a read-only summary of persisted production workflows."""
    path = Path(database).expanduser()
    if not path.is_file():
        return []
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=5) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='production_workflows'"
        ).fetchone()
        if not exists:
            return []
        rows = db.execute(
            "SELECT id, channel_id, state, config_json, draft_job_id, scene_job_id, created_at, updated_at "
            "FROM production_workflows ORDER BY updated_at DESC, id"
        ).fetchall()
        has_jobs = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'"
        ).fetchone()
        job_rows = db.execute("SELECT id, kind, status FROM jobs").fetchall() if has_jobs else []
    job_status = {job_id: {"kind": kind, "status": status} for job_id, kind, status in job_rows}
    workflows = []
    for workflow_id, channel_id, state, config_json, draft_job_id, scene_job_id, created_at, updated_at in rows:
        try:
            config = json.loads(config_json)
        except (TypeError, json.JSONDecodeError):
            config = {}
        job_ids = [draft_job_id, scene_job_id]
        if isinstance(config, dict):
            job_ids.extend(
                value for key, value in config.items()
                if key.endswith("_job_id") and isinstance(value, str)
            )
        stage_jobs = [
            {"job_id": job_id, **job_status[job_id]}
            for job_id in dict.fromkeys(job_ids) if job_id in job_status
        ]
        workflows.append({
            "workflow_id": workflow_id, "channel_id": channel_id, "state": state,
            "title": config.get("title") if isinstance(config, dict) else None,
            "topic": config.get("topic") if isinstance(config, dict) else None,
            "stage_jobs": stage_jobs,
            "created_at": created_at, "updated_at": updated_at,
        })
    return workflows

def inspect_queue(database: str | Path) -> dict[str, object]:
    """Summarise job states and worker leases using a read-only connection."""
    path = Path(database).expanduser()
    report: dict[str, object] = {
        "database_exists": path.is_file(), "job_counts": {},
        "active_leases": [], "expired_leases": 0,
        "running_without_lease": [], "ok": False,
    }
    if not path.is_file():
        report["error"] = "Database file does not exist."
        return report
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=5) as db:
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        if "jobs" not in tables:
            report["error"] = "Job table is missing."
            return report
        report["job_counts"] = {status: count for status, count in db.execute(
            "SELECT status, COUNT(*) FROM jobs GROUP BY status ORDER BY status"
        )}
        if "worker_leases" in tables:
            report["running_without_lease"] = [
                row[0] for row in db.execute(
                    "SELECT j.id FROM jobs j LEFT JOIN worker_leases l ON l.job_id=j.id "
                    "WHERE j.status='running' AND l.job_id IS NULL ORDER BY j.updated_at, j.id"
                )
            ]
            now = utc_now()
            leases = db.execute(
                "SELECT job_id, worker_id, expires_at, heartbeat_at, attempt_count "
                "FROM worker_leases ORDER BY expires_at, job_id"
            ).fetchall()
            report["active_leases"] = [
                {"job_id": job, "worker_id": worker, "expires_at": expires,
                 "heartbeat_at": heartbeat, "attempt_count": attempts}
                for job, worker, expires, heartbeat, attempts in leases if expires > now
            ]
            report["expired_leases"] = sum(1 for lease in leases if lease[2] <= now)
        else:
            report["running_without_lease"] = [
                row[0] for row in db.execute(
                    "SELECT id FROM jobs WHERE status='running' ORDER BY updated_at, id"
                )
            ]
        report["ok"] = True
    return report


def safe_worker_output(result: dict[str, object]) -> dict[str, object]:
    """Expose job state without printing generated scripts, media paths or payloads."""
    return {
        key: result[key]
        for key in ("job_id", "status", "error", "audit_recorded")
        if key in result
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="youtube-agent3",
        description="Read-only operational diagnostics for YouTube Agent 3.0.",
    )
    parser.add_argument(
        "--db", type=Path, default=DEFAULT_DB,
        help=f"SQLite database path (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--json", action="store_true", dest="as_json",
        help="Print machine-readable JSON.",
    )
    parser.add_argument(
        "command", choices=("status", "doctor", "worker", "workflows", "queue", "recover"),
        help="status summarizes the database; doctor checks health; worker runs queued local jobs.",
    )
    parser.add_argument(
        "--worker-id", default="local-worker",
        help="Stable local worker identifier (worker command only).",
    )
    parser.add_argument(
        "--poll-seconds", type=float, default=2.0,
        help="Idle polling interval for the worker command (0.1 to 60 seconds).",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Process at most one queued job, then exit (worker command only).",
    )
    parser.add_argument(
        "--min-age-seconds", type=int, default=300,
        help="Minimum age before recovering a running job with no lease (recover command only).",
    )
    recovery_mode = parser.add_mutually_exclusive_group()
    recovery_mode.add_argument(
        "--dry-run", action="store_true",
        help="List eligible orphan jobs without changing their state (recover command only; default).",
    )
    recovery_mode.add_argument(
        "--apply", action="store_true",
        help="Actually requeue eligible orphan jobs (recover command only; explicit opt-in).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "recover":
        from .worker import WorkerLeaseStore, find_orphaned_jobs_readonly

        if not args.db.expanduser().is_file():
            print("Database file does not exist; no recovery was performed.", file=sys.stderr)
            return 1
        try:
            dry_run = not args.apply
            if dry_run:
                recovered = find_orphaned_jobs_readonly(
                    args.db, min_age_seconds=args.min_age_seconds
                )
            else:
                recovered = WorkerLeaseStore(args.db).recover_orphaned_jobs(
                    min_age_seconds=args.min_age_seconds
                )
        except (sqlite3.Error, OSError, ValueError) as exc:
            print(f"Unable to recover orphaned jobs: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        report = {
            "dry_run": dry_run,
            "eligible_job_ids" if dry_run else "recovered_job_ids": recovered,
            "eligible_count" if dry_run else "recovered_count": len(recovered),
        }
        if args.as_json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            action = "Would recover" if dry_run else "Recovered"
            print(f"{action} {len(recovered)} orphaned running job(s).")
            for job_id in recovered:
                print(job_id)
        return 0

    if args.command == "queue":
        try:
            report = inspect_queue(args.db)
        except (sqlite3.Error, OSError, ValueError) as exc:
            print(f"Unable to inspect queue: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(f"Queue database exists: {report['database_exists']}")
            for status, count in report["job_counts"].items():
                print(f"{status}: {count}")
            print(f"Active leases: {len(report['active_leases'])}")
            print(f"Expired leases awaiting recovery: {report['expired_leases']}")
            print(f"Running jobs without a lease: {len(report['running_without_lease'])}")
        return 0 if report["ok"] else 1

    if args.command == "workflows":
        try:
            workflows = list_workflows(args.db)
        except (sqlite3.Error, OSError, ValueError) as exc:
            print(f"Unable to read workflows: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps({"workflows": workflows}, indent=2, sort_keys=True))
        elif not workflows:
            print("No persisted workflows found.")
        else:
            for item in workflows:
                print(
                    f"{item['workflow_id']}  {item['state']}  "
                    f"{item['title'] or item['topic'] or '(untitled)'}  "
                    f"channel={item['channel_id']}"
                )
        return 0

    if args.command == "worker":
        if not 0.1 <= args.poll_seconds <= 60:
            print("poll-seconds must be between 0.1 and 60", file=sys.stderr)
            return 2
        from youtube_agent.runtime import LocalJobRuntime
        from youtube_agent.workflow import LocalWorkflowController

        runtime = LocalJobRuntime(args.db, args.worker_id)
        workflows = LocalWorkflowController(args.db)
        try:
            while True:
                result = runtime.run_once()
                workflows.sync_active()
                if result is not None:
                    print(json.dumps(safe_worker_output(result), sort_keys=True))
                elif args.once:
                    break
                else:
                    time.sleep(args.poll_seconds)
                if args.once:
                    break
        except KeyboardInterrupt:
            return 0
        return 0

    report = inspect_database(args.db)
    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Database: {report['database']}")
        print(f"Exists: {report['exists']}")
        print(f"Readable: {report['readable']}")
        print(f"SQLite integrity: {report['integrity']}")
        print(f"Missing tables: {', '.join(report['missing_tables']) or 'none'}")
        if "error" in report:
            print(f"Error: {report['error']}")
        print(f"Health: {'OK' if report['ok'] else 'CHECK REQUIRED'}")
    return 0 if report["ok"] or args.command == "status" else 1


if __name__ == "__main__":
    sys.exit(main())

import json
import os
import pathlib
import sqlite3
import subprocess

import pytest

from youtube_agent.audit import AuditApprovalStore
from youtube_agent.cli import inspect_database, inspect_queue, main
from youtube_agent.store import JobStore


def test_doctor_reports_healthy_combined_database(tmp_path):
    database = tmp_path / "agent3.sqlite3"
    JobStore(database)
    AuditApprovalStore(database)

    report = inspect_database(database)

    assert report["ok"] is True
    assert report["integrity"] == "ok"
    assert report["missing_tables"] == []


def test_doctor_does_not_create_missing_database(tmp_path):
    database = tmp_path / "missing.sqlite3"

    report = inspect_database(database)

    assert report["ok"] is False
    assert report["exists"] is False
    assert not database.exists()


def test_doctor_detects_incomplete_schema(tmp_path):
    database = tmp_path / "partial.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE jobs (id TEXT)")

    report = inspect_database(database)

    assert report["ok"] is False
    assert "audit_events" in report["missing_tables"]


def test_cli_json_and_doctor_exit_code(tmp_path, capsys):
    database = tmp_path / "missing.sqlite3"

    exit_code = main(["--db", str(database), "--json", "doctor"])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert output["ok"] is False


def test_status_is_informational_for_missing_database(tmp_path, capsys):
    exit_code = main(["--db", str(tmp_path / "missing.sqlite3"), "status"])

    assert exit_code == 0
    assert "CHECK REQUIRED" in capsys.readouterr().out



def test_workflows_command_lists_persisted_workflow_without_mutation(tmp_path, capsys):
    from youtube_agent.workflow import LocalWorkflowController

    database = tmp_path / "agent3.sqlite3"
    controller = LocalWorkflowController(database)
    created = controller.create(
        channel_id="channel-1",
        topic="Ancient maps",
        audience="curious adults",
        output_path=str(tmp_path / "project.json"),
        idempotency_key="workflow-list-test",
        intended_use="noncommercial_youtube",
    )

    exit_code = main(["--db", str(database), "--json", "workflows"])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert len(output["workflows"]) == 1
    item = output["workflows"][0]
    assert item["workflow_id"] == created["workflow_id"]
    assert item["state"] == "drafting_script"
    assert item["topic"] == "Ancient maps"
    assert item["stage_jobs"] == [{
        "job_id": created["draft_job"]["id"],
        "kind": "draft_script",
        "status": "queued",
    }]


def test_workflows_command_handles_missing_database_without_creating_it(tmp_path, capsys):
    database = tmp_path / "missing.sqlite3"

    exit_code = main(["--db", str(database), "--json", "workflows"])

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out) == {"workflows": []}
    assert not database.exists()



def test_queue_diagnostics_report_job_counts_and_live_worker_lease(tmp_path, capsys):
    from youtube_agent.worker import WorkerLeaseStore

    database = tmp_path / "agent3.sqlite3"
    store = JobStore(database)
    job = store.create_job(
        channel_id="channel-1",
        kind="draft_script",
        payload={"topic": "Ancient maps"},
        idempotency_key="queue-diagnostics",
        tenant_id="default",
    )
    lease_store = WorkerLeaseStore(database)
    claimed = lease_store.claim_next("worker-a", lease_seconds=300)
    assert claimed is not None and claimed.id == job.id

    report = inspect_queue(database)
    assert report["ok"] is True
    assert report["job_counts"] == {"running": 1}
    assert report["expired_leases"] == 0
    assert report["active_leases"][0]["worker_id"] == "worker-a"
    assert report["active_leases"][0]["job_id"] == job.id

    exit_code = main(["--db", str(database), "--json", "queue"])
    output = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert output["job_counts"] == {"running": 1}


def test_queue_diagnostics_missing_database_is_read_only(tmp_path, capsys):
    database = tmp_path / "missing.sqlite3"

    report = inspect_queue(database)
    exit_code = main(["--db", str(database), "--json", "queue"])

    assert report["ok"] is False
    assert exit_code == 1
    assert json.loads(capsys.readouterr().out)["database_exists"] is False
    assert not database.exists()


def test_queue_diagnostics_identify_running_jobs_without_leases(tmp_path):
    database = tmp_path / "agent3.sqlite3"
    store = JobStore(database)
    job = store.create_job(
        channel_id="channel-1", kind="draft_script", payload={},
        idempotency_key="orphaned-running", tenant_id="default",
    )
    with sqlite3.connect(database) as db:
        db.execute("UPDATE jobs SET status='running' WHERE id=?", (job.id,))

    report = inspect_queue(database)

    assert report["ok"] is True
    assert report["running_without_lease"] == [job.id]


def test_recover_command_requeues_old_orphaned_job(tmp_path, capsys):
    from datetime import datetime, timedelta

    database = tmp_path / "agent3.sqlite3"
    store = JobStore(database)
    job = store.create_job(
        channel_id="channel-1", kind="draft_script", payload={},
        idempotency_key="cli-orphan-recovery", tenant_id="default",
    )
    with sqlite3.connect(database) as db:
        db.execute("UPDATE jobs SET status='running' WHERE id=?", (job.id,))
    future = (datetime.fromisoformat(job.created_at) + timedelta(seconds=600)).isoformat()
    from youtube_agent.worker import WorkerLeaseStore

    recovered = WorkerLeaseStore(database).recover_orphaned_jobs(
        min_age_seconds=300, now=future
    )
    assert recovered == [job.id]
    assert JobStore(database).get_job(job.id).status.value == "queued"


def test_recover_command_does_not_create_missing_database(tmp_path, capsys):
    database = tmp_path / "missing.sqlite3"

    exit_code = main(["--db", str(database), "recover"])

    assert exit_code == 1
    assert not database.exists()


def test_recover_command_dry_run_reports_without_mutating(tmp_path, capsys):
    from datetime import datetime, timedelta

    database = tmp_path / "agent3.sqlite3"
    store = JobStore(database)
    job = store.create_job(
        channel_id="channel-1", kind="draft_script", payload={},
        idempotency_key="cli-orphan-dry-run", tenant_id="default",
    )
    old_updated_at = (datetime.now().astimezone() - timedelta(seconds=600)).isoformat()
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE jobs SET status='running', updated_at=? WHERE id=?",
            (old_updated_at, job.id),
        )
    from youtube_agent.worker import WorkerLeaseStore

    eligible = WorkerLeaseStore(database).recover_orphaned_jobs(
        min_age_seconds=300, dry_run=True
    )
    assert eligible == [job.id]
    assert JobStore(database).get_job(job.id).status.value == "running"

    exit_code = main([
        "--db", str(database), "--json", "--min-age-seconds", "300",
        "recover",
    ])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["dry_run"] is True
    assert output["eligible_job_ids"] == [job.id]
    assert JobStore(database).get_job(job.id).status.value == "running"


def test_recover_dry_run_does_not_create_lease_tables(tmp_path, capsys):
    from datetime import datetime, timedelta

    database = tmp_path / "legacy.sqlite3"
    store = JobStore(database)
    job = store.create_job(
        channel_id="channel-1", kind="draft_script", payload={},
        idempotency_key="legacy-orphan-preview", tenant_id="default",
    )
    old_updated_at = (datetime.now().astimezone() - timedelta(seconds=600)).isoformat()
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE jobs SET status='running', updated_at=? WHERE id=?",
            (old_updated_at, job.id),
        )

    exit_code = main([
        "--db", str(database), "--json", "--min-age-seconds", "300",
        "recover", "--dry-run",
    ])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["eligible_job_ids"] == [job.id]
    with sqlite3.connect(database) as db:
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert "worker_leases" not in tables
    assert JobStore(database).get_job(job.id).status.value == "running"


def test_worker_console_summary_omits_generated_content():
    from youtube_agent.cli import safe_worker_output

    result = {
        "job_id": "job-1",
        "status": "succeeded",
        "result": {"script": "private generated script body", "output_path": "/private/media.mp4"},
        "audit_recorded": True,
    }

    summary = safe_worker_output(result)

    assert summary == {
        "job_id": "job-1", "status": "succeeded", "audit_recorded": True,
    }
    assert "private generated script body" not in str(summary)
    assert "/private/media.mp4" not in str(summary)


def test_systemd_worker_scripts_have_valid_bash_syntax():
    if os.name == "nt":
        pytest.skip("systemd service scripts require a native POSIX shell")
    scripts_dir = __file__.replace("\\", "/").rsplit("/mcp-server/tests/", 1)[0] + "/scripts"
    for script_name in ("install-worker-user-service.sh", "uninstall-worker-user-service.sh"):
        try:
            result = subprocess.run(
                ["bash", "-n", f"{scripts_dir}/{script_name}"],
                check=False, capture_output=True, text=True,
            )
        except FileNotFoundError:
            return
        assert result.returncode == 0, f"{script_name}: {result.stderr}"


def test_systemd_worker_installer_help_does_not_change_host_state():
    if os.name == "nt":
        pytest.skip("systemd service scripts require a native POSIX shell")
    scripts_dir = __file__.replace("\\", "/").rsplit("/mcp-server/tests/", 1)[0] + "/scripts"
    try:
        result = subprocess.run(
            ["bash", f"{scripts_dir}/install-worker-user-service.sh", "--help"],
            check=False, capture_output=True, text=True,
        )
    except FileNotFoundError:
        return
    assert result.returncode == 0
    assert "systemd worker service" in result.stdout


def test_worker_uninstall_scripts_wait_before_removing_service():
    scripts_dir = __file__.replace("\\", "/").rsplit("/mcp-server/tests/", 1)[0] + "/scripts"
    windows_script = pathlib.Path(f"{scripts_dir}/uninstall-worker-task.ps1").read_text(encoding="utf-8")
    linux_script = pathlib.Path(f"{scripts_dir}/uninstall-worker-user-service.sh").read_text(encoding="utf-8")

    assert "did not stop within 30 seconds" in windows_script
    assert "was not unregistered" in windows_script
    assert "did not stop within 30 seconds" in linux_script
    assert "unit file was left in place" in linux_script


def test_recover_apply_requires_explicit_flag_and_requeues_job(tmp_path, capsys):
    from datetime import datetime, timedelta

    database = tmp_path / "agent3.sqlite3"
    store = JobStore(database)
    job = store.create_job(
        channel_id="channel-1", kind="draft_script", payload={},
        idempotency_key="cli-orphan-apply", tenant_id="default",
    )
    old_updated_at = (datetime.now().astimezone() - timedelta(seconds=600)).isoformat()
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE jobs SET status='running', updated_at=? WHERE id=?",
            (old_updated_at, job.id),
        )

    preview_code = main([
        "--db", str(database), "--json", "--min-age-seconds", "300", "recover",
    ])
    preview = json.loads(capsys.readouterr().out)
    assert preview_code == 0
    assert preview["dry_run"] is True
    assert preview["eligible_job_ids"] == [job.id]
    assert JobStore(database).get_job(job.id).status.value == "running"

    apply_code = main([
        "--db", str(database), "--json", "--min-age-seconds", "300",
        "recover", "--apply",
    ])
    applied = json.loads(capsys.readouterr().out)
    assert apply_code == 0
    assert applied["dry_run"] is False
    assert applied["recovered_job_ids"] == [job.id]
    assert JobStore(database).get_job(job.id).status.value == "queued"

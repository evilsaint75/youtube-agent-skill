import json
import sqlite3

from youtube_agent.audit import AuditApprovalStore
from youtube_agent.cli import inspect_database, main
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

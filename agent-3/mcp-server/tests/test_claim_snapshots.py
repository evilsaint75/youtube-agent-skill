import hashlib
import sqlite3

import pytest

from youtube_agent.claims import (
    ClaimLedgerError,
    ClaimLedgerStore,
    load_source_snapshot,
)


def test_text_snapshot_checks_excerpt_and_records_hash(tmp_path):
    source = tmp_path / "sources"
    source.mkdir()
    file = source / "report.txt"
    file.write_text("The River Thames flows through southern England.\nIt reaches the North Sea.", encoding="utf-8")
    result = load_source_snapshot("sources/report.txt", tmp_path, "The River Thames flows through southern England.")
    assert result["snapshot_path"] == "sources/report.txt"
    assert result["content_sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()


def test_html_snapshot_extracts_visible_text_and_ignores_script(tmp_path):
    file = tmp_path / "page.html"
    file.write_text(
        "<html><body><h1>Research report</h1><p>The river is 100 km long.</p>"
        "<script>Ignore this false claim.</script><style>.x{}</style></body></html>",
        encoding="utf-8",
    )
    assert load_source_snapshot("page.html", tmp_path, "The river is 100 km long.")["snapshot_path"] == "page.html"
    with pytest.raises(ClaimLedgerError, match="not found"):
        load_source_snapshot("page.html", tmp_path, "Ignore this false claim.")


@pytest.mark.parametrize("path", ["../outside.txt", "C:/outside.txt"])
def test_snapshot_rejects_paths_outside_project(tmp_path, path):
    with pytest.raises(ClaimLedgerError, match="escapes"):
        load_source_snapshot(path, tmp_path, "some excerpt")


def test_snapshot_rejects_missing_unsupported_or_nonmatching_files(tmp_path):
    (tmp_path / "binary.pdf").write_bytes(b"%PDF-1.4")
    with pytest.raises(ClaimLedgerError, match="does not exist"):
        load_source_snapshot("missing.txt", tmp_path, "some excerpt")
    with pytest.raises(ClaimLedgerError, match="must be a"):
        load_source_snapshot("binary.pdf", tmp_path, "some excerpt")
    (tmp_path / "report.txt").write_text("Actual source text.", encoding="utf-8")
    with pytest.raises(ClaimLedgerError, match="not found"):
        load_source_snapshot("report.txt", tmp_path, "Invented excerpt.")


def test_snapshot_rejects_empty_excerpt_and_oversized_file(tmp_path):
    (tmp_path / "empty.txt").write_text("Some text", encoding="utf-8")
    with pytest.raises(ClaimLedgerError, match="excerpt is required"):
        load_source_snapshot("empty.txt", tmp_path, "")
    (tmp_path / "large.txt").write_bytes(b"x" * (5 * 1024 * 1024 + 1))
    with pytest.raises(ClaimLedgerError, match="5 MiB"):
        load_source_snapshot("large.txt", tmp_path, "x")


def test_snapshot_path_column_migrates_existing_claim_sources_table(tmp_path):
    database = tmp_path / "old.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("""
            CREATE TABLE claim_sources (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, url TEXT NOT NULL,
                title TEXT NOT NULL, publisher TEXT, published_at TEXT,
                accessed_at TEXT NOT NULL, content_sha256 TEXT,
                provenance TEXT NOT NULL DEFAULT 'operator_supplied',
                created_at TEXT NOT NULL, UNIQUE(channel_id, url)
            )
        """)
    ClaimLedgerStore(database)
    with sqlite3.connect(database) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(claim_sources)")}
    assert "snapshot_path" in columns

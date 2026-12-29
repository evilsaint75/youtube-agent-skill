"""Tests for the source-backed factual claim ledger."""
import hashlib

import pytest

from youtube_agent.claims import ClaimLedgerError, ClaimLedgerStore


def _claim(store, **overrides):
    values = {
        "tenant_id": "tenant-a",
        "channel_id": "channel-a",
        "project_id": "video-001",
        "claim_text": "The river flows through three countries.",
        "idempotency_key": "claim-001",
        "category": "geography",
    }
    values.update(overrides)
    return store.create_claim(**values)


def _evidence(store, claim_id, **overrides):
    values = {
        "tenant_id": "tenant-a",
        "claim_id": claim_id,
        "channel_id": "channel-a",
        "source_url": "https://example.org/report",
        "source_title": "River report",
        "publisher": "Example Institute",
        "published_at": "2025-01-02T10:00:00+00:00",
        "accessed_at": "2026-12-27T10:00:00+00:00",
        "excerpt": "The river crosses three national borders.",
        "relationship": "supports",
        "content_sha256": hashlib.sha256(b"source snapshot").hexdigest(),
        "locator": "Section 2, paragraph 4",
    }
    values.update(overrides)
    return store.add_evidence(**values)


@pytest.fixture
def store(tmp_path):
    return ClaimLedgerStore(tmp_path / "claims.sqlite3")


def test_claim_creation_is_idempotent_and_initially_unverified(store):
    first = _claim(store)
    second = _claim(store)
    assert first["id"] == second["id"]
    assert first["assessment"] == "unverified"
    assert store.list_claims(tenant_id="tenant-a", channel_id="channel-a", project_id="video-001") == [first]


def test_idempotency_key_cannot_be_reused_for_different_claim(store):
    _claim(store)
    with pytest.raises(ClaimLedgerError, match="different claim content"):
        _claim(store, claim_text="A different statement.")


def test_claim_idempotency_checks_category_and_project(store):
    _claim(store)
    with pytest.raises(ClaimLedgerError):
        _claim(store, category="history")
    with pytest.raises(ClaimLedgerError):
        _claim(store, project_id="video-002")


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "javascript:alert(1)",
    "https://user:password@example.org/report",
    "//example.org/report",
    "https://",
])
def test_evidence_rejects_unsafe_or_invalid_urls(store, url):
    claim = _claim(store)
    with pytest.raises(ClaimLedgerError):
        _evidence(store, claim["id"], source_url=url)


def test_evidence_requires_existing_claim_in_same_channel(store):
    claim = _claim(store)
    with pytest.raises(ClaimLedgerError, match="not found in this channel"):
        _evidence(store, claim["id"], channel_id="other-channel")


def test_evidence_records_hash_and_operator_supplied_provenance(store):
    claim = _claim(store)
    evidence = _evidence(store, claim["id"])
    assert evidence["provenance"] == "operator_supplied"
    assert evidence["excerpt_sha256"] == hashlib.sha256(
        b"The river crosses three national borders."
    ).hexdigest()
    assert evidence["content_sha256"] == hashlib.sha256(b"source snapshot").hexdigest()


def test_source_url_cannot_be_reused_with_different_snapshot_metadata(store):
    claim = _claim(store)
    _evidence(store, claim["id"])
    with pytest.raises(ClaimLedgerError, match="different source metadata"):
        _evidence(store, claim["id"], content_sha256=hashlib.sha256(b"changed").hexdigest())


def test_review_is_blocked_without_evidence(store):
    claim = _claim(store)
    with pytest.raises(ClaimLedgerError, match="until evidence is attached"):
        store.review_claim(
            tenant_id="tenant-a", claim_id=claim["id"], channel_id="channel-a", decision="supported",
            reviewer="operator", rationale="No source attached.",
        )


def test_supported_review_requires_supporting_and_no_contradicting_evidence(store):
    claim = _claim(store)
    _evidence(store, claim["id"])
    _evidence(
        store, claim["id"], source_url="https://example.org/counter-report",
        source_title="Counter report", relationship="contradicts",
    )
    with pytest.raises(ClaimLedgerError, match="no unresolved contradicting"):
        store.review_claim(
            tenant_id="tenant-a", claim_id=claim["id"], channel_id="channel-a", decision="supported",
            reviewer="operator", rationale="Conflicting evidence exists.",
        )


def test_human_review_is_recorded_and_visible_in_claim(store):
    claim = _claim(store)
    _evidence(store, claim["id"])
    review = store.review_claim(
        tenant_id="tenant-a", claim_id=claim["id"], channel_id="channel-a", decision="supported",
        reviewer="editor@example.test", rationale="Compared the cited passage with the claim.",
    )
    result = store.get_claim(claim["id"], "channel-a", "tenant-a")
    assert result["assessment"] == "supported"
    assert result["latest_review"]["id"] == review["id"]
    assert len(result["review_history"]) == 1
    assert len(result["evidence"]) == 1


def test_new_evidence_invalidates_previous_assessment(store):
    claim = _claim(store)
    _evidence(store, claim["id"])
    store.review_claim(
        tenant_id="tenant-a", claim_id=claim["id"], channel_id="channel-a", decision="supported",
        reviewer="operator", rationale="Initial evidence review.",
    )
    _evidence(
        store, claim["id"], source_url="https://example.org/new-evidence",
        source_title="New evidence", relationship="context",
    )
    assert store.get_claim(claim["id"], "channel-a", "tenant-a")["assessment"] == "needs_review"


def test_claims_are_scoped_by_channel_and_project(store):
    claim = _claim(store)
    assert store.get_claim(claim["id"], "another-channel", "tenant-a") is None
    assert store.list_claims(tenant_id="tenant-a", channel_id="another-channel") == []
    assert store.list_claims(tenant_id="tenant-a", channel_id="channel-a", project_id="other-project") == []


def test_invalid_assessment_filter_is_rejected(store):
    with pytest.raises(ClaimLedgerError, match="invalid assessment"):
        store.list_claims(tenant_id="tenant-a", channel_id="channel-a", assessment="approved")


def test_evidence_timestamps_must_include_timezone(store):
    claim = _claim(store)
    with pytest.raises(ClaimLedgerError, match="timezone offset"):
        _evidence(store, claim["id"], accessed_at="2026-12-27T10:00:00")
    with pytest.raises(ClaimLedgerError, match="timezone offset"):
        _evidence(store, claim["id"], published_at="2025-01-02T10:00:00")


def test_project_claim_readiness_requires_explicit_no_claims_or_supported_records(store):
    from youtube_agent.claims import assess_project_claim_readiness

    config = {
        "channel_id": "channel-a", "project_id": "video-001",
        "claim_ids": [], "no_factual_claims_confirmed": True,
    }
    assert assess_project_claim_readiness(config, store, tenant_id="tenant-a")["ready"] is True
    config["no_factual_claims_confirmed"] = False
    assert assess_project_claim_readiness(config, store, tenant_id="tenant-a")["ready"] is False


def test_project_claim_readiness_checks_project_and_supported_assessment(store):
    from youtube_agent.claims import assess_project_claim_readiness

    claim = _claim(store)
    config = {
        "channel_id": "channel-a", "project_id": "video-001",
        "claim_ids": [claim["id"]],
    }
    assert assess_project_claim_readiness(config, store, tenant_id="tenant-a")["ready"] is False
    _evidence(store, claim["id"])
    store.review_claim(
        tenant_id="tenant-a", claim_id=claim["id"], channel_id="channel-a", decision="supported",
        reviewer="operator", rationale="Evidence inspected and matched.",
    )
    assert assess_project_claim_readiness(config, store, tenant_id="tenant-a")["ready"] is True
    config["project_id"] = "another-project"
    result = assess_project_claim_readiness(config, store, tenant_id="tenant-a")
    assert result["ready"] is False
    assert any("different project" in item for item in result["blockers"])


def test_snapshot_metadata_is_preserved_with_claim_evidence(store, tmp_path):
    from youtube_agent.claims import load_source_snapshot

    claim = _claim(store)
    source = tmp_path / "source.txt"
    source.write_text("A source sentence confirms this claim.", encoding="utf-8")
    snapshot = load_source_snapshot("source.txt", tmp_path, "A source sentence confirms this claim.")
    evidence = _evidence(
        store, claim["id"], excerpt="A source sentence confirms this claim.",
        content_sha256=snapshot["content_sha256"], snapshot_path=snapshot["snapshot_path"],
    )
    assert evidence["snapshot_path"] == "source.txt"
    assert evidence["content_sha256"] == snapshot["content_sha256"]
    assert store.get_claim(claim["id"], "channel-a", "tenant-a")["evidence"][0]["snapshot_path"] == "source.txt"



def test_claims_are_isolated_by_tenant_even_for_same_channel(store):
    claim = _claim(store)
    assert store.get_claim(claim["id"], "channel-a", "tenant-b") is None
    assert store.list_claims(tenant_id="tenant-b", channel_id="channel-a") == []
    with pytest.raises(ClaimLedgerError, match="not found in this channel"):
        _evidence(store, claim["id"], tenant_id="tenant-b")
    with pytest.raises(ClaimLedgerError, match="not found in this channel"):
        store.review_claim(
            tenant_id="tenant-b", claim_id=claim["id"], channel_id="channel-a",
            decision="supported", reviewer="other", rationale="Wrong tenant.",
        )


def test_legacy_claims_migrate_to_default_tenant(tmp_path):
    import sqlite3

    database = tmp_path / "legacy-claims.sqlite3"
    with sqlite3.connect(database) as db:
        db.executescript("""
            CREATE TABLE claims (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL,
                project_id TEXT NOT NULL DEFAULT '', claim_text TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general', assessment TEXT NOT NULL DEFAULT 'unverified',
                idempotency_key TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(channel_id, idempotency_key)
            );
            CREATE TABLE claim_sources (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
                publisher TEXT, published_at TEXT, accessed_at TEXT NOT NULL, content_sha256 TEXT,
                snapshot_path TEXT, provenance TEXT NOT NULL DEFAULT 'operator_supplied',
                created_at TEXT NOT NULL, UNIQUE(channel_id, url)
            );
            INSERT INTO claims VALUES ('legacy', 'channel-a', 'project', 'Old claim', 'general',
                'unverified', 'legacy-key', '2025', '2025');
        """)
    migrated = ClaimLedgerStore(database)
    assert migrated.get_claim("legacy", "channel-a", "default")["claim_text"] == "Old claim"
    assert migrated.get_claim("legacy", "channel-a", "tenant-a") is None



def test_legacy_unique_constraints_rebuild_preserves_history_and_allows_tenant_duplicates(tmp_path):
    import sqlite3

    database = tmp_path / "legacy-with-history.sqlite3"
    with sqlite3.connect(database) as db:
        db.executescript("""
            CREATE TABLE claims (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL,
                project_id TEXT NOT NULL DEFAULT '', claim_text TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general', assessment TEXT NOT NULL DEFAULT 'unverified',
                idempotency_key TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(channel_id, idempotency_key)
            );
            CREATE TABLE claim_sources (
                id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
                publisher TEXT, published_at TEXT, accessed_at TEXT NOT NULL, content_sha256 TEXT,
                snapshot_path TEXT, provenance TEXT NOT NULL DEFAULT 'operator_supplied',
                created_at TEXT NOT NULL, UNIQUE(channel_id, url)
            );
            CREATE TABLE claim_evidence (
                id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(id),
                source_id TEXT NOT NULL REFERENCES claim_sources(id),
                relationship TEXT NOT NULL, excerpt TEXT NOT NULL, locator TEXT,
                excerpt_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE(claim_id, source_id, relationship, excerpt_sha256)
            );
            CREATE TABLE claim_reviews (
                id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(id),
                decision TEXT NOT NULL, reviewer TEXT NOT NULL, rationale TEXT NOT NULL,
                evidence_count INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            INSERT INTO claims VALUES (
                'legacy-claim', 'channel-a', 'project-a', 'Legacy claim', 'general',
                'supported', 'legacy-key', '2025-01-01', '2025-01-02'
            );
            INSERT INTO claim_sources VALUES (
                'legacy-source', 'channel-a', 'https://example.org/report', 'Legacy source',
                'Example Institute', NULL, '2025-01-02T10:00:00+00:00', NULL, NULL,
                'operator_supplied', '2025-01-02'
            );
            INSERT INTO claim_evidence VALUES (
                'legacy-evidence', 'legacy-claim', 'legacy-source', 'supports',
                'Legacy supporting excerpt', NULL, 'legacy-hash', '2025-01-02'
            );
            INSERT INTO claim_reviews VALUES (
                'legacy-review', 'legacy-claim', 'supported', 'reviewer',
                'Legacy review rationale', 1, '2025-01-03'
            );
        """)

    store = ClaimLedgerStore(database)
    legacy = store.get_claim("legacy-claim", "channel-a", "default")
    assert legacy["claim_text"] == "Legacy claim"
    assert legacy["evidence"][0]["id"] == "legacy-evidence"
    assert legacy["latest_review"]["id"] == "legacy-review"

    other_tenant_claim = _claim(
        store, tenant_id="tenant-b", claim_text="Separate tenant claim",
    )
    other_tenant_evidence = _evidence(
        store, other_tenant_claim["id"], tenant_id="tenant-b",
        source_title="Legacy source", published_at=None, content_sha256=None,
    )
    assert other_tenant_evidence["url"] == "https://example.org/report"
    assert store.get_claim(other_tenant_claim["id"], "channel-a", "tenant-b") is not None

    with sqlite3.connect(database) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        claim_indexes = {
            tuple(row[2] for row in db.execute(f"PRAGMA index_info({index[1]})"))
            for index in db.execute("PRAGMA index_list(claims)") if index[2]
        }
        source_indexes = {
            tuple(row[2] for row in db.execute(f"PRAGMA index_info({index[1]})"))
            for index in db.execute("PRAGMA index_list(claim_sources)") if index[2]
        }
    assert ("tenant_id", "channel_id", "idempotency_key") in claim_indexes
    assert ("channel_id", "idempotency_key") not in claim_indexes
    assert ("tenant_id", "channel_id", "url") in source_indexes
    assert ("channel_id", "url") not in source_indexes


@pytest.mark.parametrize("tenant_id", ["", "   ", "x" * 129, None, 42, "tenant\nother"])
def test_claim_ledger_rejects_invalid_tenant_scope(store, tenant_id):
    with pytest.raises((ValueError, TypeError), match="tenant_id"):
        _claim(store, tenant_id=tenant_id)

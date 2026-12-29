"""Source-backed factual claim ledger.

Stores operator-supplied source provenance and human review decisions. It does
not fetch URLs, validate source credibility, or automatically determine truth.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from .domain import utc_now, validate_tenant_id

RELATIONSHIPS = {"supports", "contradicts", "context"}
DECISIONS = {"supported", "contradicted", "inconclusive", "needs_review"}
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class ClaimLedgerError(ValueError):
    """Invalid claim-ledger input or state."""


def _text(value: str, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ClaimLedgerError(f"{field} is required")
    value = value.strip()
    if len(value) > limit:
        raise ClaimLedgerError(f"{field} must be {limit} characters or fewer")
    return value


def _url(value: str) -> str:
    value = _text(value, "source_url", 2048)
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ClaimLedgerError("source_url must be an absolute HTTP or HTTPS URL")
    if parsed.username or parsed.password:
        raise ClaimLedgerError("source_url must not contain embedded credentials")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ClaimLedgerError("source_url contains an invalid port") from exc
    return value


def _timestamp(value: str | None, field: str, required: bool = False) -> str | None:
    if value is None or value == "":
        if required:
            raise ClaimLedgerError(f"{field} is required")
        return None
    value = _text(value, field, 64)
    from datetime import datetime
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ClaimLedgerError(f"{field} must be an ISO-8601 date/time") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ClaimLedgerError(f"{field} must include a timezone offset")
    return value




class _VisibleHTMLText(HTMLParser):
    """Extract readable page text while ignoring scripts and styles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "svg"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth:
            self.parts.append(data)


def _normalise_excerpt(value: str) -> str:
    return " ".join(value.split())


def load_source_snapshot(
    snapshot_path: str | Path, project_root: str | Path, excerpt: str,
) -> dict[str, str]:
    """Read a local text/HTML source snapshot and verify an excerpt occurs in it."""
    excerpt = _text(excerpt, "excerpt", 4000)
    root = Path(project_root).expanduser().resolve()
    raw_snapshot_path = str(snapshot_path)
    windows_path = PureWindowsPath(raw_snapshot_path)
    if windows_path.is_absolute() or windows_path.drive:
        raise ClaimLedgerError("source snapshot path escapes the project directory")
    path = Path(snapshot_path).expanduser()
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    if not path.is_relative_to(root):
        raise ClaimLedgerError("source snapshot path escapes the project directory")
    if not path.is_file():
        raise ClaimLedgerError("source snapshot file does not exist")
    if path.suffix.lower() not in {".txt", ".md", ".html", ".htm"}:
        raise ClaimLedgerError("source snapshot must be a .txt, .md, .html or .htm file")
    raw = path.read_bytes()
    if len(raw) > 5 * 1024 * 1024:
        raise ClaimLedgerError("source snapshot exceeds the 5 MiB limit")
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ClaimLedgerError("source snapshot must be UTF-8 text or HTML") from exc
    if path.suffix.lower() in {".html", ".htm"}:
        parser = _VisibleHTMLText()
        parser.feed(content)
        content = " ".join(parser.parts)
    if _normalise_excerpt(excerpt) not in _normalise_excerpt(content):
        raise ClaimLedgerError("evidence excerpt was not found in the captured source snapshot")
    return {
        "snapshot_path": path.relative_to(root).as_posix(),
        "content_sha256": hashlib.sha256(raw).hexdigest(),
    }


class ClaimLedgerStore:
    """SQLite-backed claims, source records, evidence links and human review log."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialise()

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialise(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS claims (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    channel_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    claim_text TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    assessment TEXT NOT NULL DEFAULT 'unverified'
                        CHECK (assessment IN ('unverified','supported','contradicted','inconclusive','needs_review')),
                    idempotency_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(tenant_id, channel_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS claim_sources (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    channel_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    publisher TEXT,
                    published_at TEXT,
                    accessed_at TEXT NOT NULL,
                    content_sha256 TEXT,
                    snapshot_path TEXT,
                    provenance TEXT NOT NULL DEFAULT 'operator_supplied'
                        CHECK (provenance IN ('operator_supplied','agent_retrieved')),
                    created_at TEXT NOT NULL,
                    UNIQUE(tenant_id, channel_id, url)
                );
                CREATE TABLE IF NOT EXISTS claim_evidence (
                    id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims(id),
                    source_id TEXT NOT NULL REFERENCES claim_sources(id),
                    relationship TEXT NOT NULL CHECK (relationship IN ('supports','contradicts','context')),
                    excerpt TEXT NOT NULL,
                    locator TEXT,
                    excerpt_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(claim_id, source_id, relationship, excerpt_sha256)
                );
                CREATE TABLE IF NOT EXISTS claim_reviews (
                    id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims(id),
                    decision TEXT NOT NULL CHECK (decision IN ('supported','contradicted','inconclusive','needs_review')),
                    reviewer TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    evidence_count INTEGER NOT NULL CHECK (evidence_count > 0),
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_claims_channel_status
                    ON claims(channel_id, assessment, created_at);
                CREATE INDEX IF NOT EXISTS idx_claim_evidence_claim
                    ON claim_evidence(claim_id, created_at);
            """)
            for table in ("claims", "claim_sources"):
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if "tenant_id" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
            source_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(claim_sources)")
            }
            if "snapshot_path" not in source_columns:
                db.execute("ALTER TABLE claim_sources ADD COLUMN snapshot_path TEXT")
            self._rebuild_legacy_tenant_uniques(db)

    @staticmethod
    def _rebuild_legacy_tenant_uniques(db: sqlite3.Connection) -> None:
        """Replace pre-tenant unique constraints without losing dependent history.

        SQLite cannot drop a table-level UNIQUE constraint. Rebuilding all four
        related tables together keeps evidence/review rows and their foreign
        keys intact. Foreign-key enforcement is disabled only for this
        transaction; the rebuilt schema is checked before commit.
        """
        def unique_column_sets(table: str) -> set[tuple[str, ...]]:
            found: set[tuple[str, ...]] = set()
            for index in db.execute(f"PRAGMA index_list({table})").fetchall():
                if not index["unique"]:
                    continue
                columns = tuple(
                    row["name"]
                    for row in db.execute(f"PRAGMA index_info({index['name']})").fetchall()
                )
                found.add(columns)
            return found

        claim_uniques = unique_column_sets("claims")
        source_uniques = unique_column_sets("claim_sources")
        legacy_claim_unique = ("channel_id", "idempotency_key") in claim_uniques
        legacy_source_unique = ("channel_id", "url") in source_uniques
        tenant_claim_unique = ("tenant_id", "channel_id", "idempotency_key") in claim_uniques
        tenant_source_unique = ("tenant_id", "channel_id", "url") in source_uniques
        if not (
            (legacy_claim_unique and not tenant_claim_unique)
            or (legacy_source_unique and not tenant_source_unique)
        ):
            return

        db.commit()
        db.execute("PRAGMA foreign_keys = OFF")
        try:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE claims_rebuild (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    channel_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    claim_text TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    assessment TEXT NOT NULL DEFAULT 'unverified'
                        CHECK (assessment IN ('unverified','supported','contradicted','inconclusive','needs_review')),
                    idempotency_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(tenant_id, channel_id, idempotency_key)
                );
                CREATE TABLE claim_sources_rebuild (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    channel_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    publisher TEXT,
                    published_at TEXT,
                    accessed_at TEXT NOT NULL,
                    content_sha256 TEXT,
                    snapshot_path TEXT,
                    provenance TEXT NOT NULL DEFAULT 'operator_supplied'
                        CHECK (provenance IN ('operator_supplied','agent_retrieved')),
                    created_at TEXT NOT NULL,
                    UNIQUE(tenant_id, channel_id, url)
                );
                CREATE TABLE claim_evidence_rebuild (
                    id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims_rebuild(id),
                    source_id TEXT NOT NULL REFERENCES claim_sources_rebuild(id),
                    relationship TEXT NOT NULL CHECK (relationship IN ('supports','contradicts','context')),
                    excerpt TEXT NOT NULL,
                    locator TEXT,
                    excerpt_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(claim_id, source_id, relationship, excerpt_sha256)
                );
                CREATE TABLE claim_reviews_rebuild (
                    id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims_rebuild(id),
                    decision TEXT NOT NULL CHECK (decision IN ('supported','contradicted','inconclusive','needs_review')),
                    reviewer TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    evidence_count INTEGER NOT NULL CHECK (evidence_count > 0),
                    created_at TEXT NOT NULL
                );
                INSERT INTO claims_rebuild
                    SELECT id, tenant_id, channel_id, project_id, claim_text, category,
                           assessment, idempotency_key, created_at, updated_at FROM claims;
                INSERT INTO claim_sources_rebuild
                    SELECT id, tenant_id, channel_id, url, title, publisher, published_at,
                           accessed_at, content_sha256, snapshot_path, provenance, created_at
                    FROM claim_sources;
                INSERT INTO claim_evidence_rebuild
                    SELECT id, claim_id, source_id, relationship, excerpt, locator,
                           excerpt_sha256, created_at FROM claim_evidence;
                INSERT INTO claim_reviews_rebuild
                    SELECT id, claim_id, decision, reviewer, rationale, evidence_count, created_at
                    FROM claim_reviews;
                DROP TABLE claim_evidence;
                DROP TABLE claim_reviews;
                DROP TABLE claims;
                DROP TABLE claim_sources;
                ALTER TABLE claims_rebuild RENAME TO claims;
                ALTER TABLE claim_sources_rebuild RENAME TO claim_sources;
                ALTER TABLE claim_evidence_rebuild RENAME TO claim_evidence;
                ALTER TABLE claim_reviews_rebuild RENAME TO claim_reviews;
                CREATE INDEX idx_claims_channel_status
                    ON claims(channel_id, assessment, created_at);
                CREATE INDEX idx_claim_evidence_claim
                    ON claim_evidence(claim_id, created_at);
            """)
            violations = db.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise ClaimLedgerError("legacy claims migration produced invalid foreign keys")
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _claim_dict(row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        result["latest_review"] = None
        return result

    def create_claim(
        self, *, tenant_id: str, channel_id: str, claim_text: str, idempotency_key: str,
        project_id: str = "", category: str = "general",
    ) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        channel_id = _text(channel_id, "channel_id", 200)
        claim_text = _text(claim_text, "claim_text", 2000)
        idempotency_key = _text(idempotency_key, "idempotency_key", 200)
        project_id = _text(project_id, "project_id", 200) if project_id else ""
        category = _text(category, "category", 80)
        now, claim_id = utc_now(), str(uuid4())
        with self._connect() as db:
            db.execute(
                """INSERT OR IGNORE INTO claims
                   (id,tenant_id,channel_id,project_id,claim_text,category,assessment,idempotency_key,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,'unverified',?,?,?)""",
                (claim_id, tenant_id, channel_id, project_id, claim_text, category, idempotency_key, now, now),
            )
            row = db.execute(
                "SELECT * FROM claims WHERE tenant_id=? AND channel_id=? AND idempotency_key=?",
                (tenant_id, channel_id, idempotency_key),
            ).fetchone()
            if (
                row["claim_text"] != claim_text
                or row["project_id"] != project_id
                or row["category"] != category
            ):
                raise ClaimLedgerError("idempotency_key already exists for different claim content")
            return self._claim_dict(row)

    def add_evidence(
        self, *, tenant_id: str, claim_id: str, channel_id: str, source_url: str,
        source_title: str, excerpt: str, relationship: str,
        publisher: str | None = None, published_at: str | None = None,
        accessed_at: str, content_sha256: str | None = None,
        snapshot_path: str | None = None, locator: str | None = None,
    ) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        claim_id = _text(claim_id, "claim_id", 64)
        channel_id = _text(channel_id, "channel_id", 200)
        source_url = _url(source_url)
        source_title = _text(source_title, "source_title", 500)
        excerpt = _text(excerpt, "excerpt", 4000)
        if relationship not in RELATIONSHIPS:
            raise ClaimLedgerError(f"relationship must be one of {sorted(RELATIONSHIPS)}")
        accessed_at = _timestamp(accessed_at, "accessed_at", required=True)
        published_at = _timestamp(published_at, "published_at")
        if content_sha256 is not None and not _SHA256.fullmatch(content_sha256):
            raise ClaimLedgerError("content_sha256 must be a 64-character SHA-256 hex digest")
        publisher = _text(publisher, "publisher", 300) if publisher else None
        locator = _text(locator, "locator", 500) if locator else None
        snapshot_path = _text(snapshot_path, "snapshot_path", 1000) if snapshot_path else None
        if snapshot_path and (
            Path(snapshot_path).is_absolute()
            or ".." in Path(snapshot_path).parts
        ):
            raise ClaimLedgerError("snapshot_path must be relative and remain inside the project")
        excerpt_hash = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
        source_id, evidence_id, now = str(uuid4()), str(uuid4()), utc_now()
        with self._connect() as db:
            claim = db.execute(
                "SELECT id FROM claims WHERE id=? AND tenant_id=? AND channel_id=?", (claim_id, tenant_id, channel_id)
            ).fetchone()
            if claim is None:
                raise ClaimLedgerError("claim not found in this channel")
            db.execute(
                """INSERT OR IGNORE INTO claim_sources
                   (id,tenant_id,channel_id,url,title,publisher,published_at,accessed_at,content_sha256,snapshot_path,provenance,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,'operator_supplied',?)""",
                (source_id, tenant_id, channel_id, source_url, source_title, publisher,
                 published_at, accessed_at, content_sha256, snapshot_path, now),
            )
            source = db.execute(
                "SELECT * FROM claim_sources WHERE tenant_id=? AND channel_id=? AND url=?",
                (tenant_id, channel_id, source_url),
            ).fetchone()
            if (
                source["title"] != source_title
                or source["publisher"] != publisher
                or source["published_at"] != published_at
                or source["content_sha256"] != content_sha256
                or source["snapshot_path"] != snapshot_path
            ):
                raise ClaimLedgerError(
                    "This URL is already recorded with different source metadata or content hash"
                )
            inserted = db.execute(
                """INSERT OR IGNORE INTO claim_evidence
                   (id,claim_id,source_id,relationship,excerpt,locator,excerpt_sha256,created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (evidence_id, claim_id, source["id"], relationship, excerpt,
                 locator, excerpt_hash, now),
            )
            if inserted.rowcount:
                db.execute(
                    "UPDATE claims SET assessment='needs_review',updated_at=? WHERE id=?",
                    (now, claim_id),
                )
            row = db.execute(
                """SELECT e.*,s.url,s.title AS source_title,s.publisher,s.published_at,
                          s.accessed_at,s.content_sha256,s.snapshot_path,s.provenance
                   FROM claim_evidence e JOIN claim_sources s ON s.id=e.source_id
                   WHERE e.claim_id=? AND e.source_id=? AND e.relationship=? AND e.excerpt_sha256=?""",
                (claim_id, source["id"], relationship, excerpt_hash),
            ).fetchone()
            return dict(row)

    def review_claim(
        self, *, tenant_id: str, claim_id: str, channel_id: str, decision: str,
        reviewer: str, rationale: str,
    ) -> dict[str, Any]:
        tenant_id = validate_tenant_id(tenant_id)
        if decision not in DECISIONS:
            raise ClaimLedgerError(f"decision must be one of {sorted(DECISIONS)}")
        reviewer = _text(reviewer, "reviewer", 200)
        rationale = _text(rationale, "rationale", 2000)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            claim = db.execute(
                "SELECT * FROM claims WHERE id=? AND tenant_id=? AND channel_id=?",
                (claim_id, tenant_id, channel_id),
            ).fetchone()
            if claim is None:
                raise ClaimLedgerError("claim not found in this channel")
            counts = {
                row["relationship"]: row["n"]
                for row in db.execute(
                    "SELECT relationship,COUNT(*) AS n FROM claim_evidence WHERE claim_id=? GROUP BY relationship",
                    (claim_id,),
                ).fetchall()
            }
            total = sum(counts.values())
            if total == 0:
                raise ClaimLedgerError("A claim cannot be reviewed until evidence is attached")
            if decision == "supported" and (counts.get("supports", 0) == 0 or counts.get("contradicts", 0) > 0):
                raise ClaimLedgerError("Supported decision requires supporting evidence and no unresolved contradicting evidence")
            if decision == "contradicted" and (counts.get("contradicts", 0) == 0 or counts.get("supports", 0) > 0):
                raise ClaimLedgerError("Contradicted decision requires contradicting evidence and no unresolved supporting evidence")
            now = utc_now()
            review_id = str(uuid4())
            db.execute(
                """INSERT INTO claim_reviews
                   (id,claim_id,decision,reviewer,rationale,evidence_count,created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (review_id, claim_id, decision, reviewer, rationale, total, now),
            )
            db.execute(
                "UPDATE claims SET assessment=?,updated_at=? WHERE id=?",
                (decision, now, claim_id),
            )
            return dict(db.execute(
                "SELECT * FROM claim_reviews WHERE id=?", (review_id,)
            ).fetchone())

    def get_claim(self, claim_id: str, channel_id: str, tenant_id: str) -> dict[str, Any] | None:
        tenant_id = validate_tenant_id(tenant_id)
        claim_id = _text(claim_id, "claim_id", 64)
        channel_id = _text(channel_id, "channel_id", 200)
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM claims WHERE id=? AND channel_id=? AND tenant_id=?", (claim_id, channel_id, tenant_id)
            ).fetchone()
            if row is None:
                return None
            result = self._claim_dict(row)
            result["evidence"] = [dict(r) for r in db.execute(
                """SELECT e.*,s.url,s.title AS source_title,s.publisher,s.published_at,
                          s.accessed_at,s.content_sha256,s.snapshot_path,s.provenance
                   FROM claim_evidence e JOIN claim_sources s ON s.id=e.source_id
                   WHERE e.claim_id=? ORDER BY e.created_at""", (claim_id,)
            )]
            review = db.execute(
                "SELECT * FROM claim_reviews WHERE claim_id=? ORDER BY created_at DESC LIMIT 1",
                (claim_id,),
            ).fetchone()
            result["latest_review"] = dict(review) if review else None
            result["review_history"] = [dict(r) for r in db.execute(
                "SELECT * FROM claim_reviews WHERE claim_id=? ORDER BY created_at",
                (claim_id,),
            )]
            return result

    def list_claims(
        self, *, tenant_id: str, channel_id: str, project_id: str = "", assessment: str | None = None,
    ) -> list[dict[str, Any]]:
        tenant_id = validate_tenant_id(tenant_id)
        channel_id = _text(channel_id, "channel_id", 200)
        project_id = _text(project_id, "project_id", 200) if project_id else ""
        if assessment is not None and assessment not in {
            "unverified", "supported", "contradicted", "inconclusive", "needs_review"
        }:
            raise ClaimLedgerError("invalid assessment filter")
        query = "SELECT * FROM claims WHERE tenant_id=? AND channel_id=?"
        params: list[Any] = [tenant_id, channel_id]
        if project_id:
            query += " AND project_id=?"
            params.append(project_id)
        if assessment:
            query += " AND assessment=?"
            params.append(assessment)
        query += " ORDER BY created_at"
        with self._connect() as db:
            return [self._claim_dict(r) for r in db.execute(query, params).fetchall()]


def assess_project_claim_readiness(
    claim_review: Any, claim_store: ClaimLedgerStore | None, *, tenant_id: str,
) -> dict[str, Any]:
    """Check that every declared project claim has a supported human review."""
    blockers: list[str] = []
    try:
        tenant_id = validate_tenant_id(tenant_id)
    except ValueError as exc:
        return {"ready": False, "blockers": [str(exc)]}
    if not isinstance(claim_review, dict):
        return {"ready": False, "blockers": ["No claim_review ledger reference is attached"]}

    try:
        channel_id = _text(claim_review.get("channel_id"), "claim_review.channel_id", 200)
        project_id = _text(claim_review.get("project_id"), "claim_review.project_id", 200)
    except ClaimLedgerError as exc:
        return {"ready": False, "blockers": [str(exc)]}

    claim_ids = claim_review.get("claim_ids")
    if not isinstance(claim_ids, list) or len(claim_ids) > 500:
        return {"ready": False, "blockers": ["claim_review.claim_ids must be an array of at most 500 IDs"]}
    if any(not isinstance(item, str) or not item.strip() for item in claim_ids):
        return {"ready": False, "blockers": ["claim_review contains an invalid claim ID"]}
    if len(set(claim_ids)) != len(claim_ids):
        return {"ready": False, "blockers": ["claim_review contains duplicate claim IDs"]}

    no_claims = claim_review.get("no_factual_claims_confirmed") is True
    if not claim_ids:
        if no_claims:
            return {
                "ready": True,
                "blockers": [],
                "supported_claim_count": 0,
                "note": "Operator attested that the script contains no factual claims.",
            }
        return {
            "ready": False,
            "blockers": ["No claim IDs are attached; explicitly attest that the script has no factual claims if applicable"],
        }
    if no_claims:
        blockers.append("no_factual_claims_confirmed cannot be true when claim IDs are attached")
    if claim_store is None:
        return {
            "ready": False,
            "blockers": ["Claim ledger is unavailable; claims cannot be checked"],
            "supported_claim_count": 0,
        }

    supported_count = 0
    for claim_id in claim_ids:
        claim = claim_store.get_claim(claim_id, channel_id, tenant_id)
        if claim is None:
            blockers.append(f"Claim {claim_id} was not found in the declared channel")
            continue
        project_matches = claim.get("project_id") == project_id
        is_supported = claim.get("assessment") == "supported"
        if not project_matches:
            blockers.append(f"Claim {claim_id} belongs to a different project")
        if not is_supported:
            blockers.append(
                f"Claim {claim_id} is {claim.get('assessment', 'unknown')}, not supported"
            )
        if project_matches and is_supported:
            supported_count += 1
    return {
        "ready": not blockers,
        "blockers": blockers,
        "supported_claim_count": supported_count,
        "claim_count": len(claim_ids),
    }

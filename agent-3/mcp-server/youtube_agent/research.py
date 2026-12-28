"""Provider-neutral research source contracts and a safe manual adapter.

The manual adapter searches only source records supplied by the operator. It
performs no network requests, URL fetching, DNS resolution or claim assessment.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import urlsplit


class ResearchSourceError(ValueError):
    """Invalid source metadata or research query."""


@dataclass(frozen=True, slots=True)
class ResearchSource:
    """Normalised metadata for a source already captured by an operator/provider."""

    source_id: str
    url: str
    title: str
    publisher: str | None = None
    published_at: str | None = None
    accessed_at: str | None = None
    content_sha256: str | None = None
    provenance: str = "operator_supplied"


class ResearchProvider(Protocol):
    """Provider-neutral read-only source discovery contract."""

    provider_name: str

    def search(self, query: str, *, limit: int = 10) -> list[ResearchSource]:
        """Return matching source metadata; never imply that a claim is verified."""


def _validate_source(source: ResearchSource) -> ResearchSource:
    if not isinstance(source, ResearchSource):
        raise ResearchSourceError("sources must be ResearchSource records")
    for field_name, value, maximum in (
        ("source_id", source.source_id, 200),
        ("url", source.url, 2048),
        ("title", source.title, 500),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ResearchSourceError(f"{field_name} is required")
        if len(value.strip()) > maximum:
            raise ResearchSourceError(f"{field_name} exceeds {maximum} characters")
    parsed = urlsplit(source.url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ResearchSourceError("source URL must be an absolute HTTP or HTTPS URL")
    if parsed.username or parsed.password:
        raise ResearchSourceError("source URL must not contain embedded credentials")
    try:
        parsed.port
    except ValueError as exc:
        raise ResearchSourceError("source URL contains an invalid port") from exc
    for field_name, value in (("published_at", source.published_at), ("accessed_at", source.accessed_at)):
        if value is not None:
            try:
                parsed_date = datetime.fromisoformat(value)
            except (TypeError, ValueError) as exc:
                raise ResearchSourceError(f"{field_name} must be ISO-8601") from exc
            if parsed_date.tzinfo is None or parsed_date.utcoffset() is None:
                raise ResearchSourceError(f"{field_name} must include a timezone offset")
    if source.content_sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", source.content_sha256):
        raise ResearchSourceError("content_sha256 must be a 64-character SHA-256 hex digest")
    if source.provenance not in {"operator_supplied", "provider_retrieved"}:
        raise ResearchSourceError("unsupported source provenance")
    return source


class OperatorSuppliedSourceProvider:
    """Search a caller-supplied catalogue; deliberately has no network capability."""

    provider_name = "operator-supplied"

    def __init__(self, sources: list[ResearchSource] | tuple[ResearchSource, ...] = ()):
        validated = [_validate_source(source) for source in sources]
        ids = [source.source_id for source in validated]
        if len(ids) != len(set(ids)):
            raise ResearchSourceError("source_id values must be unique")
        self._sources = tuple(validated)

    def search(self, query: str, *, limit: int = 10) -> list[ResearchSource]:
        if not isinstance(query, str) or not query.strip():
            raise ResearchSourceError("query is required")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ResearchSourceError("limit must be an integer from 1 to 100")
        terms = query.casefold().split()
        matches = []
        for source in self._sources:
            searchable = " ".join((source.title, source.publisher or "", source.url)).casefold()
            if all(term in searchable for term in terms):
                matches.append(source)
        return matches[:limit]

"""Tests for provider-neutral research source contracts."""
import pytest

from youtube_agent.research import (
    OperatorSuppliedSourceProvider,
    ResearchSource,
    ResearchSourceError,
)


def _source(**changes):
    values = {
        "source_id": "source-1",
        "url": "https://example.org/report",
        "title": "River report",
        "publisher": "Example Institute",
        "published_at": "2025-01-02T10:00:00+00:00",
        "accessed_at": "2026-12-28T10:00:00+00:00",
        "provenance": "operator_supplied",
    }
    values.update(changes)
    return ResearchSource(**values)


def test_manual_provider_searches_only_supplied_metadata():
    first = _source()
    second = _source(source_id="source-2", title="Forest report", url="https://example.org/forest")
    provider = OperatorSuppliedSourceProvider([first, second])
    assert provider.provider_name == "operator-supplied"
    assert provider.search("river report") == [first]
    assert provider.search("example institute", limit=1) == [first]


def test_manual_provider_returns_empty_for_unknown_query():
    assert OperatorSuppliedSourceProvider([_source()]).search("unmatched topic") == []


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "javascript:alert(1)",
    "https://user:secret@example.org/report",
    "https://@example.org/report",
    "//example.org/report",
])
def test_rejects_unsafe_or_non_http_urls(url):
    with pytest.raises(ResearchSourceError):
        OperatorSuppliedSourceProvider([_source(url=url)])


def test_rejects_invalid_timestamp_hash_and_duplicate_ids():
    with pytest.raises(ResearchSourceError, match="timezone"):
        OperatorSuppliedSourceProvider([_source(accessed_at="2026-12-28T10:00:00")])
    with pytest.raises(ResearchSourceError, match="SHA-256"):
        OperatorSuppliedSourceProvider([_source(content_sha256="not-a-hash")])
    with pytest.raises(ResearchSourceError, match="unique"):
        OperatorSuppliedSourceProvider([_source(), _source()])
    

"""Read-only RSS and Atom discovery from operator-selected public feeds.

Feed entries are candidate sources, not fact checks or endorsements. Feed URLs
are explicitly supplied by the operator; this module does not crawl websites.
"""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .research import (
    OperatorSuppliedSourceProvider,
    ResearchSource,
    ResearchSourceError,
    SafeHttpSourceFetcher,
)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].casefold()


def _child_text(element: ElementTree.Element, names: set[str]) -> str | None:
    for child in element.iter():
        if child is element or _local_name(child.tag) not in names:
            continue
        value = " ".join("".join(child.itertext()).split())
        if value:
            return value
    return None


def _entry_link(entry: ElementTree.Element) -> str | None:
    for child in entry:
        if _local_name(child.tag) != "link":
            continue
        href = child.attrib.get("href")
        if href:
            rel = child.attrib.get("rel", "alternate").casefold()
            if rel == "alternate":
                return href.strip()
        if child.text and child.text.strip():
            return child.text.strip()
    return None


def _published_at(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC).isoformat()


def parse_feed(xml_text: str, *, feed_url: str, limit: int = 20) -> list[ResearchSource]:
    """Parse bounded RSS 2.0 or Atom entries into unverified source candidates."""
    if not isinstance(xml_text, str) or not xml_text.strip():
        raise ResearchSourceError("feed body is empty")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50:
        raise ResearchSourceError("limit must be an integer from 1 to 50")
    lowered = xml_text.casefold()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise ResearchSourceError("DTD and entity declarations are not allowed")
    try:
        root = ElementTree.fromstring(xml_text)
    except (ElementTree.ParseError, DefusedXmlException) as exc:
        raise ResearchSourceError("feed is not valid XML") from exc
    root_name = _local_name(root.tag)
    if root_name == "rss":
        entries = [node for node in root.iter() if _local_name(node.tag) == "item"]
    elif root_name == "feed":
        entries = [node for node in root if _local_name(node.tag) == "entry"]
    else:
        raise ResearchSourceError("feed must be RSS or Atom")
    results: list[ResearchSource] = []
    seen: set[str] = set()
    for entry in entries[:limit]:
        title = _child_text(entry, {"title"})
        link = _entry_link(entry)
        if not title or not link:
            continue
        publisher = _child_text(root, {"title"})
        published = _published_at(_child_text(entry, {"pubdate", "published", "updated"}))
        link = urljoin(feed_url, link)
        identity = hashlib.sha256((link + "\\n" + title).encode("utf-8")).hexdigest()
        if identity in seen:
            continue
        seen.add(identity)
        candidate = ResearchSource(
            source_id="feed-" + identity[:24],
            url=link,
            title=title[:500],
            publisher=publisher[:500] if publisher else None,
            published_at=published,
            accessed_at=datetime.now(UTC).isoformat(),
            provenance="provider_retrieved",
        )
        # Validate feed-provided links before exposing them as candidate sources.
        results.extend(OperatorSuppliedSourceProvider([candidate]).search(title, limit=1))
    return results


class PublicFeedDiscovery:
    """Fetch and parse only the feed URLs explicitly supplied by the operator."""

    provider_name = "operator-selected-rss-atom"

    def __init__(self, fetcher: SafeHttpSourceFetcher | None = None) -> None:
        self.fetcher = fetcher or SafeHttpSourceFetcher(max_bytes=1_000_000)

    def discover(self, feed_urls: list[str], *, limit_per_feed: int = 20) -> list[ResearchSource]:
        if not isinstance(feed_urls, list) or not 1 <= len(feed_urls) <= 20:
            raise ResearchSourceError("feed_urls must contain between 1 and 20 URLs")
        if any(not isinstance(url, str) or not url.strip() for url in feed_urls):
            raise ResearchSourceError("every feed URL must be a non-empty string")
        if len(set(feed_urls)) != len(feed_urls):
            raise ResearchSourceError("feed URLs must be unique")
        candidates: list[ResearchSource] = []
        seen: set[str] = set()
        for feed_url in feed_urls:
            snapshot = self.fetcher.fetch(feed_url, title="Operator-selected feed")
            if snapshot.content_type not in {
                "application/rss+xml", "application/atom+xml", "application/xml", "text/xml", "text/plain"
            }:
                raise ResearchSourceError("selected URL did not return an RSS or Atom XML content type")
            for source in parse_feed(snapshot.content_text, feed_url=snapshot.final_url, limit=limit_per_feed):
                if source.url not in seen:
                    seen.add(source.url)
                    candidates.append(source)
        return candidates

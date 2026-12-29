"""Tests for operator-selected RSS and Atom discovery."""
import pytest

from youtube_agent.feeds import PublicFeedDiscovery, parse_feed
from youtube_agent.research import RetrievedResearchSource
from youtube_agent.research import ResearchSourceError


def test_parse_rss_candidates_with_publisher_and_date():
    xml = """<?xml version="1.0"?>
    <rss version="2.0"><channel><title>Research Desk</title>
      <item><title>New river study</title><link>https://example.org/river</link>
        <pubDate>Mon, 02 Jan 2023 10:00:00 GMT</pubDate></item>
      <item><title>Forest report</title><link>https://example.org/forest</link></item>
    </channel></rss>"""
    sources = parse_feed(xml, feed_url="https://example.org/feed.xml")
    assert len(sources) == 2
    assert sources[0].title == "New river study"
    assert sources[0].publisher == "Research Desk"
    assert sources[0].published_at == "2023-01-02T10:00:00+00:00"
    assert sources[0].provenance == "provider_retrieved"


def test_parse_atom_namespaced_entries_and_links():
    xml = """<feed xmlns="http://www.w3.org/2005/Atom">
      <title>Science desk</title>
      <entry><title>Climate data</title>
        <link rel="alternate" href="https://example.org/climate"/>
        <updated>2025-05-01T12:30:00Z</updated>
      </entry></feed>"""
    sources = parse_feed(xml, feed_url="https://example.org/atom.xml")
    assert len(sources) == 1
    assert sources[0].url == "https://example.org/climate"
    assert sources[0].published_at == "2025-05-01T12:30:00+00:00"


@pytest.mark.parametrize("xml", [
    "<!DOCTYPE rss [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><rss><channel/></rss>",
    "<html><body>not a feed</body></html>",
    "<rss><channel><item><title>Missing link</title></item></channel></rss>",
])
def test_feed_parser_rejects_entities_wrong_roots_or_skips_incomplete_entries(xml):
    if "Missing link" in xml:
        assert parse_feed(xml, feed_url="https://example.org/feed") == []
    else:
        with pytest.raises(ResearchSourceError):
            parse_feed(xml, feed_url="https://example.org/feed")


def test_feed_limit_is_bounded_and_duplicate_entries_are_removed():
    xml = """<rss><channel><title>Desk</title>
      <item><title>Same</title><link>https://example.org/a</link></item>
      <item><title>Same</title><link>https://example.org/a</link></item>
      <item><title>Other</title><link>https://example.org/b</link></item>
    </channel></rss>"""
    assert len(parse_feed(xml, feed_url="https://example.org/feed", limit=2)) == 1
    with pytest.raises(ResearchSourceError):
        parse_feed(xml, feed_url="https://example.org/feed", limit=0)



def test_feed_resolves_relative_links_and_rejects_non_http_links():
    xml = """<rss><channel><title>Desk</title>
      <item><title>Relative source</title><link>/story/1</link></item>
    </channel></rss>"""
    sources = parse_feed(xml, feed_url="https://example.org/feeds/news.xml")
    assert sources[0].url == "https://example.org/story/1"
    unsafe = """<rss><channel><item><title>Unsafe</title>
      <link>javascript:alert(1)</link></item></channel></rss>"""
    with pytest.raises(ResearchSourceError):
        parse_feed(unsafe, feed_url="https://example.org/feed.xml")


def test_public_feed_discovery_fetches_only_explicit_urls_and_deduplicates():
    class FakeFetcher:
        def __init__(self):
            self.urls = []

        def fetch(self, url, *, title):
            self.urls.append(url)
            return RetrievedResearchSource(
                url=url,
                final_url=url,
                title=title,
                content_type="application/rss+xml",
                content_text='<rss><channel><title>Desk</title><item><title>Story</title><link>https://example.org/story</link></item></channel></rss>',
                content_sha256="a" * 64,
                byte_count=120,
                accessed_at="2026-12-29T12:00:00+00:00",
            )

    fetcher = FakeFetcher()
    provider = PublicFeedDiscovery(fetcher)
    found = provider.discover(["https://example.org/a.xml", "https://example.org/b.xml"])
    assert fetcher.urls == ["https://example.org/a.xml", "https://example.org/b.xml"]
    assert len(found) == 1
    assert found[0].title == "Story"


def test_public_feed_discovery_rejects_empty_or_duplicate_feed_lists():
    provider = PublicFeedDiscovery()
    with pytest.raises(ResearchSourceError):
        provider.discover([])
    with pytest.raises(ResearchSourceError):
        provider.discover(["https://example.org/feed", "https://example.org/feed"])

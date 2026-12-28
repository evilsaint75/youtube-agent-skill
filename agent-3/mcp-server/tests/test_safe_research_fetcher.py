"""Tests for the SSRF-safe source retrieval boundary."""
from unittest.mock import patch

import pytest

import youtube_agent.research as research
from youtube_agent.research import ResearchSourceError, SafeHttpSourceFetcher, _public_addresses


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.2", "172.16.0.1", "192.168.1.4",
    "169.254.1.1", "::1", "fc00::1", "fe80::1", "224.0.0.1",
])
def test_dns_resolution_rejects_non_public_addresses(address):
    record = (2, 1, 6, "", (address, 80))
    with patch.object(research.socket, "getaddrinfo", return_value=[record]):
        with pytest.raises(ResearchSourceError, match="non-public"):
            _public_addresses("example.org", 80)


def test_dns_resolution_rejects_mixed_public_and_private_answers():
    records = [
        (2, 1, 6, "", ("93.184.216.34", 80)),
        (2, 1, 6, "", ("127.0.0.1", 80)),
    ]
    with patch.object(research.socket, "getaddrinfo", return_value=records):
        with pytest.raises(ResearchSourceError, match="non-public"):
            _public_addresses("example.org", 80)


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://user:pass@example.org/",
    "http://example.org:8080/",
    "http://127.0.0.1/",
    "https://example.org:444/",
])
def test_fetch_rejects_unsafe_url_forms_before_connecting(url):
    fetcher = SafeHttpSourceFetcher()
    with pytest.raises(ResearchSourceError):
        fetcher.fetch(url)


def test_fetcher_limits_configuration():
    with pytest.raises(ValueError):
        SafeHttpSourceFetcher(timeout_seconds=60)
    with pytest.raises(ValueError):
        SafeHttpSourceFetcher(max_bytes=10)
    with pytest.raises(ValueError):
        SafeHttpSourceFetcher(max_redirects=6)


class _Response:
    def __init__(self, status=200, body=b"<html><script>bad()</script><p>Useful source text</p></html>",
                 content_type="text/html", headers=None):
        self.status = status
        self.body = body
        self.headers = {"Content-Type": content_type, **(headers or {})}

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, amount=-1):
        return self.body[:amount]


class _Connection:
    response = _Response()

    def __init__(self, host, port, address, timeout):
        self.host = host
        self.port = port
        self.address = address

    def request(self, method, target, headers):
        assert method == "GET"
        assert headers["Accept-Encoding"] == "identity"
        assert "Cookie" not in headers

    def getresponse(self):
        return self.response

    def close(self):
        pass


def test_fetch_extracts_visible_html_and_hashes_original_bytes(monkeypatch):
    monkeypatch.setattr(research, "_public_addresses", lambda host, port: ("93.184.216.34",))
    monkeypatch.setattr(research, "_PinnedHTTPSConnection", _Connection)
    _Connection.response = _Response()
    result = SafeHttpSourceFetcher().fetch("https://example.org/report", title="Report")
    assert result.content_text == "Useful source text"
    assert result.content_sha256
    assert result.byte_count == len(_Connection.response.body)
    assert result.provenance == "provider_retrieved"


def test_fetch_rejects_oversized_body(monkeypatch):
    monkeypatch.setattr(research, "_public_addresses", lambda host, port: ("93.184.216.34",))
    monkeypatch.setattr(research, "_PinnedHTTPSConnection", _Connection)
    _Connection.response = _Response(body=b"x" * 2048, content_type="text/plain")
    with pytest.raises(ResearchSourceError, match="size limit"):
        SafeHttpSourceFetcher(max_bytes=1024).fetch("https://example.org/report")


def test_fetch_rejects_unexpected_content_type(monkeypatch):
    monkeypatch.setattr(research, "_public_addresses", lambda host, port: ("93.184.216.34",))
    monkeypatch.setattr(research, "_PinnedHTTPSConnection", _Connection)
    _Connection.response = _Response(content_type="application/octet-stream")
    with pytest.raises(ResearchSourceError, match="content type"):
        SafeHttpSourceFetcher().fetch("https://example.org/report")


def test_fetch_revalidates_redirect_destination(monkeypatch):
    calls = []

    def resolve(host, port):
        calls.append(host)
        if host == "private.example":
            raise ResearchSourceError("source resolves to a non-public network address")
        return ("93.184.216.34",)

    class RedirectConnection(_Connection):
        def getresponse(self):
            return _Response(status=302, headers={"Location": "http://private.example/"})

    monkeypatch.setattr(research, "_public_addresses", resolve)
    monkeypatch.setattr(research, "_PinnedHTTPConnection", RedirectConnection)
    with pytest.raises(ResearchSourceError, match="non-public"):
        SafeHttpSourceFetcher().fetch("http://public.example/")
    assert calls == ["public.example", "private.example"]


def test_fetch_rejects_invalid_utf8(monkeypatch):
    monkeypatch.setattr(research, "_public_addresses", lambda host, port: ("93.184.216.34",))
    monkeypatch.setattr(research, "_PinnedHTTPSConnection", _Connection)
    _Connection.response = _Response(body=b"\xff", content_type="text/plain")
    with pytest.raises(ResearchSourceError, match="UTF-8"):
        SafeHttpSourceFetcher().fetch("https://example.org/report")

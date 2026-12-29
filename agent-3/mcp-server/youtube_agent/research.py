"""Provider-neutral research source contracts and a safe manual adapter.

The manual adapter searches only source records supplied by the operator. It
performs no network requests, URL fetching, DNS resolution or claim assessment.
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import urljoin, urlsplit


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
    if parsed.username is not None or parsed.password is not None:
        raise ResearchSourceError("source URL must not contain embedded credentials")
    try:
        _ = parsed.port  # Force urllib to validate the explicit port.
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



class _VisibleTextParser(HTMLParser):
    """Extract visible text without loading any linked resources."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._hidden_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript", "template"}:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "template"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth and data.strip():
            self.parts.append(data.strip())


def _public_addresses(hostname: str, port: int) -> tuple[str, ...]:
    """Resolve once per request and reject the entire answer set if any IP is unsafe."""
    try:
        records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ResearchSourceError("source hostname could not be resolved") from exc
    addresses: list[str] = []
    for record in records:
        address = record[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ResearchSourceError("DNS returned an invalid address") from exc
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ResearchSourceError("source resolves to a non-public network address")
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise ResearchSourceError("source hostname has no usable public address")
    return tuple(addresses)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTP connection pinned to an already validated DNS answer."""

    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)
        peer = self.sock.getpeername()[0].split("%", 1)[0]
        if peer != self._address:
            self.sock.close()
            raise ResearchSourceError("connected peer did not match validated DNS address")


class _PinnedHTTPSConnection(_PinnedHTTPConnection):
    """TLS connection pinned to an IP while validating certificate for the hostname."""

    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(host, port, address, timeout)
        self._context = ssl.create_default_context()

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        peer = raw.getpeername()[0].split("%", 1)[0]
        if peer != self._address:
            raw.close()
            raise ResearchSourceError("connected peer did not match validated DNS address")
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


@dataclass(frozen=True, slots=True)
class RetrievedResearchSource:
    """Bounded text snapshot with retrieval metadata; not a truth assessment."""

    url: str
    final_url: str
    title: str
    content_type: str
    content_text: str
    content_sha256: str
    byte_count: int
    accessed_at: str
    provenance: str = "provider_retrieved"


class SafeHttpSourceFetcher:
    """Fetch one operator-selected public text page with SSRF and resource guards.

    DNS is resolved for every redirect and the socket is pinned to a validated
    public IP. Only standard HTTP(S) ports are allowed. No proxies, cookies,
    caller headers, credentials, or external page resources are used.
    """

    provider_name = "safe-http-fetcher"

    def __init__(
        self,
        *,
        timeout_seconds: float = 8.0,
        max_bytes: int = 1_000_000,
        max_redirects: int = 3,
    ) -> None:
        if not 0.5 <= timeout_seconds <= 30:
            raise ValueError("timeout_seconds must be between 0.5 and 30")
        if not 1024 <= max_bytes <= 5_000_000:
            raise ValueError("max_bytes must be between 1024 and 5000000")
        if not 0 <= max_redirects <= 5:
            raise ValueError("max_redirects must be between 0 and 5")
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self.max_redirects = max_redirects

    def fetch(self, url: str, *, title: str = "Untitled source") -> RetrievedResearchSource:
        if not isinstance(url, str) or len(url) > 2048:
            raise ResearchSourceError("URL must be a string of at most 2048 characters")
        current = url
        for redirect_count in range(self.max_redirects + 1):
            parsed = urlsplit(current)
            scheme = parsed.scheme.lower()
            if scheme not in {"http", "https"} or not parsed.hostname:
                raise ResearchSourceError("URL must use HTTP or HTTPS and include a hostname")
            if parsed.username is not None or parsed.password is not None:
                raise ResearchSourceError("URL must not contain embedded credentials")
            if parsed.fragment:
                current = current.split("#", 1)[0]
                parsed = urlsplit(current)
            try:
                port = parsed.port or (443 if scheme == "https" else 80)
            except ValueError as exc:
                raise ResearchSourceError("URL contains an invalid port") from exc
            if port != (443 if scheme == "https" else 80):
                raise ResearchSourceError("only standard HTTP and HTTPS ports are allowed")
            hostname = parsed.hostname
            if not hostname or "%" in hostname or any(ord(c) < 33 for c in hostname):
                raise ResearchSourceError("invalid source hostname")
            addresses = _public_addresses(hostname, port)
            target = parsed.path or "/"
            if parsed.query:
                target += "?" + parsed.query
            connection_class = _PinnedHTTPSConnection if scheme == "https" else _PinnedHTTPConnection
            connection = connection_class(hostname, port, addresses[0], self.timeout_seconds)
            try:
                connection.request(
                    "GET", target,
                    headers={
                        "Host": parsed.netloc,
                        "User-Agent": "YouTubeAgent3-ResearchFetcher/1.0",
                        "Accept": "text/html,text/plain;q=0.9",
                        "Accept-Encoding": "identity",
                        "Connection": "close",
                    },
                )
                response = connection.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    response.read(1024)
                    if not location or redirect_count >= self.max_redirects:
                        raise ResearchSourceError("redirect limit reached or Location missing")
                    current = urljoin(current, location)
                    continue
                if response.status != 200:
                    raise ResearchSourceError(f"source returned HTTP {response.status}")
                content_type = (response.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
                if content_type not in {"text/html", "text/plain", "application/rss+xml", "application/atom+xml", "application/xml", "text/xml"}:
                    raise ResearchSourceError("source content type must be HTML, plain text or XML")
                declared = response.getheader("Content-Length")
                if declared:
                    try:
                        if int(declared) > self.max_bytes:
                            raise ResearchSourceError("source exceeds the response size limit")
                    except ValueError as exc:
                        raise ResearchSourceError("invalid Content-Length header") from exc
                body = response.read(self.max_bytes + 1)
                if len(body) > self.max_bytes:
                    raise ResearchSourceError("source exceeds the response size limit")
                try:
                    decoded = body.decode("utf-8-sig", errors="strict")
                except UnicodeDecodeError as exc:
                    raise ResearchSourceError("source is not valid UTF-8 text") from exc
                if content_type == "text/html":
                    parser = _VisibleTextParser()
                    parser.feed(decoded)
                    decoded = " ".join(parser.parts)
                text = " ".join(decoded.split())
                if not text:
                    raise ResearchSourceError("source contained no readable text")
                return RetrievedResearchSource(
                    url=url,
                    final_url=current,
                    title=title[:500],
                    content_type=content_type,
                    content_text=text,
                    content_sha256=hashlib.sha256(body).hexdigest(),
                    byte_count=len(body),
                    accessed_at=datetime.now(UTC).isoformat(),
                )
            except (OSError, http.client.HTTPException, ssl.SSLError, TimeoutError) as exc:
                raise ResearchSourceError(f"source retrieval failed: {type(exc).__name__}") from exc
            finally:
                connection.close()
        raise ResearchSourceError("redirect limit reached")

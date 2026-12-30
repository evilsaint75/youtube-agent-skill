"""Small, dependency-free primitives for Google's desktop OAuth boundary.

The authorization URL builder never embeds a client secret. The callback
validator returns an authorization code but does not exchange it or trust an
identity. Token exchange and ID-token verification remain separate operations.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

GOOGLE_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
YOUTUBE_ANALYTICS_READONLY_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_FORCE_SSL_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
OIDC_SCOPES = ("openid", "email")
DEFAULT_READ_SCOPES = (*OIDC_SCOPES, YOUTUBE_READONLY_SCOPE)
_ALLOWED_SCOPES = frozenset((
    *OIDC_SCOPES,
    YOUTUBE_READONLY_SCOPE,
    YOUTUBE_ANALYTICS_READONLY_SCOPE,
    YOUTUBE_UPLOAD_SCOPE,
    YOUTUBE_FORCE_SSL_SCOPE,
))


class OAuthCallbackError(ValueError):
    """Raised when a loopback OAuth callback is invalid or unsafe."""


class OAuthConfigurationError(ValueError):
    """Raised when a desktop OAuth authorization request is misconfigured."""


@dataclass(frozen=True)
class PKCEPair:
    """RFC 7636 verifier and S256 challenge."""

    verifier: str
    challenge: str
    method: str = "S256"


def create_pkce_pair() -> PKCEPair:
    """Create a high-entropy PKCE verifier and its S256 challenge."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return PKCEPair(verifier=verifier, challenge=challenge)


def create_oauth_state() -> str:
    """Create an unpredictable, single-use OAuth state value."""
    return secrets.token_urlsafe(32)


def build_google_authorization_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    pkce: PKCEPair,
    scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
) -> str:
    """Build a least-privilege Google authorization URL for a desktop client.

    Only approved read-only, Analytics-read-only, upload, publishing and OIDC scopes are
    accepted. Upload and publishing scopes are never requested by default and must be explicit
    operator choice. The caller must bind a loopback listener before building
    this URL, retain
    the verifier/state only in process memory, and open the URL in the system
    browser. No client secret is accepted or serialized.
    """
    if not isinstance(client_id, str) or not client_id.strip() or client_id != client_id.strip():
        raise OAuthConfigurationError("Google desktop client ID is required")
    if not isinstance(state, str) or len(state) < 32:
        raise OAuthConfigurationError("OAuth state is invalid")
    if not isinstance(pkce, PKCEPair) or pkce.method != "S256":
        raise OAuthConfigurationError("S256 PKCE is required")
    if not isinstance(scopes, tuple) or not scopes or len(set(scopes)) != len(scopes):
        raise OAuthConfigurationError("OAuth scopes must be a unique non-empty tuple")
    if any(scope not in _ALLOWED_SCOPES for scope in scopes):
        raise OAuthConfigurationError("Requested OAuth scope is not allowed")
    if not set(OIDC_SCOPES).issubset(scopes) or YOUTUBE_READONLY_SCOPE not in scopes:
        raise OAuthConfigurationError("Google desktop sign-in requires OIDC and YouTube read-only scopes")

    try:
        redirect = urlsplit(redirect_uri)
        port = redirect.port
    except (TypeError, ValueError):
        raise OAuthConfigurationError("OAuth redirect URI is invalid") from None
    if (
        redirect.scheme != "http"
        or redirect.hostname != "127.0.0.1"
        or port is None
        or port == 0
        or redirect.username is not None
        or redirect.password is not None
        or redirect.query
        or redirect.fragment
        or not redirect.path.startswith("/")
    ):
        raise OAuthConfigurationError("OAuth redirect must use an explicit 127.0.0.1 loopback port")

    parameters = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": pkce.challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "include_granted_scopes": "true",
    }
    return f"{GOOGLE_AUTHORIZATION_ENDPOINT}?{urlencode(parameters)}"


def validate_loopback_callback(
    callback_url: str,
    expected_redirect_uri: str,
    expected_state: str,
) -> str:
    """Validate an absolute loopback callback URL and return its auth code.

    The expected redirect must be plain HTTP on 127.0.0.1 with an explicit
    ephemeral port. The callback origin and path must match exactly. State is
    compared in constant time, and duplicate code/state/error parameters are
    rejected. Callers must still enforce single-use state and exchange the
    returned code only at Google's fixed token endpoint.
    """
    if not all(isinstance(value, str) and value for value in (
        callback_url, expected_redirect_uri, expected_state
    )):
        raise OAuthCallbackError("OAuth callback parameters are invalid")

    try:
        expected = urlsplit(expected_redirect_uri)
        callback = urlsplit(callback_url)
        expected_port = expected.port
        callback_port = callback.port
    except ValueError:
        raise OAuthCallbackError("OAuth callback URL is invalid") from None

    if (
        expected.scheme != "http"
        or expected.hostname != "127.0.0.1"
        or expected_port is None
        or expected_port == 0
        or expected.username is not None
        or expected.password is not None
        or expected.query
        or expected.fragment
        or callback.scheme != expected.scheme
        or callback.hostname != expected.hostname
        or callback_port != expected_port
        or callback.path != expected.path
        or callback.username is not None
        or callback.password is not None
        or callback.fragment
    ):
        raise OAuthCallbackError("OAuth callback did not match the loopback redirect")

    try:
        params = parse_qs(callback.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise OAuthCallbackError("OAuth callback query is malformed") from None

    if any(len(params.get(key, [])) != 1 for key in ("state",)):
        raise OAuthCallbackError("OAuth callback state is missing or duplicated")
    if "error" in params:
        raise OAuthCallbackError("Google authorization was not completed")
    if any(len(params.get(key, [])) != 1 for key in ("code",)):
        raise OAuthCallbackError("OAuth authorization code is missing or duplicated")

    returned_state = params["state"][0]
    code = params["code"][0]
    if not code or not hmac.compare_digest(returned_state, expected_state):
        raise OAuthCallbackError("OAuth callback state validation failed")
    return code


class LoopbackCallbackListener:
    """One-shot HTTP callback listener bound only to IPv4 loopback.

    The server chooses an ephemeral port. Call :attr:`redirect_uri` to build
    the authorization request, then call :meth:`wait_for_code`. Only one
    request is served; source address, Host header, exact path and OAuth state
    are validated. The listener is always closed before this method returns.
    """

    def __init__(self, timeout: float = 180.0, path: str = "/oauth2/callback"):
        import math
        from http.server import BaseHTTPRequestHandler, HTTPServer

        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0 or timeout > 600:
            raise OAuthConfigurationError("OAuth callback timeout must be between 0 and 600 seconds")
        if not isinstance(path, str) or not path.startswith("/") or "?" in path or "#" in path:
            raise OAuthConfigurationError("OAuth callback path is invalid")

        listener = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, _format, *args):
                return

            def do_GET(self):
                from ipaddress import ip_address

                peer = self.client_address[0]
                expected_host = f"127.0.0.1:{listener.port}"
                if not ip_address(peer).is_loopback or peer != "127.0.0.1" or self.headers.get("Host") != expected_host:
                    listener._error = OAuthCallbackError("OAuth callback request did not originate from the expected loopback host")
                    self._reply(400, "Authorization callback rejected. You may close this tab.")
                    return
                if self.path.startswith("http://") or self.path.startswith("https://"):
                    listener._error = OAuthCallbackError("Absolute-form callback requests are not accepted")
                    self._reply(400, "Authorization callback rejected. You may close this tab.")
                    return
                callback_url = f"http://127.0.0.1:{listener.port}{self.path}"
                try:
                    listener._code = validate_loopback_callback(
                        callback_url, listener.redirect_uri, listener._state
                    )
                except OAuthCallbackError as exc:
                    listener._error = exc
                    self._reply(400, "Authorization could not be validated. You may close this tab.")
                    return
                self._reply(200, "Authorization received. You may close this tab and return to YouTube Agent 3.0.")

            def _reply(self, status, message):
                body = ("<!doctype html><html><head><meta charset=utf-8>"
                        "<meta name=referrer content=no-referrer><title>YouTube Agent 3.0</title></head>"
                        f"<body><p>{message}</p></body></html>").encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Pragma", "no-cache")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

        try:
            self._server = HTTPServer(("127.0.0.1", 0), _Handler, bind_and_activate=True)
        except OSError:
            raise OAuthConfigurationError("Could not bind the OAuth loopback listener") from None
        self._server.timeout = float(timeout)
        self.timeout = float(timeout)
        self.path = path
        self.port = self._server.server_address[1]
        self.redirect_uri = f"http://127.0.0.1:{self.port}{path}"
        self._state = None
        self._code = None
        self._error = None
        self._used = False

    def wait_for_code(self, expected_state: str) -> str:
        """Wait for one validated callback, then close the listener."""
        if self._used:
            raise OAuthCallbackError("OAuth callback listener is single-use")
        if not isinstance(expected_state, str) or not expected_state:
            raise OAuthCallbackError("OAuth state is invalid")
        self._used = True
        self._state = expected_state
        try:
            self._server.handle_request()
        finally:
            self._server.server_close()
        if self._error is not None:
            raise self._error
        if self._code is None:
            raise OAuthCallbackError("Timed out waiting for Google authorization callback")
        return self._code


    def close(self) -> None:
        """Close an unused listener, for example when the system browser fails."""
        self._used = True
        self._server.server_close()

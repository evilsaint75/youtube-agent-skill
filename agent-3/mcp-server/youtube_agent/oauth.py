"""Small, dependency-free security primitives for the desktop OAuth callback.

These helpers do not perform OAuth, open a browser, exchange tokens, or verify
Google identities. They are deliberately isolated so the callback boundary can
be tested without live credentials or network access.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit


class OAuthCallbackError(ValueError):
    """Raised when a loopback OAuth callback is invalid or unsafe."""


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

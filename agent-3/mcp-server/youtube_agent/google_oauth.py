"""Bounded Google OAuth code exchange and verified OIDC identity handling.

This module uses Google's fixed HTTPS token endpoint, rejects redirects, bounds
response size/time, and verifies ID tokens with google-auth. It never accepts a
client secret because installed desktop apps are public OAuth clients.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from .oauth import DEFAULT_READ_SCOPES, OAuthConfigurationError

GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
_MAX_TOKEN_RESPONSE_BYTES = 64 * 1024
_TOKEN_TIMEOUT_SECONDS = 15
_ALLOWED_SCOPES = frozenset((
    *DEFAULT_READ_SCOPES,
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
))


class GoogleTokenExchangeError(RuntimeError):
    """Raised when Google's token exchange or identity validation fails."""


@dataclass(frozen=True)
class VerifiedGoogleTokens:
    """Token response after ID-token verification; secrets are hidden in repr."""

    subject: str
    email: str | None
    email_verified: bool
    scopes: tuple[str, ...]
    expires_in: int
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _google_id_token_verifier(id_token: str, client_id: str) -> dict[str, Any]:
    """Verify Google signature, issuer, audience and expiry using google-auth."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token as google_id_token
    except ImportError:
        raise GoogleTokenExchangeError(
            "Google identity verification dependency is not installed"
        ) from None
    try:
        claims = google_id_token.verify_oauth2_token(
            id_token, Request(), audience=client_id, clock_skew_in_seconds=30
        )
    except Exception:
        raise GoogleTokenExchangeError("Google ID token verification failed") from None
    if not isinstance(claims, dict):
        raise GoogleTokenExchangeError("Google ID token claims are invalid")
    return claims


def exchange_google_authorization_code(
    *,
    client_id: str,
    authorization_code: str,
    code_verifier: str,
    redirect_uri: str,
    requested_scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
    opener: Callable[..., Any] | None = None,
    id_token_verifier: Callable[[str, str], dict[str, Any]] | None = None,
) -> VerifiedGoogleTokens:
    """Exchange a PKCE code and verify the returned Google OIDC identity.

    Opener and verifier injection are test seams. Production callers omit them.
    The function has no client-secret parameter and sends requests only to the
    fixed Google token endpoint.
    """
    if not isinstance(client_id, str) or not client_id.strip() or client_id != client_id.strip():
        raise OAuthConfigurationError("Google desktop client ID is required")
    if not isinstance(authorization_code, str) or not authorization_code or len(authorization_code) > 8192:
        raise GoogleTokenExchangeError("Google authorization code is invalid")
    if not isinstance(code_verifier, str) or not 43 <= len(code_verifier) <= 128:
        raise GoogleTokenExchangeError("PKCE verifier is invalid")
    if not isinstance(requested_scopes, tuple) or not requested_scopes:
        raise GoogleTokenExchangeError("Requested OAuth scopes are invalid")
    if len(set(requested_scopes)) != len(requested_scopes) or any(
        scope not in _ALLOWED_SCOPES for scope in requested_scopes
    ):
        raise GoogleTokenExchangeError("Requested OAuth scopes are not allowed")

    try:
        redirect = urllib.parse.urlsplit(redirect_uri)
        port = redirect.port
    except (TypeError, ValueError):
        raise GoogleTokenExchangeError("OAuth redirect URI is invalid") from None
    if (
        redirect.scheme != "http" or redirect.hostname != "127.0.0.1"
        or port is None or port == 0 or redirect.username is not None
        or redirect.password is not None or redirect.query or redirect.fragment
    ):
        raise GoogleTokenExchangeError("OAuth redirect URI is not a valid loopback URI")

    form = urllib.parse.urlencode({
        "client_id": client_id,
        "code": authorization_code,
        "code_verifier": code_verifier,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("ascii")
    request = urllib.request.Request(
        GOOGLE_TOKEN_ENDPOINT,
        data=form,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )

    if opener is None:
        opener = urllib.request.build_opener(_NoRedirectHandler()).open
    try:
        response = opener(request, timeout=_TOKEN_TIMEOUT_SECONDS)
        with response:
            raw = response.read(_MAX_TOKEN_RESPONSE_BYTES + 1)
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError:
        raise GoogleTokenExchangeError("Google token endpoint rejected the exchange") from None
    except Exception:
        raise GoogleTokenExchangeError("Google token endpoint could not be reached") from None

    if status != 200 or len(raw) > _MAX_TOKEN_RESPONSE_BYTES:
        raise GoogleTokenExchangeError("Google token response was invalid or too large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GoogleTokenExchangeError("Google token response was not valid JSON") from None
    if not isinstance(payload, dict):
        raise GoogleTokenExchangeError("Google token response was invalid")

    access_token = payload.get("access_token")
    id_token = payload.get("id_token")
    token_type = payload.get("token_type")
    expires_in = payload.get("expires_in")
    scope_text = payload.get("scope")
    refresh_token = payload.get("refresh_token")
    if (
        not isinstance(access_token, str) or not access_token or len(access_token) > 16384
        or not isinstance(id_token, str) or not id_token or len(id_token) > 32768
        or not isinstance(token_type, str) or token_type.lower() != "bearer"
        or isinstance(expires_in, bool) or not isinstance(expires_in, int)
        or not 1 <= expires_in <= 86400
        or not isinstance(scope_text, str) or not scope_text
        or (refresh_token is not None and (
            not isinstance(refresh_token, str) or not refresh_token or len(refresh_token) > 16384
        ))
    ):
        raise GoogleTokenExchangeError("Google token response omitted required fields")

    granted_scopes = tuple(sorted(set(scope_text.split())))
    if (
        any(scope not in _ALLOWED_SCOPES for scope in granted_scopes)
        or not set(requested_scopes).issubset(granted_scopes)
        or "https://www.googleapis.com/auth/youtube.readonly" not in granted_scopes
        or "openid" not in granted_scopes
    ):
        raise GoogleTokenExchangeError("Google granted scopes do not match requested read-only access")

    verifier = id_token_verifier or _google_id_token_verifier
    try:
        claims = verifier(id_token, client_id)
    except GoogleTokenExchangeError:
        raise
    except Exception:
        raise GoogleTokenExchangeError("Google ID token verification failed") from None
    if not isinstance(claims, dict):
        raise GoogleTokenExchangeError("Google ID token claims are invalid")
    subject = claims.get("sub")
    audience = claims.get("aud")
    issuer = claims.get("iss")
    if (
        not isinstance(subject, str) or not subject or len(subject) > 255
        or audience != client_id
        or issuer not in ("accounts.google.com", "https://accounts.google.com")
    ):
        raise GoogleTokenExchangeError("Google identity claims did not match the desktop client")
    email = claims.get("email")
    if email is not None and (not isinstance(email, str) or len(email) > 320):
        raise GoogleTokenExchangeError("Google identity email claim is invalid")

    return VerifiedGoogleTokens(
        subject=subject,
        email=email,
        email_verified=claims.get("email_verified") is True,
        scopes=granted_scopes,
        expires_in=expires_in,
        access_token=access_token,
        refresh_token=refresh_token,
    )



def authorize_google_desktop(
    client_id: str,
    *,
    requested_scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
    listener_factory: Callable[..., Any] | None = None,
    browser_opener: Callable[..., Any] | None = None,
    token_exchange: Callable[..., VerifiedGoogleTokens] | None = None,
) -> VerifiedGoogleTokens:
    """Run the desktop browser + loopback + PKCE code-exchange flow.

    This function opens the operator's system browser and waits for one local
    callback. It returns verified token material to its caller; it does not
    persist tokens or choose a YouTube channel. The caller must place refresh
    credentials in the OS vault only after the authenticated channel is known.
    """
    if not isinstance(client_id, str) or not client_id.strip() or client_id != client_id.strip():
        raise OAuthConfigurationError("Set YOUTUBE_AGENT_GOOGLE_CLIENT_ID to a Google Desktop OAuth client ID")

    from .oauth import (
        LoopbackCallbackListener,
        build_google_authorization_url,
        create_oauth_state,
        create_pkce_pair,
    )

    listener_factory = listener_factory or LoopbackCallbackListener
    if browser_opener is None:
        import webbrowser
        browser_opener = webbrowser.open
    exchange = token_exchange or exchange_google_authorization_code

    state = create_oauth_state()
    pkce = create_pkce_pair()
    listener = listener_factory()
    try:
        authorization_url = build_google_authorization_url(
            client_id, listener.redirect_uri, state, pkce, requested_scopes
        )
        opened = browser_opener(authorization_url, new=1, autoraise=True)
        if opened is False:
            raise GoogleTokenExchangeError("Could not open the system browser for Google sign-in")
        code = listener.wait_for_code(state)
        return exchange(
            client_id=client_id,
            authorization_code=code,
            code_verifier=pkce.verifier,
            redirect_uri=listener.redirect_uri,
            requested_scopes=requested_scopes,
        )
    finally:
        listener.close()



@dataclass(frozen=True)
class RefreshedGoogleAccessToken:
    """Short-lived access token returned by Google's refresh endpoint."""

    expires_in: int
    scopes: tuple[str, ...]
    access_token: str = field(repr=False)


@dataclass(frozen=True)
class YouTubeChannel:
    """Channel identity returned by authenticated channels.list(mine=true)."""

    channel_id: str
    title: str


def _bounded_google_json_request(
    request: urllib.request.Request,
    *,
    opener: Callable[..., Any] | None = None,
    timeout: int = _TOKEN_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    if opener is None:
        opener = urllib.request.build_opener(_NoRedirectHandler()).open
    try:
        response = opener(request, timeout=timeout)
        with response:
            raw = response.read(_MAX_TOKEN_RESPONSE_BYTES + 1)
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError:
        raise GoogleTokenExchangeError("Google API request was rejected") from None
    except Exception:
        raise GoogleTokenExchangeError("Google API request failed") from None
    if status != 200 or len(raw) > _MAX_TOKEN_RESPONSE_BYTES:
        raise GoogleTokenExchangeError("Google API response was invalid or too large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GoogleTokenExchangeError("Google API response was not valid JSON") from None
    if not isinstance(payload, dict):
        raise GoogleTokenExchangeError("Google API response was invalid")
    return payload


def list_authenticated_youtube_channels(
    access_token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> tuple[YouTubeChannel, ...]:
    """List channels belonging to the authenticated Google account only."""
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise GoogleTokenExchangeError("Google access token is invalid")
    url = "https://www.googleapis.com/youtube/v3/channels?part=id%2Csnippet&mine=true&maxResults=50"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
        },
        method="GET",
    )
    payload = _bounded_google_json_request(request, opener=opener)
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > 50:
        raise GoogleTokenExchangeError("YouTube channel list response is invalid")
    channels = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise GoogleTokenExchangeError("YouTube channel entry is invalid")
        channel_id = item.get("id")
        snippet = item.get("snippet")
        title = snippet.get("title") if isinstance(snippet, dict) else None
        if (
            not isinstance(channel_id, str) or not channel_id
            or len(channel_id) > 128 or channel_id in seen
            or not isinstance(title, str) or not title or len(title) > 512
        ):
            raise GoogleTokenExchangeError("YouTube channel identity is invalid")
        seen.add(channel_id)
        channels.append(YouTubeChannel(channel_id=channel_id, title=title))
    return tuple(channels)


def persist_verified_channel_refresh_token(
    vault: Any,
    tokens: VerifiedGoogleTokens,
    client_id: str,
    channel_id: str,
    authenticated_channels: tuple[YouTubeChannel, ...],
) -> None:
    """Persist refresh credentials only for a channel returned by mine=true."""
    if not isinstance(tokens, VerifiedGoogleTokens) or not tokens.subject:
        raise GoogleTokenExchangeError("A verified Google identity is required")
    if not isinstance(client_id, str) or not client_id or client_id != client_id.strip():
        raise GoogleTokenExchangeError("Google desktop client ID is invalid")
    if not isinstance(tokens.refresh_token, str) or not tokens.refresh_token:
        raise GoogleTokenExchangeError(
            "Google did not return a refresh token; reconnect with offline access"
        )
    if not isinstance(authenticated_channels, tuple) or not any(
        isinstance(channel, YouTubeChannel) and channel.channel_id == channel_id
        for channel in authenticated_channels
    ):
        raise GoogleTokenExchangeError(
            "Selected YouTube channel was not returned for this authenticated Google account"
        )
    payload = json.dumps({
        "version": 1,
        "client_id": client_id,
        "refresh_token": tokens.refresh_token,
        "scopes": list(tokens.scopes),
    }, separators=(",", ":"), sort_keys=True)
    try:
        vault.set(tokens.subject, channel_id, payload)
    except Exception:
        raise GoogleTokenExchangeError("Secure Google credential storage failed") from None


def refresh_google_access_token(
    *,
    client_id: str,
    refresh_token: str,
    expected_scopes: tuple[str, ...],
    opener: Callable[..., Any] | None = None,
) -> RefreshedGoogleAccessToken:
    """Refresh a short-lived access token without a client secret."""
    if not isinstance(client_id, str) or not client_id or client_id != client_id.strip():
        raise GoogleTokenExchangeError("Google desktop client ID is invalid")
    if not isinstance(refresh_token, str) or not refresh_token or len(refresh_token) > 16384:
        raise GoogleTokenExchangeError("Google refresh token is invalid")
    if not isinstance(expected_scopes, tuple) or not expected_scopes or any(
        scope not in _ALLOWED_SCOPES for scope in expected_scopes
    ):
        raise GoogleTokenExchangeError("Expected OAuth scopes are invalid")
    form = urllib.parse.urlencode({
        "client_id": client_id,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode("ascii")
    request = urllib.request.Request(
        GOOGLE_TOKEN_ENDPOINT,
        data=form,
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    payload = _bounded_google_json_request(request, opener=opener)
    access_token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    scope_text = payload.get("scope")
    scopes = tuple(sorted(set(scope_text.split()))) if isinstance(scope_text, str) else expected_scopes
    if (
        not isinstance(access_token, str) or not access_token or len(access_token) > 16384
        or isinstance(expires_in, bool) or not isinstance(expires_in, int)
        or not 1 <= expires_in <= 86400
        or any(scope not in _ALLOWED_SCOPES for scope in scopes)
        or not set(expected_scopes).issubset(scopes)
    ):
        raise GoogleTokenExchangeError("Google refresh response or granted scopes were invalid")
    return RefreshedGoogleAccessToken(
        access_token=access_token, expires_in=expires_in, scopes=scopes
    )


def load_channel_refresh_token(vault: Any, subject: str, channel_id: str) -> dict[str, Any]:
    """Load and validate a channel-scoped refresh credential from the OS vault."""
    try:
        raw = vault.get(subject, channel_id)
    except Exception:
        raise GoogleTokenExchangeError("Secure Google credential retrieval failed") from None
    if raw is None:
        raise GoogleTokenExchangeError("No Google credential is stored for this channel")
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise GoogleTokenExchangeError("Stored Google credential is invalid") from None
    if (
        not isinstance(payload, dict) or payload.get("version") != 1
        or not isinstance(payload.get("client_id"), str)
        or not isinstance(payload.get("refresh_token"), str)
        or not isinstance(payload.get("scopes"), list)
        or any(scope not in _ALLOWED_SCOPES for scope in payload["scopes"])
    ):
        raise GoogleTokenExchangeError("Stored Google credential is invalid")
    return payload

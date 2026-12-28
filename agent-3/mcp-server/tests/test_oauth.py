from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from youtube_agent.oauth import (
    DEFAULT_READ_SCOPES,
    GOOGLE_AUTHORIZATION_ENDPOINT,
    OAuthCallbackError,
    OAuthConfigurationError,
    PKCEPair,
    YOUTUBE_ANALYTICS_READONLY_SCOPE,
    YOUTUBE_READONLY_SCOPE,
    build_google_authorization_url,
    create_oauth_state,
    create_pkce_pair,
    validate_loopback_callback,
)


def test_pkce_pair_uses_rfc7636_s256_and_valid_verifier_length():
    pair = create_pkce_pair()
    assert 43 <= len(pair.verifier) <= 128
    assert pair.method == "S256"
    assert len(pair.challenge) == 43
    assert "=" not in pair.challenge
    assert pair.verifier != pair.challenge


def test_pkce_pairs_are_fresh():
    assert create_pkce_pair() != create_pkce_pair()


def test_oauth_state_is_high_entropy_and_fresh():
    first = create_oauth_state()
    second = create_oauth_state()
    assert len(first) >= 40
    assert first != second


def test_authorization_url_uses_google_endpoint_pkce_and_read_only_scopes():
    pkce = create_pkce_pair()
    state = create_oauth_state()
    url = build_google_authorization_url(
        "desktop-client-id.apps.googleusercontent.com",
        "http://127.0.0.1:49152/oauth2/callback",
        state,
        pkce,
    )
    parsed = urlsplit(url)
    params = parse_qs(parsed.query)

    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == GOOGLE_AUTHORIZATION_ENDPOINT
    assert params["client_id"] == ["desktop-client-id.apps.googleusercontent.com"]
    assert params["redirect_uri"] == ["http://127.0.0.1:49152/oauth2/callback"]
    assert params["response_type"] == ["code"]
    assert params["state"] == [state]
    assert params["code_challenge"] == [pkce.challenge]
    assert params["code_challenge_method"] == ["S256"]
    assert params["access_type"] == ["offline"]
    assert params["include_granted_scopes"] == ["true"]
    assert params["scope"] == [" ".join(DEFAULT_READ_SCOPES)]
    assert YOUTUBE_READONLY_SCOPE in params["scope"][0]
    assert "youtube.upload" not in params["scope"][0]
    assert "client_secret" not in params


def test_authorization_url_can_request_analytics_read_scope_incrementally():
    url = build_google_authorization_url(
        "client-id", "http://127.0.0.1:49152/cb", create_oauth_state(),
        create_pkce_pair(), (*DEFAULT_READ_SCOPES, YOUTUBE_ANALYTICS_READONLY_SCOPE),
    )
    scopes = parse_qs(urlsplit(url).query)["scope"][0]
    assert YOUTUBE_ANALYTICS_READONLY_SCOPE in scopes


@pytest.mark.parametrize("scopes", [
    ("https://www.googleapis.com/auth/youtube",),
    ("https://www.googleapis.com/auth/youtube.upload",),
    ("https://www.googleapis.com/auth/yt-analytics-monetary.readonly",),
    ("openid", "openid"),
])
def test_authorization_url_rejects_broad_unknown_or_duplicate_scopes(scopes):
    with pytest.raises(OAuthConfigurationError):
        build_google_authorization_url(
            "client-id", "http://127.0.0.1:49152/cb", create_oauth_state(),
            create_pkce_pair(), scopes,
        )


@pytest.mark.parametrize("redirect", [
    "https://127.0.0.1:49152/cb",
    "http://localhost:49152/cb",
    "http://127.0.0.1/cb",
    "http://127.0.0.1:0/cb",
    "http://127.0.0.1:49152/cb?x=1",
    "http://user@127.0.0.1:49152/cb",
])
def test_authorization_url_rejects_unsafe_redirects(redirect):
    with pytest.raises(OAuthConfigurationError):
        build_google_authorization_url(
            "client-id", redirect, create_oauth_state(), create_pkce_pair()
        )


def test_authorization_url_rejects_missing_client_id_or_invalid_pkce():
    with pytest.raises(OAuthConfigurationError):
        build_google_authorization_url(
            "", "http://127.0.0.1:49152/cb", create_oauth_state(), create_pkce_pair()
        )
    with pytest.raises(OAuthConfigurationError):
        build_google_authorization_url(
            "client-id", "http://127.0.0.1:49152/cb", create_oauth_state(),
            PKCEPair("verifier", "challenge", "plain"),
        )


def test_valid_loopback_callback_returns_code():
    state = "expected-state"
    query = urlencode({"code": "synthetic-auth-code", "state": state})
    callback = f"http://127.0.0.1:49152/?{query}"
    assert validate_loopback_callback(
        callback, "http://127.0.0.1:49152/", state
    ) == "synthetic-auth-code"


@pytest.mark.parametrize("callback", [
    "https://127.0.0.1:49152/?code=c&state=s",
    "http://localhost:49152/?code=c&state=s",
    "http://127.0.0.1:49153/?code=c&state=s",
    "http://127.0.0.1:49152/other?code=c&state=s",
    "http://127.0.0.1:49152.evil.example/?code=c&state=s",
    "http://user@127.0.0.1:49152/?code=c&state=s",
    "http://127.0.0.1:49152/?code=c&state=s#fragment",
])
def test_callback_rejects_wrong_origin_or_path(callback):
    with pytest.raises(OAuthCallbackError):
        validate_loopback_callback(
            callback, "http://127.0.0.1:49152/", "s"
        )


def test_callback_rejects_state_mismatch():
    with pytest.raises(OAuthCallbackError, match="state"):
        validate_loopback_callback(
            "http://127.0.0.1:49152/?code=c&state=wrong",
            "http://127.0.0.1:49152/",
            "expected",
        )


def test_callback_rejects_duplicate_state_or_code():
    for query in (
        "code=c&state=s&state=s",
        "code=c&code=d&state=s",
    ):
        with pytest.raises(OAuthCallbackError):
            validate_loopback_callback(
                f"http://127.0.0.1:49152/?{query}",
                "http://127.0.0.1:49152/",
                "s",
            )


def test_callback_rejects_provider_error_and_missing_code():
    for query in ("error=access_denied&state=s", "state=s", "code=&state=s"):
        with pytest.raises(OAuthCallbackError):
            validate_loopback_callback(
                f"http://127.0.0.1:49152/?{query}",
                "http://127.0.0.1:49152/",
                "s",
            )


@pytest.mark.parametrize("redirect", [
    "https://127.0.0.1:49152/",
    "http://localhost:49152/",
    "http://127.0.0.1/",
    "http://127.0.0.1:0/",
    "http://127.0.0.1:49152/?x=1",
])
def test_expected_redirect_must_be_explicit_ephemeral_loopback(redirect):
    with pytest.raises(OAuthCallbackError):
        validate_loopback_callback(
            "http://127.0.0.1:49152/?code=c&state=s", redirect, "s"
        )


def test_callback_rejects_malformed_query_and_missing_state():
    for callback in (
        "http://127.0.0.1:49152/?code=c&state",
        "http://127.0.0.1:49152/?code=c",
    ):
        with pytest.raises(OAuthCallbackError):
            validate_loopback_callback(
                callback, "http://127.0.0.1:49152/", "s"
            )

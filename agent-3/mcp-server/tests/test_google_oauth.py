import json
import urllib.parse

import pytest

from youtube_agent.google_oauth import (
    GOOGLE_TOKEN_ENDPOINT,
    GoogleTokenExchangeError,
    exchange_google_authorization_code,
)
from youtube_agent.oauth import (
    DEFAULT_READ_SCOPES,
    YOUTUBE_FORCE_SSL_SCOPE,
    YOUTUBE_UPLOAD_SCOPE,
    create_pkce_pair,
)


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True

    def read(self, size=-1):
        return self.payload[:size]


def token_payload(**overrides):
    payload = {
        "access_token": "synthetic-access-token",
        "id_token": "synthetic-id-token",
        "token_type": "Bearer",
        "expires_in": 3600,
        "scope": " ".join(DEFAULT_READ_SCOPES),
        "refresh_token": "synthetic-refresh-token",
    }
    payload.update(overrides)
    return payload


def valid_claims(_id_token, client_id):
    return {
        "sub": "google-subject-123",
        "aud": client_id,
        "iss": "https://accounts.google.com",
        "email": "creator@example.invalid",
        "email_verified": True,
    }


def exchange(payload=None):
    request_seen = {}
    response = FakeResponse(json.dumps(payload or token_payload()).encode())

    def opener(request, timeout):
        request_seen["url"] = request.full_url
        request_seen["method"] = request.get_method()
        request_seen["headers"] = dict(request.header_items())
        request_seen["form"] = urllib.parse.parse_qs(request.data.decode())
        request_seen["timeout"] = timeout
        return response

    result = exchange_google_authorization_code(
        client_id="desktop-client-id",
        authorization_code="synthetic-code",
        code_verifier=create_pkce_pair().verifier,
        redirect_uri="http://127.0.0.1:49152/oauth2/callback",
        opener=opener,
        id_token_verifier=valid_claims,
    )
    return result, request_seen, response


def test_exchange_posts_only_to_fixed_google_endpoint_with_pkce_and_no_secret():
    result, request, response = exchange()

    assert request["url"] == GOOGLE_TOKEN_ENDPOINT
    assert request["method"] == "POST"
    assert request["timeout"] == 15
    assert request["form"]["grant_type"] == ["authorization_code"]
    assert request["form"]["client_id"] == ["desktop-client-id"]
    assert request["form"]["code"] == ["synthetic-code"]
    assert request["form"]["redirect_uri"] == ["http://127.0.0.1:49152/oauth2/callback"]
    assert "code_verifier" in request["form"]
    assert "client_secret" not in request["form"]
    assert response.closed
    assert result.subject == "google-subject-123"
    assert result.email_verified is True
    assert result.scopes == tuple(sorted(DEFAULT_READ_SCOPES))
    assert result.access_token == "synthetic-access-token"
    assert result.refresh_token == "synthetic-refresh-token"
    assert "synthetic-access-token" not in repr(result)


def test_exchange_normalizes_google_canonical_email_scope():
    canonical_scopes = tuple(
        "https://www.googleapis.com/auth/userinfo.email" if scope == "email" else scope
        for scope in DEFAULT_READ_SCOPES
    )
    result, _request, _response = exchange(token_payload(scope=" ".join(canonical_scopes)))
    assert result.scopes == tuple(sorted(DEFAULT_READ_SCOPES))


def test_exchange_accepts_upload_scope_only_when_requested_and_granted():
    requested = (*DEFAULT_READ_SCOPES, YOUTUBE_UPLOAD_SCOPE)
    payload = token_payload(scope=" ".join(requested))
    result = exchange_google_authorization_code(
        client_id="desktop-client-id",
        authorization_code="synthetic-code",
        code_verifier=create_pkce_pair().verifier,
        redirect_uri="http://127.0.0.1:49152/oauth2/callback",
        requested_scopes=requested,
        opener=lambda *_args, **_kwargs: FakeResponse(json.dumps(payload).encode()),
        id_token_verifier=valid_claims,
    )
    assert YOUTUBE_UPLOAD_SCOPE in result.scopes


def test_exchange_accepts_force_ssl_only_when_explicitly_requested_and_granted():
    assert YOUTUBE_FORCE_SSL_SCOPE not in DEFAULT_READ_SCOPES
    requested = (*DEFAULT_READ_SCOPES, YOUTUBE_FORCE_SSL_SCOPE)
    payload = token_payload(scope=" ".join(requested))
    result = exchange_google_authorization_code(
        client_id="desktop-client-id",
        authorization_code="synthetic-code",
        code_verifier=create_pkce_pair().verifier,
        redirect_uri="http://127.0.0.1:49152/oauth2/callback",
        requested_scopes=requested,
        opener=lambda *_args, **_kwargs: FakeResponse(json.dumps(payload).encode()),
        id_token_verifier=valid_claims,
    )
    assert YOUTUBE_FORCE_SSL_SCOPE in result.scopes


def test_exchange_rejects_broad_or_missing_granted_scopes():
    for scopes in (
        "openid email https://www.googleapis.com/auth/youtube",
        "openid email https://www.googleapis.com/auth/youtube.upload",
        "openid email",
        "openid email https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
    ):
        with pytest.raises(GoogleTokenExchangeError, match="scopes"):
            exchange(token_payload(scope=scopes))


@pytest.mark.parametrize("overrides", [
    {"access_token": ""},
    {"id_token": ""},
    {"token_type": "MAC"},
    {"expires_in": 0},
    {"expires_in": True},
    {"expires_in": "3600"},
    {"scope": ""},
    {"refresh_token": 7},
])
def test_exchange_rejects_malformed_token_fields(overrides):
    with pytest.raises(GoogleTokenExchangeError):
        exchange(token_payload(**overrides))


@pytest.mark.parametrize("claims", [
    {"sub": "", "aud": "desktop-client-id", "iss": "https://accounts.google.com"},
    {"sub": "sub", "aud": "other-client", "iss": "https://accounts.google.com"},
    {"sub": "sub", "aud": "desktop-client-id", "iss": "https://evil.example"},
])
def test_exchange_rejects_unbound_identity_claims(claims):
    def verifier(_token, _client_id):
        return claims

    with pytest.raises(GoogleTokenExchangeError, match="identity"):
        exchange_google_authorization_code(
            client_id="desktop-client-id",
            authorization_code="code",
            code_verifier=create_pkce_pair().verifier,
            redirect_uri="http://127.0.0.1:49152/cb",
            opener=lambda *_args, **_kwargs: FakeResponse(json.dumps(token_payload()).encode()),
            id_token_verifier=verifier,
        )


def test_exchange_rejects_unsafe_redirect_and_invalid_inputs():
    with pytest.raises(ValueError):
        exchange_google_authorization_code(
            client_id="", authorization_code="code",
            code_verifier=create_pkce_pair().verifier,
            redirect_uri="http://127.0.0.1:49152/cb",
        )
    with pytest.raises(GoogleTokenExchangeError):
        exchange_google_authorization_code(
            client_id="client", authorization_code="code",
            code_verifier="short", redirect_uri="http://127.0.0.1:49152/cb",
        )
    with pytest.raises(GoogleTokenExchangeError):
        exchange_google_authorization_code(
            client_id="client", authorization_code="code",
            code_verifier=create_pkce_pair().verifier,
            redirect_uri="http://localhost:49152/cb",
        )


def test_exchange_rejects_oversized_or_non_json_responses():
    def oversized(_request, timeout):
        return FakeResponse(b" " * (64 * 1024 + 1))

    with pytest.raises(GoogleTokenExchangeError, match="large"):
        exchange_google_authorization_code(
            client_id="client", authorization_code="code",
            code_verifier=create_pkce_pair().verifier,
            redirect_uri="http://127.0.0.1:49152/cb",
            opener=oversized, id_token_verifier=valid_claims,
        )
    with pytest.raises(GoogleTokenExchangeError, match="JSON"):
        exchange_google_authorization_code(
            client_id="client", authorization_code="code",
            code_verifier=create_pkce_pair().verifier,
            redirect_uri="http://127.0.0.1:49152/cb",
            opener=lambda *_args, **_kwargs: FakeResponse(b"not-json"),
            id_token_verifier=valid_claims,
        )


def test_exchange_redacts_transport_and_http_errors():
    def fail_http(_request, timeout):
        import urllib.error
        raise urllib.error.HTTPError(
            GOOGLE_TOKEN_ENDPOINT, 400, "bad", {}, None
        )

    with pytest.raises(GoogleTokenExchangeError, match="rejected") as error:
        exchange_google_authorization_code(
            client_id="client", authorization_code="sensitive-code",
            code_verifier=create_pkce_pair().verifier,
            redirect_uri="http://127.0.0.1:49152/cb",
            opener=fail_http, id_token_verifier=valid_claims,
        )
    assert "sensitive-code" not in str(error.value)



def test_authorize_google_desktop_runs_browser_callback_and_token_exchange():
    from youtube_agent.google_oauth import authorize_google_desktop

    class FakeListener:
        redirect_uri = "http://127.0.0.1:49152/oauth2/callback"

        def __init__(self):
            self.state = None
            self.closed = False

        def wait_for_code(self, state):
            self.state = state
            return "synthetic-callback-code"

        def close(self):
            self.closed = True

    listener = FakeListener()
    browser_calls = []
    exchange_calls = []
    expected_tokens = object()

    def browser(url, **kwargs):
        browser_calls.append((url, kwargs))
        return True

    def token_exchange(**kwargs):
        exchange_calls.append(kwargs)
        return expected_tokens

    result = authorize_google_desktop(
        "desktop-client-id",
        listener_factory=lambda: listener,
        browser_opener=browser,
        token_exchange=token_exchange,
    )

    assert result is expected_tokens
    assert listener.closed
    assert listener.state
    assert len(browser_calls) == 1
    assert browser_calls[0][1] == {"new": 1, "autoraise": True}
    assert "accounts.google.com/o/oauth2/v2/auth" in browser_calls[0][0]
    assert exchange_calls[0]["authorization_code"] == "synthetic-callback-code"
    assert exchange_calls[0]["redirect_uri"] == listener.redirect_uri
    assert exchange_calls[0]["client_id"] == "desktop-client-id"
    assert len(exchange_calls[0]["code_verifier"]) >= 43


def test_authorize_google_desktop_closes_listener_if_browser_cannot_open():
    from youtube_agent.google_oauth import GoogleTokenExchangeError, authorize_google_desktop

    class FakeListener:
        redirect_uri = "http://127.0.0.1:49152/callback"
        closed = False

        def close(self):
            self.closed = True

        def wait_for_code(self, _state):
            raise AssertionError("callback must not be awaited when browser fails")

    listener = FakeListener()
    with pytest.raises(GoogleTokenExchangeError, match="browser"):
        authorize_google_desktop(
            "desktop-client-id",
            listener_factory=lambda: listener,
            browser_opener=lambda *_args, **_kwargs: False,
        )
    assert listener.closed


def test_authorize_google_desktop_requires_client_id_before_binding_listener():
    from youtube_agent.google_oauth import authorize_google_desktop

    called = []
    with pytest.raises(ValueError, match="YOUTUBE_AGENT_GOOGLE_CLIENT_ID"):
        authorize_google_desktop(
            "", listener_factory=lambda: called.append(True)
        )
    assert called == []



def test_authenticated_channel_list_uses_mine_true_and_bearer_token():
    from youtube_agent.google_oauth import list_authenticated_youtube_channels

    seen = {}
    payload = {"items": [
        {"id": "UC123", "snippet": {"title": "My Channel"}},
        {"id": "UC456", "snippet": {"title": "Second Channel"}},
    ]}

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["authorization"] = request.get_header("Authorization")
        seen["method"] = request.get_method()
        return FakeResponse(json.dumps(payload).encode())

    channels = list_authenticated_youtube_channels("synthetic-token", opener=opener)
    assert seen["url"].startswith("https://www.googleapis.com/youtube/v3/channels?")
    assert "mine=true" in seen["url"]
    assert seen["authorization"] == "Bearer synthetic-token"
    assert seen["method"] == "GET"
    assert [(c.channel_id, c.title) for c in channels] == [
        ("UC123", "My Channel"), ("UC456", "Second Channel")
    ]


def test_authenticated_channel_list_rejects_invalid_or_duplicate_channels():
    from youtube_agent.google_oauth import list_authenticated_youtube_channels

    for items in (
        [{"id": "UC1", "snippet": {"title": "One"}}, {"id": "UC1", "snippet": {"title": "Again"}}],
        [{"id": "", "snippet": {"title": "Missing ID"}}],
        [{"id": "UC1", "snippet": {"title": ""}}],
    ):
        with pytest.raises(GoogleTokenExchangeError):
            list_authenticated_youtube_channels(
                "token", opener=lambda *_args, _items=items, **_kwargs: FakeResponse(
                    json.dumps({"items": _items}).encode()
                )
            )


def test_persist_refresh_token_requires_verified_returned_channel():
    from youtube_agent.google_oauth import (
        VerifiedGoogleTokens,
        YouTubeChannel,
        load_channel_refresh_token,
        persist_verified_channel_refresh_token,
    )

    class Vault:
        def __init__(self):
            self.values = {}

        def set(self, subject, channel, value):
            self.values[(subject, channel)] = value

        def get(self, subject, channel):
            return self.values.get((subject, channel))

    tokens = VerifiedGoogleTokens(
        subject="google-subject", email="x@example.invalid", email_verified=True,
        scopes=tuple(sorted(DEFAULT_READ_SCOPES)), expires_in=3600,
        access_token="access", refresh_token="refresh-secret",
    )
    vault = Vault()
    channels = (YouTubeChannel("UCverified", "Verified Channel"),)
    with pytest.raises(GoogleTokenExchangeError, match="not returned"):
        persist_verified_channel_refresh_token(
            vault, tokens, "desktop-client", "UCother", channels
        )
    persist_verified_channel_refresh_token(
        vault, tokens, "desktop-client", "UCverified", channels
    )
    stored = load_channel_refresh_token(vault, "google-subject", "UCverified")
    assert stored["refresh_token"] == "refresh-secret"
    assert stored["client_id"] == "desktop-client"
    assert "UCother" not in str(vault.values)


def test_persist_refresh_token_fails_when_google_did_not_issue_refresh_token():
    from youtube_agent.google_oauth import (
        VerifiedGoogleTokens,
        YouTubeChannel,
        persist_verified_channel_refresh_token,
    )

    tokens = VerifiedGoogleTokens(
        subject="sub", email=None, email_verified=False,
        scopes=tuple(sorted(DEFAULT_READ_SCOPES)), expires_in=3600,
        access_token="access", refresh_token=None,
    )
    with pytest.raises(GoogleTokenExchangeError, match="refresh token"):
        persist_verified_channel_refresh_token(
            object(), tokens, "client", "UC1", (YouTubeChannel("UC1", "Channel"),)
        )


def test_refresh_token_exchange_is_fixed_endpoint_and_never_sends_client_secret():
    from youtube_agent.google_oauth import refresh_google_access_token

    seen = {}
    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["form"] = urllib.parse.parse_qs(request.data.decode())
        seen["timeout"] = timeout
        return FakeResponse(json.dumps({
            "access_token": "new-access-token", "expires_in": 3600,
            "scope": " ".join(DEFAULT_READ_SCOPES),
        }).encode())

    refreshed = refresh_google_access_token(
        client_id="desktop-client", refresh_token="refresh-secret",
        expected_scopes=tuple(DEFAULT_READ_SCOPES), opener=opener,
    )
    assert seen["url"] == GOOGLE_TOKEN_ENDPOINT
    assert seen["form"]["grant_type"] == ["refresh_token"]
    assert seen["form"]["refresh_token"] == ["refresh-secret"]
    assert "client_secret" not in seen["form"]
    assert refreshed.access_token == "new-access-token"
    assert refreshed.expires_in == 3600


def test_refresh_token_exchange_rejects_scope_escalation():
    from youtube_agent.google_oauth import refresh_google_access_token

    def opener(request, timeout):
        return FakeResponse(json.dumps({
            "access_token": "new-access-token", "expires_in": 3600,
            "scope": "openid email https://www.googleapis.com/auth/youtube",
        }).encode())

    with pytest.raises(GoogleTokenExchangeError, match="scopes"):
        refresh_google_access_token(
            client_id="client", refresh_token="refresh",
            expected_scopes=tuple(DEFAULT_READ_SCOPES), opener=opener,
        )


def test_exchange_includes_configured_desktop_client_secret_with_pkce():
    seen = {}
    def opener(request, timeout):
        seen["form"] = urllib.parse.parse_qs(request.data.decode())
        return FakeResponse(json.dumps(token_payload()).encode())
    exchange_google_authorization_code(
        client_id="desktop-client-id",
        authorization_code="synthetic-code",
        code_verifier=create_pkce_pair().verifier,
        redirect_uri="http://127.0.0.1:49152/oauth2/callback",
        client_secret="synthetic-desktop-secret",
        opener=opener,
        id_token_verifier=valid_claims,
    )
    assert seen["form"]["client_secret"] == ["synthetic-desktop-secret"]
    assert "code_verifier" in seen["form"]


def test_refresh_includes_configured_desktop_client_secret():
    from youtube_agent.google_oauth import refresh_google_access_token
    seen = {}
    def opener(request, timeout):
        seen["form"] = urllib.parse.parse_qs(request.data.decode())
        return FakeResponse(json.dumps({
            "access_token": "new-access-token", "expires_in": 3600,
            "scope": " ".join(DEFAULT_READ_SCOPES),
        }).encode())
    refresh_google_access_token(
        client_id="desktop-client-id",
        refresh_token="synthetic-refresh-token",
        expected_scopes=tuple(DEFAULT_READ_SCOPES),
        client_secret="synthetic-desktop-secret",
        opener=opener,
    )
    assert seen["form"]["client_secret"] == ["synthetic-desktop-secret"]

def test_refresh_token_exchange_normalizes_google_canonical_email_scope():
    from youtube_agent.google_oauth import refresh_google_access_token

    canonical_scopes = tuple(
        "https://www.googleapis.com/auth/userinfo.email" if scope == "email" else scope
        for scope in DEFAULT_READ_SCOPES
    )

    def opener(request, timeout):
        return FakeResponse(json.dumps({
            "access_token": "new-access-token", "expires_in": 3600,
            "scope": " ".join(canonical_scopes),
        }).encode())

    refreshed = refresh_google_access_token(
        client_id="desktop-client", refresh_token="refresh-secret",
        expected_scopes=tuple(DEFAULT_READ_SCOPES), opener=opener,
    )
    assert refreshed.scopes == tuple(sorted(DEFAULT_READ_SCOPES))

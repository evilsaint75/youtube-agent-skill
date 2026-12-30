import importlib.util
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from youtube_agent.oauth import YOUTUBE_UPLOAD_SCOPE
from youtube_agent.youtube_upload import (
    UploadMetadata,
    UploadResult,
    build_upload_approval_scope,
    inspect_upload_file,
)


def load_server(monkeypatch, tmp_path):
    monkeypatch.setenv("YOUTUBE_AGENT_DB", str(tmp_path / "mcp-upload-test.sqlite3"))
    path = Path(__file__).parents[1] / "server.py"
    spec = importlib.util.spec_from_file_location("agent3_upload_test_server", path)
    assert spec is not None and spec.loader is not None
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    monkeypatch.setattr(server, "get_video_details", lambda ids, token: [{
        "video_id": ids[0], "upload_status": "processed", "privacy_status": "private",
        "processing_status": "succeeded", "published_at": "2026-12-30T12:00:00Z",
    }])
    monkeypatch.setattr(server.time, "sleep", lambda _seconds: None)
    return server


@pytest.mark.parametrize("overrides", [
    {"audit_recorded": False},
    {"verified": False},
    {"privacy_status": "unlisted"},
    {"published_at": None},
    {"published_at": ""},
    {"audit_event": None},
    {"audit_event": {}},
])
def test_upload_provenance_gate_fails_closed_for_ineligible_uploads(
    monkeypatch, tmp_path, overrides
):
    server = load_server(monkeypatch, tmp_path)
    calls = []
    class Store:
        def record_upload_provenance(self, **kwargs):
            calls.append(kwargs)
            return {"video_id": "abcdefghijk"}
    args = {
        "audit_recorded": True, "verified": True, "privacy_status": "private",
        "published_at": "2026-12-30T12:00:00Z", "audit_event": {"id": "audit-1"},
        "tenant_id": "tenant-a", "account_subject": "subject",
        "channel_id": "UC123", "video_id": "abcdefghijk", "job_id": "job-1",
    }
    args.update(overrides)
    recorded, warning = server._record_verified_private_upload_provenance(Store(), **args)
    assert recorded is False
    assert warning is None
    assert calls == []


def test_upload_provenance_gate_records_only_verified_audited_private_upload(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    calls = []
    class Store:
        def record_upload_provenance(self, **kwargs):
            calls.append(kwargs)
            return {"video_id": kwargs["video_id"]}
    recorded, warning = server._record_verified_private_upload_provenance(
        Store(), audit_recorded=True, verified=True, privacy_status="private",
        published_at="2026-12-30T12:00:00Z", audit_event={"id": "audit-1"},
        tenant_id="tenant-a", account_subject="subject", channel_id="UC123",
        video_id="abcdefghijk", job_id="job-1",
    )
    assert recorded is True
    assert warning is None
    assert calls[0]["audit_reference"] == "audit-1"
    assert calls[0]["operation_id"] == "job-1:abcdefghijk"


def test_upload_provenance_storage_failure_leaves_upload_unschedulable(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    class Store:
        def record_upload_provenance(self, **_kwargs):
            raise OSError("disk unavailable")
    recorded, warning = server._record_verified_private_upload_provenance(
        Store(), audit_recorded=True, verified=True, privacy_status="private",
        published_at="2026-12-30T12:00:00Z", audit_event={"id": "audit-1"},
        tenant_id="tenant-a", account_subject="subject", channel_id="UC123",
        video_id="abcdefghijk", job_id="job-1",
    )
    assert recorded is False
    assert warning == "OSError"

class FakeAuditStore:
    def __init__(self, approved):
        self.approved = approved
        self.events = []
        self.checked = []
        self.claimed = []

    def has_exact_approval(self, **kwargs):
        self.checked.append(kwargs)
        return self.approved

    def claim_exact_approval(self, **kwargs):
        self.claimed.append(kwargs)
        return self.approved and len(self.claimed) == 1

    def reserve_exact_approval(self, **kwargs):
        return "reservation-1" if self.claim_exact_approval(**kwargs) else None

    def finalize_approval_reservation(self, reservation_id, *, consumed_by):
        return reservation_id == "reservation-1"

    def release_approval_reservation(self, reservation_id):
        self.released = reservation_id == "reservation-1"
        return self.released

    def append_event(self, **kwargs):
        self.events.append(kwargs)
        return {"id": "audit-1"}


def test_upload_mcp_tool_refuses_before_refresh_when_exact_approval_missing(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(False)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {"file_sha256": "a" * 64, "file_size": 100, "mime_type": "video/mp4", "path": "/tmp/draft.mp4"},
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: pytest.fail("OAuth must not refresh without approval"),
    )

    with pytest.raises(PermissionError, match="Exact upload approval"):
        server.upload_youtube_video_private_unlisted(
            account_subject="subject", channel_id="UC123", job_id="job-1",
            video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
            made_for_kids=False,
        )
    assert audit.checked[0]["action"] == "upload_private"


def test_upload_mcp_tool_does_not_consume_approval_when_oauth_refresh_fails(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {
            "file_sha256": "9" * 64, "file_size": 123,
            "mime_type": "video/mp4", "path": "/tmp/draft.mp4",
        },
    )

    def fail_refresh(*_args):
        raise RuntimeError("temporary OAuth provider failure")

    monkeypatch.setattr(server, "_refresh_channel_access_token", fail_refresh)
    with pytest.raises(RuntimeError, match="temporary OAuth provider failure"):
        server.upload_youtube_video_private_unlisted(
            account_subject="subject", channel_id="UC123", job_id="job-refresh-failure",
            video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
            made_for_kids=False,
        )

    assert audit.checked
    assert audit.claimed == []


def test_upload_mcp_tool_does_not_consume_approval_when_session_initiation_fails(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {
            "file_sha256": "8" * 64, "file_size": 123,
            "mime_type": "video/mp4", "path": "/tmp/draft.mp4",
        },
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: ("access-token", 3600, (YOUTUBE_UPLOAD_SCOPE,)),
    )

    def fail_session_creation(**_kwargs):
        raise RuntimeError("temporary YouTube session-initiation failure")

    monkeypatch.setattr(server, "initiate_resumable_upload", fail_session_creation)
    with pytest.raises(RuntimeError, match="session-initiation failure"):
        server.upload_youtube_video_private_unlisted(
            account_subject="subject", channel_id="UC123", job_id="job-session-failure",
            video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
            made_for_kids=False,
        )

    assert audit.checked
    assert audit.claimed == []


def test_upload_mcp_tool_does_not_transfer_when_approval_claim_loses_race(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)

    class LostClaimStore(FakeAuditStore):
        def claim_exact_approval(self, **kwargs):
            self.claimed.append(kwargs)
            return False

    audit = LostClaimStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {
            "file_sha256": "6" * 64, "file_size": 123,
            "mime_type": "video/mp4", "path": "/tmp/draft.mp4",
        },
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: ("access-token", 3600, (YOUTUBE_UPLOAD_SCOPE,)),
    )
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(server, "initiate_resumable_upload", lambda **_kwargs: object())
    monkeypatch.setattr(
        server, "store_resumable_upload_session",
        lambda *_args, **_kwargs: pytest.fail("losing caller must not persist its session"),
    )
    monkeypatch.setattr(
        server, "transfer_resumable_upload",
        lambda *_args, **_kwargs: pytest.fail("losing caller must not transfer video bytes"),
    )

    with pytest.raises(PermissionError, match="already been used"):
        server.upload_youtube_video_private_unlisted(
            account_subject="subject", channel_id="UC123", job_id="job-race",
            video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
            made_for_kids=False,
        )

    assert audit.claimed


def test_upload_mcp_tool_releases_approval_when_session_storage_fails(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {
            "file_sha256": "5" * 64, "file_size": 123,
            "mime_type": "video/mp4", "path": "/tmp/draft.mp4",
        },
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: ("access-token", 3600, (YOUTUBE_UPLOAD_SCOPE,)),
    )
    monkeypatch.setattr(server, "initiate_resumable_upload", lambda **_kwargs: object())

    def fail_storage(*_args, **_kwargs):
        raise RuntimeError("temporary secure vault failure")

    monkeypatch.setattr(server, "store_resumable_upload_session", fail_storage)
    with pytest.raises(RuntimeError, match="secure vault failure"):
        server.upload_youtube_video_private_unlisted(
            account_subject="subject", channel_id="UC123", job_id="job-vault-failure",
            video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
            made_for_kids=False,
        )

    assert audit.claimed
    assert audit.released
    assert audit.events == []


def test_upload_mcp_tool_reuses_persisted_session_after_transfer_interruption(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {
            "file_sha256": "7" * 64, "file_size": 123,
            "mime_type": "video/mp4", "path": "/tmp/draft.mp4",
        },
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: ("access-token", 3600, (YOUTUBE_UPLOAD_SCOPE,)),
    )

    saved = {}
    session = object()
    initiated = []
    queried = []
    transferred = []

    def load_session(*_args, **_kwargs):
        return saved.get("session")

    def store_session(*_args, session, **_kwargs):
        saved["session"] = session

    def initiate(**_kwargs):
        initiated.append(True)
        return session

    def query(actual_session, **_kwargs):
        queried.append(actual_session)
        return actual_session

    def transfer(actual_session, *_args, **_kwargs):
        transferred.append(actual_session)
        if len(transferred) == 1:
            raise RuntimeError("synthetic interrupted transfer")
        return UploadResult("abcdefghijk", "private", "7" * 64, 123)

    monkeypatch.setattr(server, "load_resumable_upload_session", load_session)
    monkeypatch.setattr(server, "store_resumable_upload_session", store_session)
    monkeypatch.setattr(server, "initiate_resumable_upload", initiate)
    monkeypatch.setattr(server, "query_resumable_upload", query)
    monkeypatch.setattr(server, "transfer_resumable_upload", transfer)
    monkeypatch.setattr(server, "delete_resumable_upload_session", lambda *_args, **_kwargs: True)

    kwargs = {
        "account_subject": "subject", "channel_id": "UC123", "job_id": "job-retry",
        "video_path": "/tmp/draft.mp4", "title": "Title", "privacy_status": "private",
        "made_for_kids": False,
    }
    with pytest.raises(RuntimeError, match="interrupted transfer"):
        server.upload_youtube_video_private_unlisted(**kwargs)

    assert saved["session"] is session
    assert audit.claimed and len(audit.claimed) == 1

    result = server.upload_youtube_video_private_unlisted(**kwargs)
    assert result["uploaded"] is True
    assert len(initiated) == 1
    assert queried == [session]
    assert transferred == [session, session]
    assert len(audit.claimed) == 1


def test_upload_mcp_tool_requires_upload_scope_and_returns_private_result(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(server, "store_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(server, "delete_resumable_upload_session", lambda *args, **kwargs: True)
    monkeypatch.setattr(
        server, "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {"file_sha256": "b" * 64, "file_size": 123, "mime_type": "video/mp4", "path": "/tmp/draft.mp4"},
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: ("access-token", 3600, (YOUTUBE_UPLOAD_SCOPE,)),
    )
    seen = {}

    def initiate(**kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(server, "initiate_resumable_upload", initiate)
    monkeypatch.setattr(
        server, "transfer_resumable_upload",
        lambda *_args, **_kwargs: UploadResult("abcdefghijk", "unlisted", "b" * 64, 123),
    )
    monkeypatch.setattr(server, "get_video_details", lambda ids, token: [{
        "video_id": ids[0], "upload_status": "processed", "privacy_status": "unlisted",
        "processing_status": "succeeded",
    }])
    result = server.upload_youtube_video_private_unlisted(
        account_subject="subject",
        channel_id="UC123",
        job_id="job-2",
        video_path="/tmp/draft.mp4",
        title="Title",
        privacy_status="unlisted",
        made_for_kids=False,
        tags_json=json.dumps(["education"]),
    )
    assert result["uploaded"] is True
    assert result["verified"] is True
    assert result["verification_state"] == "verified"
    assert result["video_id"] == "abcdefghijk"
    assert result["privacy_status"] == "unlisted"
    assert result["scheduled"] is False
    assert result["publicly_published"] is False
    assert seen["granted_scopes"] == (YOUTUBE_UPLOAD_SCOPE,)
    assert audit.events[0]["outcome"] == "uploaded_verified"


def test_upload_mcp_tool_refuses_if_stored_channel_lacks_upload_scope(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    monkeypatch.setattr(server, "audit_store", FakeAuditStore(True))
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_channel_refresh_token", lambda *_args: {"scopes": ["openid"]})
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {"file_sha256": "c" * 64, "file_size": 100, "mime_type": "video/mp4", "path": "/tmp/draft.mp4"},
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: pytest.fail("OAuth must not refresh without upload scope"),
    )
    with pytest.raises(PermissionError, match="upload permission"):
        server.upload_youtube_video_private_unlisted(
            account_subject="subject", channel_id="UC123", job_id="job-3",
            video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
            made_for_kids=False,
        )

def test_upload_mcp_tool_refreshes_token_for_persisted_session_retry(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_channel_refresh_token", lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]})
    monkeypatch.setattr(
        server, "inspect_upload_file",
        lambda _path: {"file_sha256": "e" * 64, "file_size": 123, "mime_type": "video/mp4", "path": "/tmp/draft.mp4"},
    )
    saved_session = object()
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *args, **kwargs: saved_session)
    refreshed = []
    monkeypatch.setattr(
        server, "query_resumable_upload",
        lambda session, **kwargs: refreshed.append(("query", kwargs["access_token"])) or session,
    )
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: ("fresh-access-token", 1800, (YOUTUBE_UPLOAD_SCOPE,)),
    )
    monkeypatch.setattr(
        server, "transfer_resumable_upload",
        lambda session, path, **kwargs: refreshed.append(("transfer", kwargs["access_token"])) or UploadResult("abcdefghijk", "private", "e" * 64, 123),
    )
    deleted = []
    monkeypatch.setattr(
        server, "delete_resumable_upload_session",
        lambda *args, **kwargs: deleted.append(kwargs) or True,
    )
    result = server.upload_youtube_video_private_unlisted(
        account_subject="subject",
        channel_id="UC123",
        job_id="job-resume",
        video_path="/tmp/draft.mp4",
        title="Title",
        privacy_status="private",
        made_for_kids=False,
    )
    assert result["uploaded"] is True
    assert deleted and deleted[0]["job_id"] == "job-resume"
    assert refreshed == [("query", "fresh-access-token"), ("transfer", "fresh-access-token")]


def test_end_to_end_approved_private_upload_pipeline_with_synthetic_google_responses(
    monkeypatch, tmp_path
):
    """Exercise approval -> OAuth scope -> session vault -> transfer -> audit."""
    server = load_server(monkeypatch, tmp_path)
    video = tmp_path / "final-draft.mp4"
    video.write_bytes(b"synthetic video payload for integration test")

    metadata = UploadMetadata(
        title="Approved integration test",
        description="Synthetic CI upload only",
        tags=("agent3-test",),
        privacy_status="private",
        made_for_kids=False,
    )
    file_info = inspect_upload_file(video)
    scope = build_upload_approval_scope(
        channel_id="UCsynthetic123",
        job_id="job-e2e-upload",
        file_info=file_info,
        metadata=metadata,
    )
    request = server.audit_store.request_approval(
        tenant_id="default", channel_id="UCsynthetic123",
        job_id="job-e2e-upload",
        action="upload_private",
        scope=scope,
        requested_by="test-operator-unverified",
    )
    server.audit_store.decide_approval(
        request["id"], tenant_id="default",
        decision="approved",
        decided_by="test-operator-unverified",
        note="Synthetic end-to-end CI approval",
    )

    class FakeVault:
        def __init__(self):
            self.entries = {}

        def set(self, subject, key, value):
            self.entries[(subject, key)] = value

        def get(self, subject, key):
            return self.entries.get((subject, key))

        def delete(self, subject, key):
            return self.entries.pop((subject, key), None) is not None

    vault = FakeVault()
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: vault)
    monkeypatch.setattr(
        server,
        "load_channel_refresh_token",
        lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]},
    )
    monkeypatch.setattr(
        server,
        "_refresh_channel_access_token",
        lambda *_args: ("synthetic-access-token", 3600, (YOUTUBE_UPLOAD_SCOPE,)),
    )

    class Response(io.BytesIO):
        def __init__(self, body=b"", status=200, headers=None):
            super().__init__(body)
            self.status = status
            self.headers = headers or {}

    requests = []

    def synthetic_google(request, timeout):
        requests.append(request)
        if request.get_method() == "POST":
            return Response(
                status=200,
                headers={
                    "Location": (
                        "https://www.googleapis.com/upload/youtube/v3/videos"
                        "?uploadType=resumable&upload_id=synthetic-session"
                    )
                },
            )
        assert request.get_method() == "PUT"
        assert request.get_header("Content-range").startswith("bytes 0-")
        assert request.data == video.read_bytes()
        return Response(
            json.dumps({"id": "abcdefghijk"}).encode("utf-8"),
            status=201,
        )

    import youtube_agent.youtube_upload as upload_module

    def synthetic_open(request, *, opener=None, timeout=15):
        return synthetic_google(request, timeout)

    monkeypatch.setattr(upload_module, "_open", synthetic_open)

    result = server.upload_youtube_video_private_unlisted(
        account_subject="synthetic-google-subject",
        channel_id="UCsynthetic123",
        job_id="job-e2e-upload",
        video_path=str(video),
        title=metadata.title,
        description=metadata.description,
        tags_json=json.dumps(list(metadata.tags)),
        privacy_status=metadata.privacy_status,
        made_for_kids=metadata.made_for_kids,
    )

    assert result["uploaded"] is True
    assert result["video_id"] == "abcdefghijk"
    assert result["privacy_status"] == "private"
    assert result["scheduled"] is False
    assert result["publicly_published"] is False
    assert result["audit_recorded"] is True
    assert result["upload_provenance_recorded"] is True
    provenance = server.audit_store.get_upload_provenance(
        tenant_id="default", account_subject="synthetic-google-subject",
        channel_id="UCsynthetic123", video_id="abcdefghijk",
    )
    assert provenance is not None
    assert provenance["job_id"] == "job-e2e-upload"
    assert provenance["published_at"] == "2026-12-30T12:00:00Z"
    assert provenance["audit_reference"]
    assert len(requests) == 2
    assert requests[0].get_method() == "POST"
    assert requests[1].get_method() == "PUT"
    assert not vault.entries  # session capability deleted after completion
    events = server.audit_store.list_events(tenant_id="default", channel_id="UCsynthetic123")
    assert any(
        event["action"] == "youtube.upload.private_unlisted"
        and event["outcome"] == "uploaded_verified"
        for event in events
    )

    # The exact approval cannot be replayed to create a second video after
    # the completed session has been removed from the OS vault.
    with pytest.raises(PermissionError, match="already been used"):
        server.upload_youtube_video_private_unlisted(
            account_subject="synthetic-google-subject",
            channel_id="UCsynthetic123",
            job_id="job-e2e-upload",
            video_path=str(video),
            title=metadata.title,
            description=metadata.description,
            tags_json=json.dumps(list(metadata.tags)),
            privacy_status=metadata.privacy_status,
            made_for_kids=metadata.made_for_kids,
        )
    # Replay is rejected after a fresh session-init POST; no second PUT occurs.
    assert len(requests) == 3
    assert [request.get_method() for request in requests] == ["POST", "PUT", "POST"]

def test_exact_upload_approval_claim_is_atomic_under_concurrent_calls(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    scope = {
        "channel_id": "UC-concurrent",
        "job_id": "job-concurrent",
        "file_sha256": "f" * 64,
        "file_size": 123,
        "privacy_status": "private",
    }
    request = server.audit_store.request_approval(
        tenant_id="default", channel_id=scope["channel_id"],
        job_id=scope["job_id"],
        action="upload_private",
        scope=scope,
        requested_by="test-operator-unverified",
    )
    server.audit_store.decide_approval(
        request["id"], tenant_id="default",
        decision="approved",
        decided_by="test-operator-unverified",
    )

    def claim(_index):
        return server.audit_store.claim_exact_approval(
            tenant_id="default",
            channel_id=scope["channel_id"],
            job_id=scope["job_id"],
            action="upload_private",
            scope=scope,
            consumed_by="test-operator-unverified",
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(executor.map(claim, range(8)))
    assert sum(outcomes) == 1

    # A newly reviewed approval permits a deliberate new upload attempt.
    new_request = server.audit_store.request_approval(
        tenant_id="default", channel_id=scope["channel_id"],
        job_id=scope["job_id"],
        action="upload_private",
        scope=scope,
        requested_by="test-operator-unverified",
    )
    server.audit_store.decide_approval(
        new_request["id"],
        tenant_id="default",
        decision="approved",
        decided_by="test-operator-unverified",
    )
    assert claim(99) is True

def test_disconnect_clears_resumable_sessions_before_refresh_credential(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    order = []

    class Vault:
        def delete(self, subject, channel_id):
            order.append(("credential", subject, channel_id))
            return True

    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: Vault())

    def clear_sessions(vault, *, account_subject, channel_id):
        order.append(("sessions", account_subject, channel_id))
        return 2

    monkeypatch.setattr(server, "delete_all_resumable_upload_sessions", clear_sessions)
    result = server.disconnect_google_channel("subject", "UC123")
    assert result == {
        "disconnected": True,
        "channel_id": "UC123",
        "upload_sessions_deleted": 2,
    }
    assert [entry[0] for entry in order] == ["sessions", "credential"]

def test_clear_upload_session_requires_explicit_no_remote_video_confirmation(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    monkeypatch.setattr(
        server, "KeyringCredentialVault",
        lambda: pytest.fail("vault must not be touched without explicit confirmation"),
    )
    with pytest.raises(PermissionError, match="Check YouTube Studio"):
        server.clear_youtube_upload_session(
            "subject", "UC123", "job-1", confirmed_no_remote_video=False
        )


def test_clear_upload_session_deletes_only_local_capability_and_audits(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)

    class Vault:
        pass

    vault = Vault()
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: vault)
    calls = []

    def delete_session(actual_vault, *, account_subject, channel_id, job_id):
        calls.append((actual_vault, account_subject, channel_id, job_id))
        return True

    monkeypatch.setattr(server, "delete_resumable_upload_session", delete_session)
    result = server.clear_youtube_upload_session(
        "subject", "UC123", "job-1", confirmed_no_remote_video=True
    )
    assert calls == [(vault, "subject", "UC123", "job-1")]
    assert result["session_deleted"] is True
    assert result["remote_video_affected"] is False
    assert audit.events[0]["action"] == "youtube.upload.session_cleared"
    assert audit.events[0]["outcome"] == "operator_confirmed_no_remote_video"
    assert "session_url" not in audit.events[0]["details"]


def test_upload_mcp_tool_does_not_report_deleted_video_as_verified(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(True)
    monkeypatch.setattr(server, "audit_store", audit)
    monkeypatch.setattr(server, "KeyringCredentialVault", lambda: object())
    monkeypatch.setattr(server, "load_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(server, "store_resumable_upload_session", lambda *args, **kwargs: None)
    monkeypatch.setattr(server, "delete_resumable_upload_session", lambda *args, **kwargs: True)
    monkeypatch.setattr(server, "load_channel_refresh_token", lambda *_args: {"scopes": [YOUTUBE_UPLOAD_SCOPE]})
    monkeypatch.setattr(server, "inspect_upload_file", lambda _path: {
        "file_sha256": "d" * 64, "file_size": 123, "mime_type": "video/mp4", "path": "/tmp/draft.mp4"
    })
    monkeypatch.setattr(server, "_refresh_channel_access_token", lambda *_args: ("token", 3600, (YOUTUBE_UPLOAD_SCOPE,)))
    monkeypatch.setattr(server, "initiate_resumable_upload", lambda **_kwargs: object())
    monkeypatch.setattr(server, "transfer_resumable_upload", lambda *_args, **_kwargs: UploadResult("abcdefghijk", "private", "d" * 64, 123))
    monkeypatch.setattr(server, "get_video_details", lambda *_args: [{
        "video_id": "abcdefghijk", "upload_status": "deleted", "privacy_status": None,
        "failure_reason": None, "rejection_reason": None,
    }])

    result = server.upload_youtube_video_private_unlisted(
        account_subject="subject", channel_id="UC123", job_id="job-deleted",
        video_path="/tmp/draft.mp4", title="Title", privacy_status="private",
        made_for_kids=False,
    )
    assert result["uploaded"] is True  # Google accepted the transfer.
    assert result["verified"] is False
    assert result["verification_state"] == "rejected_or_failed"
    assert result["video_upload_status"] == "deleted"
    assert result["upload_provenance_recorded"] is False
    assert audit.events[0]["outcome"] == "uploaded_unverified"

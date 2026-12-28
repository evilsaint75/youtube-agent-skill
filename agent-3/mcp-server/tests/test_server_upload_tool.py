import importlib.util
import json
from pathlib import Path

import pytest

from youtube_agent.oauth import YOUTUBE_UPLOAD_SCOPE
from youtube_agent.youtube_upload import UploadResult


def load_server(monkeypatch, tmp_path):
    monkeypatch.setenv("YOUTUBE_AGENT_DB", str(tmp_path / "mcp-upload-test.sqlite3"))
    path = Path(__file__).parents[1] / "server.py"
    spec = importlib.util.spec_from_file_location("agent3_upload_test_server", path)
    assert spec is not None and spec.loader is not None
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    return server


class FakeAuditStore:
    def __init__(self, approved):
        self.approved = approved
        self.events = []
        self.checked = []

    def has_exact_approval(self, **kwargs):
        self.checked.append(kwargs)
        return self.approved

    def append_event(self, **kwargs):
        self.events.append(kwargs)
        return {"id": "audit-1"}


def test_upload_mcp_tool_refuses_before_refresh_when_exact_approval_missing(monkeypatch, tmp_path):
    server = load_server(monkeypatch, tmp_path)
    audit = FakeAuditStore(False)
    monkeypatch.setattr(server, "audit_store", audit)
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
        lambda *_args: UploadResult("abcdefghijk", "unlisted", "b" * 64, 123),
    )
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
    assert result["video_id"] == "abcdefghijk"
    assert result["privacy_status"] == "unlisted"
    assert result["scheduled"] is False
    assert result["publicly_published"] is False
    assert seen["granted_scopes"] == (YOUTUBE_UPLOAD_SCOPE,)
    assert audit.events[0]["outcome"] == "uploaded"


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

def test_upload_mcp_tool_reconciles_persisted_session_without_refresh(monkeypatch, tmp_path):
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
    monkeypatch.setattr(server, "query_resumable_upload", lambda session: session)
    monkeypatch.setattr(
        server, "_refresh_channel_access_token",
        lambda *_args: pytest.fail("A stored resumable session must not need token refresh"),
    )
    monkeypatch.setattr(
        server, "transfer_resumable_upload",
        lambda session, path: UploadResult("abcdefghijk", "private", "e" * 64, 123),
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

import hashlib
import io
import json
import urllib.error
import urllib.request

import pytest

from youtube_agent.youtube_upload import (
    UploadMetadata,
    YouTubeUploadError,
    build_upload_approval_scope,
    initiate_resumable_upload,
    inspect_upload_file,
    query_resumable_upload,
    transfer_resumable_upload,
)


class Response(io.BytesIO):
    def __init__(self, body=b"", status=200, headers=None):
        super().__init__(body)
        self.status = status
        self.headers = headers or {}


class Approval:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.calls = []

    def has_exact_approval(self, **kwargs):
        self.calls.append(kwargs)
        return self.allowed


def make_file(tmp_path, name="draft.mp4", body=b"video bytes"):
    path = tmp_path / name
    path.write_bytes(body)
    return path


def test_approval_scope_binds_channel_job_file_metadata_and_private_status(tmp_path):
    path = make_file(tmp_path)
    info = inspect_upload_file(path)
    metadata = UploadMetadata("Reviewed title", "Description", ("tag",), "22", "unlisted", False)
    scope = build_upload_approval_scope(
        channel_id="channel-1", job_id="job-1", file_info=info, metadata=metadata
    )
    assert scope["channel_id"] == "channel-1"
    assert scope["job_id"] == "job-1"
    assert scope["file_sha256"] == info["file_sha256"]
    assert scope["metadata"]["snippet"]["title"] == "Reviewed title"
    assert scope["privacy_status"] == "unlisted"
    assert scope["scheduled_at"] is None


def test_upload_refuses_without_exact_approval_and_does_not_call_google(tmp_path):
    path = make_file(tmp_path)
    info = inspect_upload_file(path)
    approval = Approval(False)
    with pytest.raises(YouTubeUploadError, match="Exact human approval"):
        initiate_resumable_upload(
            access_token="token", granted_scopes=("https://www.googleapis.com/auth/youtube.upload",), file_info=info, metadata=UploadMetadata("Title"),
            approval_store=approval, tenant_id="default", channel_id="channel-1", job_id="job-1",
            opener=lambda *args, **kwargs: pytest.fail("Google must not be called"),
        )
    assert approval.calls[0]["action"] == "upload_private"


def test_upload_scope_is_required_before_any_approval_or_network_request(tmp_path):
    info = inspect_upload_file(make_file(tmp_path))
    approval = Approval()
    with pytest.raises(YouTubeUploadError, match="upload OAuth permission"):
        initiate_resumable_upload(
            access_token="token",
            granted_scopes=("openid", "https://www.googleapis.com/auth/youtube.readonly"),
            file_info=info,
            metadata=UploadMetadata("Title"),
            approval_store=approval, tenant_id="default",
            channel_id="channel",
            job_id="job",
            opener=lambda *args, **kwargs: pytest.fail("Google must not be called"),
        )
    assert approval.calls == []


def test_initiate_upload_uses_fixed_endpoint_and_validates_google_session_url(tmp_path):
    path = make_file(tmp_path)
    info = inspect_upload_file(path)
    approval = Approval()
    captured = []

    def opener(request, timeout):
        captured.append(request)
        return Response(
            status=200,
            headers={"Location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session-123"},
        )

    session = initiate_resumable_upload(
        access_token="token", granted_scopes=("https://www.googleapis.com/auth/youtube.upload",), file_info=info, metadata=UploadMetadata("Title", privacy_status="private"),
        approval_store=approval, tenant_id="default", channel_id="channel-1", job_id="job-1", opener=opener,
    )
    request = captured[0]
    assert request.full_url.startswith("https://www.googleapis.com/upload/youtube/v3/videos?")
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer token"
    assert request.get_header("X-upload-content-length") == str(info["file_size"])
    assert session.file_sha256 == info["file_sha256"]
    assert session.privacy_status == "private"
    assert "session-123" not in repr(session)


@pytest.mark.parametrize("privacy", ["public", "scheduled", ""])
def test_upload_metadata_rejects_public_or_unknown_privacy(privacy):
    with pytest.raises(YouTubeUploadError):
        build_upload_approval_scope(
            channel_id="channel", job_id="job",
            file_info={"file_sha256": "a" * 64, "file_size": 1, "mime_type": "video/mp4"},
            metadata=UploadMetadata("Title", privacy_status=privacy),
        )


def test_initiate_rejects_untrusted_session_url(tmp_path):
    info = inspect_upload_file(make_file(tmp_path))
    with pytest.raises(YouTubeUploadError, match="unsafe upload session"):
        initiate_resumable_upload(
            access_token="token", granted_scopes=("https://www.googleapis.com/auth/youtube.upload",), file_info=info, metadata=UploadMetadata("Title"),
            approval_store=Approval(), tenant_id="default", channel_id="channel", job_id="job",
            opener=lambda *args, **kwargs: Response(
                headers={"Location": "https://attacker.example/session"}
            ),
        )


def test_reconcile_upload_offset_and_transfer_completed_video(tmp_path):
    body = b"x" * 300000
    path = make_file(tmp_path, body=body)
    info = inspect_upload_file(path)
    approval = Approval()
    session = initiate_resumable_upload(
        access_token="token", granted_scopes=("https://www.googleapis.com/auth/youtube.upload",), file_info=info, metadata=UploadMetadata("Title", privacy_status="unlisted"),
        approval_store=approval, tenant_id="default", channel_id="channel", job_id="job",
        opener=lambda *args, **kwargs: Response(
            headers={"Location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session"}
        ),
    )
    status_requests = []
    def status_probe(request, timeout):
        status_requests.append(request)
        return Response(status=308, headers={"Range": "bytes=0-99999"})

    reconciled = query_resumable_upload(
        session, access_token="token", opener=status_probe,
    )
    assert status_requests[0].get_header("Authorization") == "Bearer token"
    assert reconciled.next_byte_offset == 100000
    # Status probes must carry the current OAuth bearer token.
    # (The request is captured by the transport callback below.)

    sent = []
    def transfer(request, timeout):
        sent.append(request)
        return Response(json.dumps({"id": "abcdefghijk"}).encode(), status=201)

    result = transfer_resumable_upload(reconciled, path, access_token="token", chunk_size=256 * 1024, opener=transfer)
    assert result.video_id == "abcdefghijk"
    assert result.privacy_status == "unlisted"
    assert len(sent) == 1
    assert sent[0].get_header("Content-range") == f"bytes 100000-{len(body)-1}/{len(body)}"
    assert sent[0].get_header("Authorization") == "Bearer token"


def test_transfer_rejects_file_changed_after_approval(tmp_path):
    path = make_file(tmp_path)
    info = inspect_upload_file(path)
    session = initiate_resumable_upload(
        access_token="token", granted_scopes=("https://www.googleapis.com/auth/youtube.upload",), file_info=info, metadata=UploadMetadata("Title"),
        approval_store=Approval(), tenant_id="default", channel_id="channel", job_id="job",
        opener=lambda *args, **kwargs: Response(
            headers={"Location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session"}
        ),
    )
    path.write_bytes(b"changed")
    with pytest.raises(YouTubeUploadError, match="changed after approval"):
        transfer_resumable_upload(session, path, access_token="token", opener=lambda *args, **kwargs: pytest.fail("No request expected"))

def test_reconcile_detects_upload_already_completed(tmp_path):
    path_body = b"video bytes"
    digest_info = {
        "file_size": len(path_body),
        "file_sha256": hashlib.sha256(path_body).hexdigest(),
        "mime_type": "video/mp4",
    }
    from youtube_agent.youtube_upload import ResumableUploadSession

    session = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session",
        len(path_body), digest_info["file_sha256"], "video/mp4", "private",
    )
    reconciled = query_resumable_upload(
        session, access_token="token",
        opener=lambda *args, **kwargs: Response(
            json.dumps({"id": "abcdefghijk"}).encode(), status=200
        ),
    )
    assert reconciled.completed_video_id == "abcdefghijk"
    result = transfer_resumable_upload(reconciled, make_file(tmp_path, body=path_body), access_token="token")
    assert result.video_id == "abcdefghijk"
    assert result.privacy_status == "private"

def test_transfer_uses_immutable_approved_snapshot_if_source_changes_mid_upload(tmp_path):
    original = b"v" * 400000
    path = make_file(tmp_path, body=original)
    info = inspect_upload_file(path)
    session = initiate_resumable_upload(
        access_token="token",
        granted_scopes=("https://www.googleapis.com/auth/youtube.upload",),
        file_info=info,
        metadata=UploadMetadata("Title"),
        approval_store=Approval(), tenant_id="default",
        channel_id="channel",
        job_id="job",
        opener=lambda *args, **kwargs: Response(
            headers={"Location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session"}
        ),
    )
    sent_chunks = []

    def transfer(request, timeout):
        sent_chunks.append(request.data)
        if len(sent_chunks) == 1:
            path.write_bytes(b"tampered after first chunk")
            return Response(status=308, headers={"Range": "bytes=0-262143"})
        return Response(json.dumps({"id": "abcdefghijk"}).encode(), status=201)

    result = transfer_resumable_upload(
        session, path, access_token="token", chunk_size=256 * 1024, opener=transfer
    )
    assert result.video_id == "abcdefghijk"
    assert b"".join(sent_chunks) == original

def test_resumable_session_is_stored_and_loaded_only_for_exact_scope():
    from youtube_agent.youtube_upload import (
        ResumableUploadSession,
        delete_all_resumable_upload_sessions,
        delete_resumable_upload_session,
        load_resumable_upload_session,
        store_resumable_upload_session,
    )

    class Vault:
        def __init__(self):
            self.data = {}

        def set(self, subject, channel, payload):
            self.data[(subject, channel)] = payload

        def get(self, subject, channel):
            return self.data.get((subject, channel))

        def delete(self, subject, channel):
            return self.data.pop((subject, channel), None) is not None

    vault = Vault()
    scope = {
        "channel_id": "UC123",
        "job_id": "job-1",
        "file_sha256": "d" * 64,
        "privacy_status": "private",
        "metadata": {"title": "approved"},
    }
    session = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=opaque-session",
        123, "d" * 64, "video/mp4", "private",
    )
    store_resumable_upload_session(
        vault, account_subject="subject", channel_id="UC123", job_id="job-1",
        approval_scope=scope, session=session,
    )
    loaded = load_resumable_upload_session(
        vault, account_subject="subject", channel_id="UC123", job_id="job-1",
        approval_scope=scope,
    )
    assert loaded == session
    changed_scope = {**scope, "privacy_status": "unlisted"}
    with pytest.raises(YouTubeUploadError, match="does not match"):
        load_resumable_upload_session(
            vault, account_subject="subject", channel_id="UC123", job_id="job-1",
            approval_scope=changed_scope,
        )
    assert delete_resumable_upload_session(
        vault, account_subject="subject", channel_id="UC123", job_id="job-1"
    )

    second = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=opaque-session-2",
        123, "d" * 64, "video/mp4", "private",
    )
    store_resumable_upload_session(
        vault, account_subject="subject", channel_id="UC123", job_id="job-2",
        approval_scope={**scope, "job_id": "job-2"}, session=second,
    )
    assert delete_all_resumable_upload_sessions(
        vault, account_subject="subject", channel_id="UC123"
    ) == 1
    assert not vault.data

def test_session_url_is_rolled_back_if_disconnect_index_cannot_be_saved():
    from youtube_agent.youtube_upload import (
        ResumableUploadSession,
        store_resumable_upload_session,
    )

    class FailingIndexVault:
        def __init__(self):
            self.data = {}

        def get(self, subject, key):
            return self.data.get((subject, key))

        def set(self, subject, key, value):
            if key.endswith(":upload-session-index"):
                raise RuntimeError("simulated keyring index failure")
            self.data[(subject, key)] = value

        def delete(self, subject, key):
            return self.data.pop((subject, key), None) is not None

    vault = FailingIndexVault()
    session = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=rollback-session",
        123, "a" * 64, "video/mp4", "private",
    )
    with pytest.raises(YouTubeUploadError, match="storage failed"):
        store_resumable_upload_session(
            vault,
            account_subject="subject",
            channel_id="UC123",
            job_id="job-rollback",
            approval_scope={"channel_id": "UC123", "job_id": "job-rollback"},
            session=session,
        )
    assert not vault.data



def test_transient_google_server_error_retries_with_bounded_backoff(monkeypatch):
    from youtube_agent import youtube_upload

    waits = []
    monkeypatch.setattr(youtube_upload.time, "sleep", waits.append)
    calls = []

    def opener(request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                request.full_url, 503, "Unavailable", {"Retry-After": "1"}, io.BytesIO()
            )
        return Response(status=200)

    response = youtube_upload._open(
        urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos"),
        opener=opener,
    )
    assert response.status == 200
    assert len(calls) == 2
    assert waits == [1.0]


def test_transient_google_server_error_uses_exponential_backoff_when_header_invalid(monkeypatch):
    from youtube_agent import youtube_upload

    waits = []
    monkeypatch.setattr(youtube_upload.time, "sleep", waits.append)
    calls = []

    def opener(request, timeout):
        calls.append(request)
        raise urllib.error.HTTPError(
            request.full_url, 503, "Unavailable", {"Retry-After": "later"}, io.BytesIO()
        )

    with pytest.raises(YouTubeUploadError, match="request was rejected"):
        youtube_upload._open(
            urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos"),
            opener=opener,
        )
    assert len(calls) == 4
    assert waits == [0.25, 0.5, 1.0]


def test_expired_resumable_session_returns_recovery_guidance():
    from youtube_agent import youtube_upload

    def opener(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 404, "Not Found", {}, io.BytesIO()
        )

    with pytest.raises(YouTubeUploadError, match="verify YouTube Studio"):
        youtube_upload._open(
            urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos"),
            opener=opener,
        )

@pytest.mark.parametrize("metadata, message", [
    (None, "metadata is invalid"),
    (UploadMetadata("  "), "title must be"),
    (UploadMetadata("x" * 101), "title must be"),
    (UploadMetadata("Title", description="x" * 5001), "description is too long"),
    (UploadMetadata("Title", tags=["tag"]), "tags are invalid"),
    (UploadMetadata("Title", tags=("",)), "tags are invalid"),
    (UploadMetadata("Title", category_id="1x"), "category ID is invalid"),
    (UploadMetadata("Title", made_for_kids=None), "declaration must be explicit"),
])
def test_upload_metadata_validation_rejects_invalid_fields(metadata, message):
    from youtube_agent.youtube_upload import _validate_metadata

    with pytest.raises(YouTubeUploadError, match=message):
        _validate_metadata(metadata)


@pytest.mark.parametrize("url", [
    "http://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=x",
    "https://evil.example/upload/youtube/v3/videos?uploadType=resumable&upload_id=x",
    "https://www.googleapis.com.evil.example/upload/youtube/v3/videos?uploadType=resumable&upload_id=x",
    "https://user@www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=x",
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable",
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=x#fragment",
    "https://www.googleapis.com:444/upload/youtube/v3/videos?uploadType=resumable&upload_id=x",
    "not a url",
])
def test_upload_session_url_rejects_untrusted_or_malformed_values(url):
    from youtube_agent.youtube_upload import _validate_session_url

    with pytest.raises(YouTubeUploadError):
        _validate_session_url(url)


@pytest.mark.parametrize("raw", ["not-json", "{}", "[\"job\", 3]", "[\"job\", \"job\"]", "[\" padded \"]"])
def test_upload_session_index_rejects_corrupt_or_unsafe_values(raw):
    from youtube_agent.youtube_upload import _decode_upload_session_index

    with pytest.raises(YouTubeUploadError, match="index is invalid"):
        _decode_upload_session_index(raw)


def test_upload_file_inspection_rejects_empty_and_unsupported_files(tmp_path):
    empty = make_file(tmp_path, "empty.mp4", b"")
    with pytest.raises(YouTubeUploadError, match="size"):
        inspect_upload_file(empty)
    unsupported = make_file(tmp_path, "notes.txt", b"not a video")
    with pytest.raises(YouTubeUploadError, match="MIME"):
        inspect_upload_file(unsupported)

@pytest.mark.parametrize("range_header", ["bytes=1-10", "bytes=0-x", "bytes=0-999999"])
def test_reconcile_rejects_invalid_or_out_of_bounds_google_ranges(tmp_path, range_header):
    from youtube_agent.youtube_upload import ResumableUploadSession

    session = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session",
        100, hashlib.sha256(b"x" * 100).hexdigest(), "video/mp4", "private",
    )
    with pytest.raises(YouTubeUploadError, match="byte range"):
        query_resumable_upload(
            session, access_token="token",
            opener=lambda *args, **kwargs: Response(status=308, headers={"Range": range_header}),
        )


@pytest.mark.parametrize("status, payload, message", [
    (200, b"not-json", "response was invalid"),
    (201, b"{}", "omitted a valid video ID"),
    (201, json.dumps({"id": "short"}).encode(), "omitted a valid video ID"),
    (500, b"{}", "reconciliation failed"),
])
def test_reconcile_rejects_ambiguous_or_failed_completion(status, payload, message):
    from youtube_agent.youtube_upload import ResumableUploadSession

    session = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session",
        100, "a" * 64, "video/mp4", "private",
    )
    with pytest.raises(YouTubeUploadError, match=message):
        query_resumable_upload(
            session, access_token="token",
            opener=lambda *args, **kwargs: Response(payload, status=status),
        )


def test_transfer_rejects_server_acknowledgement_outside_sent_chunk(tmp_path):
    body = b"v" * 300000
    path = make_file(tmp_path, body=body)
    info = inspect_upload_file(path)
    from youtube_agent.youtube_upload import ResumableUploadSession

    session = ResumableUploadSession(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=session",
        info["file_size"], info["file_sha256"], "video/mp4", "private",
    )
    with pytest.raises(YouTubeUploadError, match="did not acknowledge"):
        transfer_resumable_upload(
            session, path, access_token="token", chunk_size=256 * 1024,
            opener=lambda *args, **kwargs: Response(status=308, headers={"Range": "bytes=0-299999"}),
        )


def test_upload_retry_exhaustion_stops_after_bounded_attempts(monkeypatch):
    from youtube_agent import youtube_upload

    waits = []
    calls = []
    monkeypatch.setattr(youtube_upload.time, "sleep", waits.append)

    def opener(request, timeout):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, 503, "Unavailable", {}, io.BytesIO())

    with pytest.raises(YouTubeUploadError, match="request was rejected"):
        youtube_upload._open(
            urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos"),
            opener=opener,
        )
    assert len(calls) == 4
    assert waits == [0.25, 0.5, 1.0]

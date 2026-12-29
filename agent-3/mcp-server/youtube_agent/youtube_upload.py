"""Approval-gated, private/unlisted YouTube resumable upload primitives.

Callers must obtain an exact approval for the complete channel/job/file/
metadata/privacy scope before initiating an upload. Public privacy states and
scheduling are deliberately unsupported.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .audit import canonical_scope_hash
from .oauth import YOUTUBE_UPLOAD_SCOPE

_UPLOAD_ENDPOINT = "https://www.googleapis.com/upload/youtube/v3/videos"
_UPLOAD_HOST = "www.googleapis.com"
_UPLOAD_PATH = "/upload/youtube/v3/videos"
_MAX_METADATA_BYTES = 64 * 1024
_MAX_VIDEO_BYTES = 256 * 1024 * 1024 * 1024
_DEFAULT_CHUNK_BYTES = 8 * 1024 * 1024
_TIMEOUT_SECONDS = 30
_SESSION_INDEX_LOCK = threading.RLock()
_ALLOWED_PRIVACY = frozenset({"private", "unlisted"})
_ALLOWED_MIME = frozenset({
    "video/mp4", "video/quicktime", "video/webm", "video/x-msvideo",
    "video/x-matroska", "video/mpeg", "video/3gpp",
})


class YouTubeUploadError(RuntimeError):
    """Raised when a guarded resumable upload fails."""


@dataclass(frozen=True)
class UploadMetadata:
    title: str
    description: str = ""
    tags: tuple[str, ...] = ()
    category_id: str = "22"
    privacy_status: str = "private"
    made_for_kids: bool = False


@dataclass(frozen=True)
class ResumableUploadSession:
    """In-memory upload session; the session URL is a secret capability."""

    session_url: str = field(repr=False)
    file_size: int
    file_sha256: str
    mime_type: str
    privacy_status: str
    next_byte_offset: int = 0
    completed_video_id: str | None = None


@dataclass(frozen=True)
class UploadResult:
    video_id: str
    privacy_status: str
    file_sha256: str
    file_size: int


def _validate_metadata(metadata: UploadMetadata) -> dict[str, Any]:
    if not isinstance(metadata, UploadMetadata):
        raise YouTubeUploadError("Upload metadata is invalid")
    if not isinstance(metadata.title, str) or not metadata.title.strip() or len(metadata.title) > 100:
        raise YouTubeUploadError("Video title must be 1 to 100 characters")
    if not isinstance(metadata.description, str) or len(metadata.description) > 5000:
        raise YouTubeUploadError("Video description is too long")
    if not isinstance(metadata.tags, tuple) or len(metadata.tags) > 500:
        raise YouTubeUploadError("Video tags are invalid")
    if any(not isinstance(tag, str) or not tag.strip() or len(tag) > 100 for tag in metadata.tags):
        raise YouTubeUploadError("Video tags are invalid")
    if not isinstance(metadata.category_id, str) or not re.fullmatch(r"[0-9]{1,3}", metadata.category_id):
        raise YouTubeUploadError("YouTube category ID is invalid")
    if not isinstance(metadata.privacy_status, str) or metadata.privacy_status not in _ALLOWED_PRIVACY:
        raise YouTubeUploadError("Only private or unlisted uploads are allowed")
    if not isinstance(metadata.made_for_kids, bool):
        raise YouTubeUploadError("Made-for-kids declaration must be explicit")
    return {
        "snippet": {
            "title": metadata.title,
            "description": metadata.description,
            "tags": list(metadata.tags),
            "categoryId": metadata.category_id,
        },
        "status": {
            "privacyStatus": metadata.privacy_status,
            "selfDeclaredMadeForKids": metadata.made_for_kids,
        },
    }


def inspect_upload_file(path: str | Path, mime_type: str | None = None) -> dict[str, Any]:
    """Hash and validate a local regular video file before approval is requested."""
    try:
        file_path = Path(path)
        if file_path.is_symlink() or not file_path.is_file():
            raise YouTubeUploadError("Upload path must be a regular local file")
        size = file_path.stat().st_size
        if size <= 0 or size > _MAX_VIDEO_BYTES:
            raise YouTubeUploadError("Video file size is outside the supported range")
        guessed = mime_type or mimetypes.guess_type(file_path.name)[0] or ""
        if guessed not in _ALLOWED_MIME:
            raise YouTubeUploadError("Video MIME type is not supported")
        digest = hashlib.sha256()
        with file_path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except YouTubeUploadError:
        raise
    except OSError:
        raise YouTubeUploadError("Video file could not be inspected") from None
    return {
        "path": str(file_path.resolve()),
        "file_size": size,
        "file_sha256": digest.hexdigest(),
        "mime_type": guessed,
    }


def build_upload_approval_scope(
    *, channel_id: str, job_id: str, file_info: dict[str, Any],
    metadata: UploadMetadata,
) -> dict[str, Any]:
    """Return the complete immutable scope which must be approved before upload."""
    if not isinstance(channel_id, str) or not channel_id or len(channel_id) > 128:
        raise YouTubeUploadError("YouTube channel ID is invalid")
    if not isinstance(job_id, str) or not job_id or len(job_id) > 128:
        raise YouTubeUploadError("Upload job ID is invalid")
    body = _validate_metadata(metadata)
    if (
        not isinstance(file_info, dict)
        or not isinstance(file_info.get("file_sha256"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", file_info["file_sha256"])
        or isinstance(file_info.get("file_size"), bool)
        or not isinstance(file_info.get("file_size"), int)
        or not 0 < file_info["file_size"] <= _MAX_VIDEO_BYTES
        or not isinstance(file_info.get("mime_type"), str)
        or file_info.get("mime_type") not in _ALLOWED_MIME
    ):
        raise YouTubeUploadError("Inspected video file information is invalid")
    return {
        "channel_id": channel_id,
        "job_id": job_id,
        "file_sha256": file_info["file_sha256"],
        "file_size": file_info["file_size"],
        "mime_type": file_info["mime_type"],
        "metadata": body,
        "privacy_status": metadata.privacy_status,
        "scheduled_at": None,
    }


def _validate_session_url(value: str) -> str:
    try:
        parsed = urllib.parse.urlsplit(value)
        query = urllib.parse.parse_qs(parsed.query, strict_parsing=True)
        port = parsed.port
    except (TypeError, ValueError):
        raise YouTubeUploadError("Google returned an invalid upload session URL") from None
    if (
        parsed.scheme != "https" or parsed.hostname != _UPLOAD_HOST
        or port not in (None, 443) or parsed.username is not None
        or parsed.password is not None or parsed.fragment
        or parsed.path != _UPLOAD_PATH
        or query.get("uploadType") != ["resumable"]
        or len(query.get("upload_id", [])) != 1
        or not query["upload_id"][0] or len(query["upload_id"][0]) > 2048
    ):
        raise YouTubeUploadError("Google returned an unsafe upload session URL")
    return value


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _response_status(response: Any) -> int:
    return getattr(response, "status", None) or getattr(response, "code", 200)


def _open(request: urllib.request.Request, *, opener: Callable[..., Any] | None, timeout: int = _TIMEOUT_SECONDS):
    """Open a YouTube request with bounded retries for transient server errors."""
    if opener is None:
        opener = urllib.request.build_opener(_NoRedirectHandler()).open
    retryable_statuses = {500, 502, 503, 504}
    max_attempts = 4
    for attempt in range(max_attempts):
        try:
            return opener(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            # 308 is the normal resumable protocol response; urllib exposes it
            # as an HTTPError rather than a normal response.
            if exc.code == 308:
                return exc
            if exc.code == 404:
                raise YouTubeUploadError(
                    "YouTube upload session was not found or has expired; verify YouTube Studio before clearing the local session"
                ) from None
            if exc.code not in retryable_statuses or attempt == max_attempts - 1:
                raise YouTubeUploadError("YouTube upload request was rejected") from None
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            try:
                delay = min(2.0, max(0.0, float(retry_after))) if retry_after is not None else 0.25 * (2 ** attempt)
            except (TypeError, ValueError):
                delay = 0.25 * (2 ** attempt)
            try:
                exc.close()
            except Exception:  # noqa: BLE001, S110 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning; best-effort cleanup or diagnostic parsing must not mask the primary operation failure
                pass
            time.sleep(delay)
        except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
            raise YouTubeUploadError("YouTube upload request failed") from None
    raise YouTubeUploadError("YouTube upload request failed")


def initiate_resumable_upload(
    *,
    access_token: str,
    granted_scopes: tuple[str, ...],
    file_info: dict[str, Any],
    metadata: UploadMetadata,
    approval_store: Any,
    channel_id: str,
    job_id: str,
    tenant_id: str,
    opener: Callable[..., Any] | None = None,
) -> ResumableUploadSession:
    """Initiate a session only when an exact, unexpired approval exists."""
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise YouTubeUploadError("Google access token is invalid")
    if not isinstance(granted_scopes, tuple) or YOUTUBE_UPLOAD_SCOPE not in granted_scopes:
        raise YouTubeUploadError("Explicit YouTube upload OAuth permission is required")
    scope = build_upload_approval_scope(
        channel_id=channel_id, job_id=job_id, file_info=file_info, metadata=metadata
    )
    if not approval_store.has_exact_approval(
        tenant_id=tenant_id,
        channel_id=channel_id, job_id=job_id, action="upload_private", scope=scope
    ):
        raise YouTubeUploadError("Exact human approval for this file and metadata is required")
    body = json.dumps(_validate_metadata(metadata), separators=(",", ":")).encode("utf-8")
    if len(body) > _MAX_METADATA_BYTES:
        raise YouTubeUploadError("Upload metadata is too large")
    params = urllib.parse.urlencode({"uploadType": "resumable", "part": "snippet,status"})
    request = urllib.request.Request(
        _UPLOAD_ENDPOINT + "?" + params,
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_info["file_size"]),
            "X-Upload-Content-Type": file_info["mime_type"],
        },
        method="POST",
    )
    response = _open(request, opener=opener)
    with response:
        status = _response_status(response)
        location = response.headers.get("Location", "")
        response.read(_MAX_METADATA_BYTES + 1)
    if status not in (200, 201):
        raise YouTubeUploadError("YouTube did not create a resumable upload session")
    return ResumableUploadSession(
        session_url=_validate_session_url(location),
        file_size=file_info["file_size"],
        file_sha256=file_info["file_sha256"],
        mime_type=file_info["mime_type"],
        privacy_status=metadata.privacy_status,
    )


def query_resumable_upload(
    session: ResumableUploadSession,
    *,
    access_token: str,
    opener: Callable[..., Any] | None = None,
) -> ResumableUploadSession:
    """Reconcile server-accepted byte offset after an interrupted transfer."""
    if not isinstance(session, ResumableUploadSession):
        raise YouTubeUploadError("Upload session is invalid")
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise YouTubeUploadError("Google access token is invalid")
    request = urllib.request.Request(
        _validate_session_url(session.session_url),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Length": "0",
            "Content-Range": f"bytes */{session.file_size}",
        },
        method="PUT",
    )
    response = _open(request, opener=opener)
    with response:
        status = _response_status(response)
        range_header = response.headers.get("Range", "")
        payload = response.read(_MAX_METADATA_BYTES + 1)
    if status in (200, 201):
        try:
            completed = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise YouTubeUploadError("Completed upload reconciliation response was invalid") from None
        video_id = completed.get("id") if isinstance(completed, dict) else None
        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise YouTubeUploadError("Completed upload reconciliation omitted a valid video ID")
        return ResumableUploadSession(
            session.session_url, session.file_size, session.file_sha256,
            session.mime_type, session.privacy_status, session.file_size, video_id,
        )
    if status != 308:
        raise YouTubeUploadError("Upload session reconciliation failed")
    if not range_header:
        offset = 0
    else:
        match = re.fullmatch(r"bytes=0-([0-9]+)", range_header.strip())
        if not match:
            raise YouTubeUploadError("Google returned an invalid upload byte range")
        offset = int(match.group(1)) + 1
    if offset > session.file_size:
        raise YouTubeUploadError("Google upload byte range exceeds the source file")
    return ResumableUploadSession(
        session.session_url, session.file_size, session.file_sha256,
        session.mime_type, session.privacy_status, offset,
    )


def transfer_resumable_upload(
    session: ResumableUploadSession,
    file_path: str | Path,
    *,
    access_token: str,
    chunk_size: int = _DEFAULT_CHUNK_BYTES,
    opener: Callable[..., Any] | None = None,
) -> UploadResult:
    """Transfer chunks from a reconciled offset; never changes privacy status."""
    if not isinstance(session, ResumableUploadSession):
        raise YouTubeUploadError("Upload session is invalid")
    if not isinstance(access_token, str) or not access_token or len(access_token) > 16384:
        raise YouTubeUploadError("Google access token is invalid")
    if session.completed_video_id:
        return UploadResult(
            session.completed_video_id, session.privacy_status,
            session.file_sha256, session.file_size,
        )
    if isinstance(chunk_size, bool) or not isinstance(chunk_size, int) or chunk_size < 256 * 1024 or chunk_size % (256 * 1024):
        raise YouTubeUploadError("Chunk size must be a positive multiple of 256 KiB")
    info = inspect_upload_file(file_path, session.mime_type)
    if info["file_size"] != session.file_size or info["file_sha256"] != session.file_sha256:
        raise YouTubeUploadError("Source video changed after approval; a new approval is required")
    offset = session.next_byte_offset
    if not 0 <= offset <= session.file_size:
        raise YouTubeUploadError("Upload resume offset is invalid")
    try:
        # Upload from a private temporary snapshot rather than reopening the
        # mutable source path. Hash the snapshot before sending any bytes so
        # the bytes transferred are exactly the approved content.
        with Path(file_path).open("rb") as source, tempfile.TemporaryFile(mode="w+b") as snapshot:
            snapshot_hash = hashlib.sha256()
            snapshot_size = 0
            for source_chunk in iter(lambda: source.read(1024 * 1024), b""):
                snapshot.write(source_chunk)
                snapshot_hash.update(source_chunk)
                snapshot_size += len(source_chunk)
            if snapshot_size != session.file_size or snapshot_hash.hexdigest() != session.file_sha256:
                raise YouTubeUploadError("Source video changed after approval; a new approval is required")
            snapshot.seek(offset)
            while offset < session.file_size:
                chunk = snapshot.read(min(chunk_size, session.file_size - offset))
                if not chunk:
                    raise YouTubeUploadError("Approved video snapshot ended before the expected size")
                end = offset + len(chunk) - 1
                request = urllib.request.Request(
                    _validate_session_url(session.session_url),
                    data=chunk,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Length": str(len(chunk)),
                        "Content-Type": session.mime_type,
                        "Content-Range": f"bytes {offset}-{end}/{session.file_size}",
                    },
                    method="PUT",
                )
                response = _open(request, opener=opener)
                with response:
                    status = _response_status(response)
                    range_header = response.headers.get("Range", "")
                    payload = response.read(_MAX_METADATA_BYTES + 1)
                if status in (200, 201):
                    try:
                        result = json.loads(payload.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        raise YouTubeUploadError("YouTube upload completion response was invalid") from None
                    video_id = result.get("id") if isinstance(result, dict) else None
                    if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                        raise YouTubeUploadError("YouTube upload completion omitted a valid video ID")
                    return UploadResult(video_id, session.privacy_status, info["file_sha256"], info["file_size"])
                if status != 308:
                    raise YouTubeUploadError("YouTube resumable upload did not accept the chunk")
                if not range_header:
                    next_offset = 0
                else:
                    match = re.fullmatch(r"bytes=0-([0-9]+)", range_header.strip())
                    if not match:
                        raise YouTubeUploadError("Google returned an invalid upload byte range")
                    next_offset = int(match.group(1)) + 1
                if next_offset <= offset or next_offset > end + 1:
                    raise YouTubeUploadError("Google did not acknowledge the uploaded chunk range")
                offset = next_offset
                snapshot.seek(offset)
    except YouTubeUploadError:
        raise
    except OSError:
        raise YouTubeUploadError("Source video could not be read during upload") from None
    raise YouTubeUploadError("Upload session ended without a completion response")



def _upload_session_key(channel_id: str, job_id: str) -> str:
    if (
        not isinstance(channel_id, str) or not channel_id or len(channel_id) > 128
        or channel_id != channel_id.strip()
        or not isinstance(job_id, str) or not job_id or len(job_id) > 128
        or job_id != job_id.strip()
    ):
        raise YouTubeUploadError("Upload session channel or job ID is invalid")
    return f"{channel_id}:upload-session:{job_id}"


def store_resumable_upload_session(
    vault: Any,
    *,
    account_subject: str,
    channel_id: str,
    job_id: str,
    approval_scope: dict[str, Any],
    session: ResumableUploadSession,
) -> None:
    """Persist the bearer-like Google session URL only in the supported OS vault."""
    if not isinstance(session, ResumableUploadSession):
        raise YouTubeUploadError("Upload session is invalid")
    if session.completed_video_id:
        raise YouTubeUploadError("A completed upload session must not be persisted")
    if (
        not isinstance(session.file_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", session.file_sha256)
        or isinstance(session.file_size, bool)
        or not isinstance(session.file_size, int)
        or not 0 < session.file_size <= _MAX_VIDEO_BYTES
        or not isinstance(session.mime_type, str)
        or session.mime_type not in _ALLOWED_MIME
        or not isinstance(session.privacy_status, str)
        or session.privacy_status not in _ALLOWED_PRIVACY
    ):
        raise YouTubeUploadError("Upload session metadata is invalid")
    payload = {
        "version": 1,
        "scope_hash": canonical_scope_hash(approval_scope),
        "session_url": _validate_session_url(session.session_url),
        "file_size": session.file_size,
        "file_sha256": session.file_sha256,
        "mime_type": session.mime_type,
        "privacy_status": session.privacy_status,
    }
    index_key = f"{channel_id}:upload-session-index"
    try:
        with _SESSION_INDEX_LOCK:
            raw_index = vault.get(account_subject, index_key)
            jobs = _decode_upload_session_index(raw_index)
            if job_id not in jobs and len(jobs) >= 1000:
                raise YouTubeUploadError("Too many active upload sessions for this channel")
            session_key = _upload_session_key(channel_id, job_id)
            vault.set(account_subject, session_key, json.dumps(
                payload, separators=(",", ":"), sort_keys=True
            ))
            if job_id not in jobs:
                jobs.add(job_id)
                try:
                    vault.set(account_subject, index_key, json.dumps(sorted(jobs)))
                except Exception:
                    # Do not leave a bearer-like session URL outside the
                    # disconnect cleanup index if index persistence fails.
                    try:
                        vault.delete(account_subject, session_key)
                    except Exception:  # noqa: BLE001, S110 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning; best-effort cleanup or diagnostic parsing must not mask the primary operation failure
                        pass
                    raise
    except YouTubeUploadError:
        raise
    except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
        raise YouTubeUploadError("Secure upload-session storage failed") from None


def load_resumable_upload_session(
    vault: Any,
    *,
    account_subject: str,
    channel_id: str,
    job_id: str,
    approval_scope: dict[str, Any],
) -> ResumableUploadSession | None:
    """Load only a session whose channel/job/file/metadata scope still matches."""
    try:
        raw = vault.get(account_subject, _upload_session_key(channel_id, job_id))
    except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
        raise YouTubeUploadError("Secure upload-session retrieval failed") from None
    if raw is None:
        return None
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise YouTubeUploadError("Stored upload session is invalid") from None
    if (
        not isinstance(payload, dict) or payload.get("version") != 1
        or payload.get("scope_hash") != canonical_scope_hash(approval_scope)
        or not isinstance(payload.get("session_url"), str)
        or isinstance(payload.get("file_size"), bool)
        or not isinstance(payload.get("file_size"), int)
        or not isinstance(payload.get("file_sha256"), str)
        or not isinstance(payload.get("mime_type"), str)
        or not isinstance(payload.get("privacy_status"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", payload.get("file_sha256", ""))
        or isinstance(payload.get("file_size"), bool)
        or not isinstance(payload.get("file_size"), int)
        or not 0 < payload["file_size"] <= _MAX_VIDEO_BYTES
        or payload.get("mime_type") not in _ALLOWED_MIME
        or payload.get("privacy_status") not in _ALLOWED_PRIVACY
    ):
        raise YouTubeUploadError("Stored upload session does not match the approved scope")
    return ResumableUploadSession(
        session_url=_validate_session_url(payload["session_url"]),
        file_size=payload["file_size"],
        file_sha256=payload["file_sha256"],
        mime_type=payload["mime_type"],
        privacy_status=payload["privacy_status"],
    )


def _decode_upload_session_index(raw: Any) -> set[str]:
    if raw is None:
        return set()
    try:
        values = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise YouTubeUploadError("Stored upload-session index is invalid") from None
    if (
        not isinstance(values, list) or len(values) > 1000
        or any(
            not isinstance(value, str) or not value or len(value) > 128
            or value != value.strip()
            for value in values
        )
        or len(set(values)) != len(values)
    ):
        raise YouTubeUploadError("Stored upload-session index is invalid")
    return set(values)


def delete_resumable_upload_session(
    vault: Any, *, account_subject: str, channel_id: str, job_id: str,
) -> bool:
    """Delete one OS-vault session capability and update the channel index."""
    try:
        with _SESSION_INDEX_LOCK:
            deleted = bool(vault.delete(account_subject, _upload_session_key(channel_id, job_id)))
            index_key = f"{channel_id}:upload-session-index"
            jobs = _decode_upload_session_index(vault.get(account_subject, index_key))
            if job_id in jobs:
                jobs.remove(job_id)
                if jobs:
                    vault.set(account_subject, index_key, json.dumps(sorted(jobs)))
                else:
                    vault.delete(account_subject, index_key)
            return deleted
    except YouTubeUploadError:
        raise
    except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
        raise YouTubeUploadError("Secure upload-session deletion failed") from None


def delete_all_resumable_upload_sessions(
    vault: Any, *, account_subject: str, channel_id: str,
) -> int:
    """Remove all persisted resumable session capabilities for a disconnected channel."""
    if not isinstance(channel_id, str) or not channel_id or len(channel_id) > 128:
        raise YouTubeUploadError("Upload session channel ID is invalid")
    try:
        with _SESSION_INDEX_LOCK:
            index_key = f"{channel_id}:upload-session-index"
            jobs = _decode_upload_session_index(vault.get(account_subject, index_key))
            deleted = 0
            for job_id in jobs:
                if vault.delete(account_subject, _upload_session_key(channel_id, job_id)):
                    deleted += 1
            vault.delete(account_subject, index_key)
            return deleted
    except YouTubeUploadError:
        raise
    except Exception:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
        raise YouTubeUploadError("Secure upload-session cleanup failed") from None

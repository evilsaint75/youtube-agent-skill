import pytest

from youtube_agent.audit import AuditApprovalStore
from youtube_agent.upload_approval_cli import main
from youtube_agent.youtube_upload import (
    UploadMetadata,
    build_upload_approval_scope,
    inspect_upload_file,
)


def test_interactive_cli_records_exact_approval_for_private_upload(tmp_path):
    video = tmp_path / "draft.mp4"
    video.write_bytes(b"synthetic video")
    info = inspect_upload_file(video)
    phrase = f"APPROVE UPLOAD {info['file_sha256'][:12]}"
    output = []

    result = main(
        [
            "--db", str(tmp_path / "agent3.sqlite3"),
            "--channel-id", "UC123",
            "--job-id", "job-1",
            "--video", str(video),
            "--title", "Reviewed title",
            "--description", "Approved description",
            "--tag", "education",
            "--privacy", "private",
            "--not-made-for-kids",
        ],
        input_fn=lambda _prompt: phrase,
        output_fn=output.append,
        authenticate_fn=lambda _channel_id: "verified-google-subject",
    )

    metadata = UploadMetadata(
        "Reviewed title", "Approved description", ("education",), "22", "private", False
    )
    scope = build_upload_approval_scope(
        channel_id="UC123", job_id="job-1", file_info=info, metadata=metadata
    )
    store = AuditApprovalStore(tmp_path / "agent3.sqlite3")
    assert result == 0
    assert store.has_exact_approval(
        tenant_id="default",
        channel_id="UC123", job_id="job-1", action="upload_private", scope=scope
    )
    assert any("NO UPLOAD WILL BE PERFORMED" in line for line in output)
    assert any("does not upload" in line for line in output)
    event = store.list_events(tenant_id="default", channel_id="UC123", job_id="job-1")[0]
    assert event["actor"] == "google-oidc:verified-google-subject"


def test_interactive_cli_rejects_incorrect_confirmation(tmp_path):
    video = tmp_path / "draft.mp4"
    video.write_bytes(b"synthetic video")
    output = []
    result = main(
        [
            "--db", str(tmp_path / "agent3.sqlite3"),
            "--channel-id", "UC123",
            "--job-id", "job-2",
            "--video", str(video),
            "--title", "Reviewed title",
            "--privacy", "unlisted",
            "--made-for-kids",
        ],
        input_fn=lambda _prompt: "yes",
        output_fn=output.append,
        authenticate_fn=lambda _channel_id: "verified-google-subject",
    )
    assert result == 1
    store = AuditApprovalStore(tmp_path / "agent3.sqlite3")
    info = inspect_upload_file(video)
    scope = build_upload_approval_scope(
        channel_id="UC123",
        job_id="job-2",
        file_info=info,
        metadata=UploadMetadata("Reviewed title", privacy_status="unlisted", made_for_kids=True),
    )
    assert not store.has_exact_approval(
        tenant_id="default",
        channel_id="UC123", job_id="job-2", action="upload_private", scope=scope
    )


def test_interactive_cli_requires_explicit_made_for_kids_choice():
    with pytest.raises(SystemExit):
        main(["--channel-id", "UC1", "--job-id", "job", "--video", "x.mp4",
              "--title", "Title", "--privacy", "private"], input_fn=lambda _: "", output_fn=lambda _: None)

def test_google_operator_authentication_requires_verified_channel_access(monkeypatch):
    from types import SimpleNamespace

    import youtube_agent.upload_approval_cli as cli
    from youtube_agent.google_oauth import YouTubeChannel

    monkeypatch.setenv("YOUTUBE_AGENT_GOOGLE_CLIENT_ID", "desktop-client")
    monkeypatch.setattr(cli, "KeyringCredentialVault", lambda: SimpleNamespace(
        get_application_secret=lambda: None
    ))
    monkeypatch.setattr(cli, "authorize_google_desktop", lambda *_args, **_kwargs: SimpleNamespace(
        email_verified=True, access_token="short-lived-token", subject="google-subject"
    ))
    monkeypatch.setattr(cli, "list_authenticated_youtube_channels", lambda _token: (
        YouTubeChannel("UC123", "Verified channel"),
    ))
    assert cli.authenticate_google_operator("UC123") == "google-subject"
    with pytest.raises(PermissionError, match="does not have access"):
        cli.authenticate_google_operator("UC999")


def test_google_operator_authentication_rejects_unverified_email(monkeypatch):
    from types import SimpleNamespace

    import youtube_agent.upload_approval_cli as cli

    monkeypatch.setenv("YOUTUBE_AGENT_GOOGLE_CLIENT_ID", "desktop-client")
    monkeypatch.setattr(cli, "KeyringCredentialVault", lambda: SimpleNamespace(
        get_application_secret=lambda: None
    ))
    monkeypatch.setattr(cli, "authorize_google_desktop", lambda *_args, **_kwargs: SimpleNamespace(
        email_verified=False, access_token="short-lived-token", subject="google-subject"
    ))
    with pytest.raises(PermissionError, match="verified"):
        cli.authenticate_google_operator("UC123")


def test_approval_cli_uses_same_environment_database_as_mcp(monkeypatch, tmp_path):
    database = tmp_path / "shared-agent3.sqlite3"
    monkeypatch.setenv("YOUTUBE_AGENT_DB", str(database))
    video = tmp_path / "draft.mp4"
    video.write_bytes(b"synthetic video")
    result = main(
        [
            "--channel-id", "UC123",
            "--job-id", "job-shared",
            "--video", str(video),
            "--title", "Title",
            "--privacy", "private",
            "--not-made-for-kids",
        ],
        input_fn=lambda _prompt: "reject",
        output_fn=lambda _message: None,
        authenticate_fn=lambda _channel_id: "verified-google-subject",
    )
    assert result == 1
    assert database.is_file()

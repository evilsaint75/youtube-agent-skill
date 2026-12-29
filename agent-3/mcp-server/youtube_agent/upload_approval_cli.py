"""Google-authenticated local-terminal approval for an exact upload scope.

This command verifies a Google OIDC identity and checks that account's access
to the selected YouTube channel before recording a local approval decision.
It never contacts YouTube's upload endpoint.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from .audit import AuditApprovalStore
from .credentials import KeyringCredentialVault
from .google_oauth import authorize_google_desktop, list_authenticated_youtube_channels
from .oauth import DEFAULT_READ_SCOPES
from .youtube_upload import (
    UploadMetadata,
    YouTubeUploadError,
    build_upload_approval_scope,
    inspect_upload_file,
)


def authenticate_google_operator(channel_id: str) -> str:
    """Authenticate the approving operator with Google and verify channel access."""
    client_id = os.environ.get("YOUTUBE_AGENT_GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise ValueError("YOUTUBE_AGENT_GOOGLE_CLIENT_ID is required for authenticated approval")
    vault = KeyringCredentialVault()
    tokens = authorize_google_desktop(
        client_id,
        requested_scopes=tuple(DEFAULT_READ_SCOPES),
        client_secret=vault.get_application_secret(),
    )
    if not tokens.email_verified:
        raise PermissionError("Google account email must be verified before approving uploads")
    channels = list_authenticated_youtube_channels(tokens.access_token)
    if not any(channel.channel_id == channel_id for channel in channels):
        raise PermissionError("Authenticated Google account does not have access to the selected channel")
    return tokens.subject


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="youtube-agent3-approve-upload",
        description="Interactively approve one exact private/unlisted YouTube upload draft.",
    )
    parser.add_argument("--db", type=Path, default=Path(os.environ.get("YOUTUBE_AGENT_DB", "./data/agent3.sqlite3")))
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--description", default="")
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--category-id", default="22")
    parser.add_argument("--privacy", choices=("private", "unlisted"), required=True)
    made_for_kids = parser.add_mutually_exclusive_group(required=True)
    made_for_kids.add_argument("--made-for-kids", dest="made_for_kids", action="store_true")
    made_for_kids.add_argument("--not-made-for-kids", dest="made_for_kids", action="store_false")
    parser.add_argument("--ttl-seconds", type=int, default=900)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn=None,
    output_fn=None,
    authenticate_fn=None,
) -> int:
    args = build_parser().parse_args(argv)
    read_input = input_fn or input
    write_output = output_fn or print
    try:
        file_info = inspect_upload_file(args.video)
        metadata = UploadMetadata(
            title=args.title,
            description=args.description,
            tags=tuple(args.tag),
            category_id=args.category_id,
            privacy_status=args.privacy,
            made_for_kids=args.made_for_kids,
        )
        scope = build_upload_approval_scope(
            channel_id=args.channel_id,
            job_id=args.job_id,
            file_info=file_info,
            metadata=metadata,
        )
        operator_subject = (authenticate_fn or authenticate_google_operator)(args.channel_id)
        store = AuditApprovalStore(args.db)
        tenant_id = os.environ.get("YOUTUBE_AGENT_TENANT_ID", "default").strip()
        if not tenant_id:
            raise ValueError("YOUTUBE_AGENT_TENANT_ID must not be blank")
        request = store.request_approval(
            tenant_id=tenant_id,
            channel_id=args.channel_id,
            job_id=args.job_id,
            action="upload_private",
            scope=scope,
            requested_by=f"google-oidc:{operator_subject}",
            ttl_seconds=args.ttl_seconds,
        )
    except (OSError, ValueError, PermissionError, YouTubeUploadError, RuntimeError) as exc:
        write_output(f"Approval request not created: {type(exc).__name__}: {exc}")
        return 2

    confirmation = f"APPROVE UPLOAD {file_info['file_sha256'][:12]}"
    write_output("UPLOAD APPROVAL REVIEW — NO UPLOAD WILL BE PERFORMED")
    write_output(f"Channel: {args.channel_id}")
    write_output(f"Job: {args.job_id}")
    write_output(f"File: {file_info['path']}")
    write_output(f"SHA-256: {file_info['file_sha256']}")
    write_output(f"Size: {file_info['file_size']} bytes")
    write_output(f"Privacy: {args.privacy}")
    write_output(f"Title: {metadata.title}")
    write_output(f"Description: {metadata.description}")
    write_output(f"Tags: {', '.join(metadata.tags)}")
    write_output(f"Made for kids: {metadata.made_for_kids}")
    write_output(f"Approval expires: {request['expires_at']}")
    write_output(f"To approve this exact file and metadata, type: {confirmation}")
    try:
        answer = read_input("> ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    decision = "approved" if answer == confirmation else "rejected"
    try:
        store.decide_approval(
            request["id"],
            tenant_id=tenant_id,
            decision=decision,
            decided_by=f"google-oidc:{operator_subject}",
            note="Interactive exact-scope terminal confirmation after verified Google OIDC sign-in and channel-access check.",
        )
    except (OSError, ValueError, KeyError) as exc:
        write_output(f"Approval decision could not be recorded: {type(exc).__name__}")
        return 2
    if decision == "approved":
        write_output(f"Exact approval recorded: {request['id']}")
        write_output("This records approval only. It does not upload or publish the video.")
        return 0
    write_output(f"Approval rejected or cancelled: {request['id']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())

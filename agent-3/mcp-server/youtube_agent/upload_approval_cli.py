"""Interactive local-terminal approval for an exact private/unlisted upload scope.

This command records an approval decision only. It never contacts YouTube and
does not authenticate the operating-system user beyond requiring interactive
terminal input; the actor label remains explicitly unverified.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from .audit import AuditApprovalStore
from .youtube_upload import (
    UploadMetadata,
    YouTubeUploadError,
    build_upload_approval_scope,
    inspect_upload_file,
)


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
        store = AuditApprovalStore(args.db)
        request = store.request_approval(
            channel_id=args.channel_id,
            job_id=args.job_id,
            action="upload_private",
            scope=scope,
            requested_by="local-terminal-operator-unverified",
            ttl_seconds=args.ttl_seconds,
        )
    except (OSError, ValueError, YouTubeUploadError) as exc:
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
            decision=decision,
            decided_by="local-terminal-operator-unverified",
            note="Interactive exact-scope terminal confirmation; actor identity is not authenticated.",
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

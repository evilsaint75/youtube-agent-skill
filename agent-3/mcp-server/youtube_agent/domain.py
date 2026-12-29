"""Stable domain types shared by the agent services and provider adapters."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def validate_tenant_id(value: str) -> str:
    """Validate a deployment tenant key; this does not authenticate its caller."""
    if not isinstance(value, str):
        raise ValueError("tenant_id must be a string")
    tenant_id = value.strip()
    if not tenant_id or len(tenant_id) > 128:
        raise ValueError("tenant_id must contain 1 to 128 characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in tenant_id):
        raise ValueError("tenant_id must not contain control characters")
    return tenant_id


class JobStatus(StrEnum):
    BLOCKED = "blocked"
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ActionTier(StrEnum):
    READ_ONLY = "read_only"
    DRAFT = "draft"
    METERED = "metered"
    PUBLIC = "public"
    SENSITIVE = "sensitive"


@dataclass(frozen=True)
class Job:
    id: str
    channel_id: str
    kind: str
    payload: dict[str, Any]
    status: JobStatus
    idempotency_key: str
    created_at: str
    updated_at: str
    error: str | None = None
    tenant_id: str = "default"

    @classmethod
    def new(
        cls,
        *,
        channel_id: str,
        kind: str,
        payload: dict[str, Any],
        idempotency_key: str,
        status: JobStatus = JobStatus.QUEUED,
        tenant_id: str = "default",
    ) -> Job:
        now = utc_now()
        return cls(
            id=str(uuid4()),
            channel_id=channel_id,
            kind=kind,
            payload=payload,
            status=status,
            idempotency_key=idempotency_key,
            created_at=now,
            updated_at=now,
            tenant_id=tenant_id,
        )

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["status"] = self.status.value
        return value


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    job_id: str
    action: str
    scope_hash: str
    requested_at: str
    expires_at: str
    decision: str = "pending"

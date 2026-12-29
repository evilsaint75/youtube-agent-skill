"""Audited local work-item state transitions."""
from __future__ import annotations

from typing import Any

from .audit import AuditApprovalStore
from .domain import JobStatus, validate_tenant_id
from .store import JobStore


def transition_work_item(
    store: JobStore,
    audit_store: AuditApprovalStore,
    *,
    job_id: str,
    channel_id: str,
    new_status: str,
    tenant_id: str,
) -> dict[str, Any]:
    """Transition a channel-scoped job and record its state change.

    State transitions are bookkeeping only; this function does not dispatch work.
    The job commit is preserved if the separate audit append fails, and the
    returned warning makes that partial outcome explicit.
    """
    tenant_id = validate_tenant_id(tenant_id)
    if not channel_id.strip():
        raise ValueError("channel_id is required")
    job = store.get_job(job_id, tenant_id=tenant_id)
    if job is None or job.channel_id != channel_id:
        raise KeyError(job_id)
    try:
        target = JobStatus(new_status)
    except ValueError as exc:
        raise ValueError(f"Unknown work-item status: {new_status}") from exc
    previous = job.status
    updated = store.transition(job_id, target, tenant_id=tenant_id)
    try:
        audit_store.append_event(
            tenant_id=tenant_id,
            actor="local-operator-unverified",
            channel_id=channel_id,
            job_id=job_id,
            action="work_item.transition",
            outcome="success",
            details={"from_status": previous.value, "to_status": updated.status.value},
        )
    except Exception as exc:  # noqa: BLE001 - boundary intentionally sanitizes provider, vault, or audit failures into a safe domain error or warning
        result = updated.to_dict()
        result["audit_warning"] = (
            f"Work item transitioned, but audit event could not be recorded: {type(exc).__name__}"
        )
        return result
    result = updated.to_dict()
    result["audit_recorded"] = True
    result["audit_actor_authenticated"] = False
    return result

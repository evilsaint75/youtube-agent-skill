import pytest

from youtube_agent.audit import AuditApprovalStore
from youtube_agent.domain import JobStatus
from youtube_agent.jobs import transition_work_item
from youtube_agent.store import JobConflictError, JobStore


def test_transition_records_audit_event(tmp_path):
    db = tmp_path / "agent.sqlite3"
    jobs = JobStore(db)
    audit = AuditApprovalStore(db)
    job = jobs.create_job(
        channel_id="channel-a", kind="draft", payload={}, tenant_id="default", idempotency_key="draft-1"
    )

    result = transition_work_item(
        jobs, audit, job_id=job.id, channel_id="channel-a", new_status="running", tenant_id="default"
    )

    assert result["status"] == "running"
    assert result["audit_recorded"] is True
    events = audit.list_events(tenant_id="default", channel_id="channel-a", job_id=job.id)
    assert len(events) == 1
    assert events[0]["action"] == "work_item.transition"
    assert events[0]["details"] == {"from_status": "queued", "to_status": "running"}


def test_transition_rejects_cross_channel_access(tmp_path):
    db = tmp_path / "agent.sqlite3"
    jobs = JobStore(db)
    audit = AuditApprovalStore(db)
    job = jobs.create_job(
        channel_id="channel-a", kind="draft", payload={}, tenant_id="default", idempotency_key="draft-2"
    )

    with pytest.raises(KeyError):
        transition_work_item(
            jobs, audit, job_id=job.id, channel_id="channel-b", new_status="running", tenant_id="default"
        )
    assert jobs.get_job(job.id, tenant_id="default").status == JobStatus.QUEUED


def test_transition_preserves_job_when_audit_append_fails(tmp_path, monkeypatch):
    db = tmp_path / "agent.sqlite3"
    jobs = JobStore(db)
    audit = AuditApprovalStore(db)
    job = jobs.create_job(
        channel_id="channel-a", kind="draft", payload={}, tenant_id="default", idempotency_key="draft-3"
    )

    def fail(**kwargs):
        raise OSError("unavailable")

    monkeypatch.setattr(audit, "append_event", fail)
    result = transition_work_item(
        jobs, audit, job_id=job.id, channel_id="channel-a", new_status="running", tenant_id="default"
    )

    assert jobs.get_job(job.id).status == JobStatus.RUNNING
    assert "audit_warning" in result


def test_transition_keeps_store_guardrails(tmp_path):
    db = tmp_path / "agent.sqlite3"
    jobs = JobStore(db)
    audit = AuditApprovalStore(db)
    job = jobs.create_job(
        channel_id="channel-a", kind="draft", payload={}, tenant_id="default", idempotency_key="draft-4"
    )
    jobs.transition(job.id, JobStatus.RUNNING, tenant_id="default")
    jobs.transition(job.id, JobStatus.SUCCEEDED, tenant_id="default")

    with pytest.raises(JobConflictError):
        transition_work_item(
            jobs, audit, job_id=job.id, channel_id="channel-a", new_status="running", tenant_id="default"
        )

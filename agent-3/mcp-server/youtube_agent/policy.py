"""Fail-closed policy checks for consequential actions."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Decision(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass(frozen=True)
class PolicyResult:
    decision: Decision
    reason: str


# Public publishing and paid generation are deliberately not auto-approved
# by this initial release. Sensitive/destructive actions are always denied
# to the automated executor and must be performed by the owner out of band.
ACTION_TIERS: dict[str, str] = {
    "research": "read_only",
    "analytics_read": "read_only",
    "draft_script": "draft",
    "draft_metadata": "draft",
    "draft_thumbnail": "draft",
    "generate_media": "metered",
    "upload_private": "public",
    "schedule_publication": "public",
    "publish_public": "public",
    "post_comment": "public",
    "delete_video": "sensitive",
    "change_account_security": "sensitive",
}


def evaluate_action(
    action: str,
    *,
    has_exact_approval: bool = False,
    within_budget: bool = False,
) -> PolicyResult:
    """Evaluate an action. Unknown actions are denied (fail closed)."""
    tier = ACTION_TIERS.get(action)
    if tier is None:
        return PolicyResult(Decision.DENY, "Unknown action; policy fails closed.")

    if tier == "read_only":
        return PolicyResult(Decision.ALLOW, "Read-only action.")
    if tier == "draft":
        return PolicyResult(Decision.ALLOW, "Draft-only action; no external side effect.")
    if tier == "metered":
        if not within_budget:
            return PolicyResult(Decision.REQUIRE_APPROVAL, "Paid generation requires an explicit budget and approval.")
        if not has_exact_approval:
            return PolicyResult(Decision.REQUIRE_APPROVAL, "Paid generation requires approval for this exact job and cost.")
        return PolicyResult(Decision.ALLOW, "Exact paid-generation approval and budget are present.")
    if tier == "public":
        if not has_exact_approval:
            return PolicyResult(Decision.REQUIRE_APPROVAL, "External/public action requires exact human approval.")
        return PolicyResult(Decision.ALLOW, "Exact human approval is present.")
    return PolicyResult(Decision.DENY, "Sensitive/destructive action is not executable by the agent.")


def action_tier(action: str) -> str | None:
    """Return the configured tier for an action, if known."""
    return ACTION_TIERS.get(action)

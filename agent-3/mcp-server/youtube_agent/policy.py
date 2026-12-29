"""Fail-closed policy checks for consequential actions and zero-cost operation."""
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


ACTION_TIERS: dict[str, str] = {
    "research": "read_only",
    "analytics_read": "read_only",
    "draft_script": "draft",
    "draft_metadata": "draft",
    "plan_scenes": "draft",
    "generate_local_scene_images": "local_free",
    "inspect_local_video": "read_only",
    "draft_thumbnail": "draft",
    "generate_local_narration": "local_free",
    "transcribe_local_audio": "local_free",
    "render_local_video": "local_free",
    "generate_media": "paid",
    "generate_free_media": "free_quota",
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
    free_quota_available: bool = False,
) -> PolicyResult:
    """Evaluate an action. Unknown and paid actions are denied (fail closed)."""
    tier = ACTION_TIERS.get(action)
    if tier is None:
        return PolicyResult(Decision.DENY, "Unknown action; policy fails closed.")
    if tier == "read_only":
        return PolicyResult(Decision.ALLOW, "Read-only action.")
    if tier == "draft":
        return PolicyResult(Decision.ALLOW, "Draft-only action; no external side effect.")
    if tier == "local_free":
        return PolicyResult(Decision.ALLOW, "Local processing; no hosted provider or payment.")
    if tier == "paid":
        return PolicyResult(Decision.DENY, "Paid generation is disabled by the zero-cost policy.")
    if tier == "free_quota":
        if not free_quota_available:
            return PolicyResult(Decision.DENY, "No verified free allowance is available.")
        return PolicyResult(Decision.ALLOW, "Verified free allowance; no payment or upgrade permitted.")
    if tier == "public":
        if not has_exact_approval:
            return PolicyResult(Decision.REQUIRE_APPROVAL, "External/public action requires exact human approval.")
        return PolicyResult(Decision.ALLOW, "Exact human approval is present.")
    return PolicyResult(Decision.DENY, "Sensitive/destructive action is not executable by the agent.")


def action_tier(action: str) -> str | None:
    """Return the configured tier for an action, if known."""
    return ACTION_TIERS.get(action)

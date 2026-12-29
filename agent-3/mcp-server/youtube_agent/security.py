"""Trusted-principal primitives for a future authenticated MCP deployment.

This module deliberately does not infer identity from MCP tool arguments or
unverified request metadata. The current deployment remains local/single-user.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import FrozenSet


class DeploymentMode(str, Enum):
    LOCAL_SINGLE_OPERATOR = "local_single_operator"
    AUTHENTICATED_SHARED = "authenticated_shared"


@dataclass(frozen=True, slots=True)
class RequestPrincipal:
    """Immutable principal created only by a trusted authentication adapter."""

    issuer: str
    subject: str
    tenant_id: str
    permissions: FrozenSet[str]
    authentication_method: str
    authenticated_at: int
    expires_at: int
    request_id: str

    def __post_init__(self) -> None:
        for field_name in ("issuer", "subject", "tenant_id", "authentication_method", "request_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"{field_name} must be a non-empty trimmed string")
        if self.authenticated_at <= 0 or self.expires_at <= self.authenticated_at:
            raise ValueError("principal authentication and expiry timestamps are invalid")
        if not self.permissions or any(not isinstance(p, str) or not p.strip() for p in self.permissions):
            raise ValueError("principal permissions must be a non-empty set of strings")


class AuthorizationError(PermissionError):
    """Raised when a trusted principal cannot perform an operation."""


def require_permission(principal: RequestPrincipal, permission: str, *, now: int) -> None:
    if now >= principal.expires_at:
        raise AuthorizationError("Authenticated principal has expired")
    if permission not in principal.permissions:
        raise AuthorizationError("Principal is not authorised for this operation")


def require_tenant(principal: RequestPrincipal, tenant_id: str, *, now: int) -> None:
    if now >= principal.expires_at:
        raise AuthorizationError("Authenticated principal has expired")
    if principal.tenant_id != tenant_id:
        raise AuthorizationError("Resource is not available to this tenant")


def require_local_single_operator(mode: DeploymentMode, *, transport: str) -> None:
    """Fail closed if this prototype is started in a shared/network mode."""
    if mode is DeploymentMode.AUTHENTICATED_SHARED:
        raise AuthorizationError(
            "Shared mode is disabled until a trusted ingress adapter and MCP context binding are verified"
        )
    if transport.lower() not in {"stdio", "local"}:
        raise AuthorizationError("Unauthenticated deployment is restricted to local stdio")

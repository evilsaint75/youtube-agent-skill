import pytest

from youtube_agent.security import (
    AuthorizationError,
    DeploymentMode,
    RequestPrincipal,
    require_local_single_operator,
    require_permission,
    require_tenant,
)


def principal(**overrides):
    values = {
        "issuer": "https://issuer.example",
        "subject": "subject-123",
        "tenant_id": "tenant-a",
        "permissions": frozenset({"read", "upload"}),
        "authentication_method": "oidc",
        "authenticated_at": 100,
        "expires_at": 200,
        "request_id": "request-1",
    }
    values.update(overrides)
    return RequestPrincipal(**values)


def test_principal_is_immutable():
    identity = principal()
    with pytest.raises(AttributeError):
        identity.tenant_id = "tenant-b"


@pytest.mark.parametrize("field,value", [
    ("issuer", ""), ("subject", " "), ("tenant_id", ""),
    ("authentication_method", ""), ("request_id", ""),
])
def test_principal_rejects_missing_identity_fields(field, value):
    with pytest.raises(ValueError):
        principal(**{field: value})


def test_principal_rejects_invalid_lifetime_and_empty_permissions():
    with pytest.raises(ValueError, match="timestamps"):
        principal(authenticated_at=200, expires_at=200)
    with pytest.raises(ValueError, match="permissions"):
        principal(permissions=frozenset())


def test_permission_check_allows_only_granted_unexpired_permission():
    identity = principal()
    require_permission(identity, "read", now=150)
    with pytest.raises(AuthorizationError):
        require_permission(identity, "admin", now=150)
    with pytest.raises(AuthorizationError, match="expired"):
        require_permission(identity, "read", now=200)


def test_tenant_check_is_exact_and_fails_closed():
    identity = principal()
    require_tenant(identity, "tenant-a", now=150)
    with pytest.raises(AuthorizationError):
        require_tenant(identity, "tenant-b", now=150)
    with pytest.raises(AuthorizationError, match="expired"):
        require_tenant(identity, "tenant-a", now=200)


def test_unauthenticated_mode_is_local_stdio_only():
    require_local_single_operator(DeploymentMode.LOCAL_SINGLE_OPERATOR, transport="stdio")
    with pytest.raises(AuthorizationError, match="local stdio"):
        require_local_single_operator(DeploymentMode.LOCAL_SINGLE_OPERATOR, transport="streamable-http")


def test_shared_mode_remains_disabled():
    with pytest.raises(AuthorizationError, match="Shared mode is disabled"):
        require_local_single_operator(DeploymentMode.AUTHENTICATED_SHARED, transport="stdio")

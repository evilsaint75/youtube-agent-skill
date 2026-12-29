import pytest

from youtube_agent.domain import validate_tenant_id


@pytest.mark.parametrize("tenant_id", ["default", "tenant-a", "org:team-1", "  tenant-a  "])
def test_validate_tenant_id_accepts_and_normalises_keys(tenant_id):
    assert validate_tenant_id(tenant_id) == tenant_id.strip()


@pytest.mark.parametrize("tenant_id", ["", " ", "x" * 129, None, 1, "tenant\nother", "tenant\x7fother"])
def test_validate_tenant_id_rejects_invalid_keys(tenant_id):
    with pytest.raises((ValueError, TypeError), match="tenant_id"):
        validate_tenant_id(tenant_id)

"""Static checks for local worker service installer scripts."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "agent-3" / "scripts"


@pytest.mark.parametrize(
    "script_name",
    ["install-worker-user-service.sh", "uninstall-worker-user-service.sh"],
)
def test_systemd_worker_scripts_have_valid_bash_syntax(script_name: str) -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not available on this platform")
    result = subprocess.run(
        [bash, "-n", str(SCRIPTS / script_name)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_systemd_worker_installer_help_does_not_change_host_state() -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not available on this platform")
    result = subprocess.run(
        [bash, str(SCRIPTS / "install-worker-user-service.sh"), "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "systemd worker service" in result.stdout

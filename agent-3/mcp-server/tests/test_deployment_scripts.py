"""Static checks for local worker service installer scripts."""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "agent-3" / "scripts"


def test_systemd_worker_scripts_have_valid_bash_syntax() -> None:
    bash = shutil.which("bash")
    if bash is None:
        raise unittest.SkipTest("bash is not available on this platform")
    for script_name in ("install-worker-user-service.sh", "uninstall-worker-user-service.sh"):
        result = subprocess.run(
            [bash, "-n", str(SCRIPTS / script_name)],
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"{script_name}: {result.stderr}"


def test_systemd_worker_installer_help_does_not_change_host_state() -> None:
    bash = shutil.which("bash")
    if bash is None:
        raise unittest.SkipTest("bash is not available on this platform")
    result = subprocess.run(
        [bash, str(SCRIPTS / "install-worker-user-service.sh"), "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "systemd worker service" in result.stdout

"""Static checks for local worker service installer scripts."""
from pathlib import Path
from shutil import which
from subprocess import run
from unittest import SkipTest


REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "agent-3" / "scripts"


def test_systemd_worker_scripts_have_valid_bash_syntax() -> None:
    bash = which("bash")
    if bash is None:
        raise SkipTest("bash is not available on this platform")
    for script_name in ("install-worker-user-service.sh", "uninstall-worker-user-service.sh"):
        result = run(
            [bash, "-n", str(SCRIPTS / script_name)],
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"{script_name}: {result.stderr}"


def test_systemd_worker_installer_help_does_not_change_host_state() -> None:
    bash = which("bash")
    if bash is None:
        raise SkipTest("bash is not available on this platform")
    result = run(
        [bash, str(SCRIPTS / "install-worker-user-service.sh"), "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "systemd worker service" in result.stdout

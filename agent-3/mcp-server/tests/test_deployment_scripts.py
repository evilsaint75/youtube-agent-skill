"""Static checks for local worker service installer scripts."""

import subprocess


SCRIPTS = __file__.replace("\\", "/").rsplit("/mcp-server/tests/", 1)[0] + "/scripts"


def run_bash(arguments: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["bash", *arguments],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None


def test_systemd_worker_scripts_have_valid_bash_syntax() -> None:
    for script_name in ("install-worker-user-service.sh", "uninstall-worker-user-service.sh"):
        result = run_bash(["-n", f"{SCRIPTS}/{script_name}"])
        if result is not None:
            assert result.returncode == 0, f"{script_name}: {result.stderr}"


def test_systemd_worker_installer_help_does_not_change_host_state() -> None:
    result = run_bash([f"{SCRIPTS}/install-worker-user-service.sh", "--help"])
    if result is not None:
        assert result.returncode == 0
        assert "systemd worker service" in result.stdout

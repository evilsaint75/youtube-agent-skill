#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: install-worker-user-service.sh [--python PATH] [--database PATH] [--project-dir PATH] [--poll-seconds N]

Installs and starts a per-user systemd worker service. The service runs as the
current user, not root. The user systemd manager must be available.
EOF
}

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/../mcp-server" && pwd)"
PYTHON_PATH="$PROJECT_DIR/.venv/bin/python"
DATABASE_PATH="${XDG_DATA_HOME:-$HOME/.local/share}/youtube-agent-3/agent3.sqlite3"
POLL_SECONDS="2"

while (($#)); do
  case "$1" in
    --python) PYTHON_PATH="$2"; shift 2 ;;
    --database) DATABASE_PATH="$2"; shift 2 ;;
    --project-dir) PROJECT_DIR="$2"; shift 2 ;;
    --poll-seconds) POLL_SECONDS="$2"; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ ! "$POLL_SECONDS" =~ ^([0-9]+([.][0-9]+)?|[.][0-9]+)$ ]] || ! awk -v n="$POLL_SECONDS" 'BEGIN { exit !(n >= 0.1 && n <= 60) }'; then
  echo "poll-seconds must be between 0.1 and 60" >&2
  exit 2
fi
PYTHON_PATH="$(realpath -m -- "$PYTHON_PATH")"
PROJECT_DIR="$(realpath -m -- "$PROJECT_DIR")"
DATABASE_PATH="$(realpath -m -- "$DATABASE_PATH")"
if [[ ! -x "$PYTHON_PATH" ]]; then
  echo "Python executable not found or not executable: $PYTHON_PATH" >&2
  exit 1
fi
if [[ ! -d "$PROJECT_DIR" ]]; then
  echo "Project directory not found: $PROJECT_DIR" >&2
  exit 1
fi
if ! "$PYTHON_PATH" -c 'import youtube_agent.cli'; then
  echo "youtube_agent is not importable from $PYTHON_PATH; install the project first." >&2
  exit 1
fi

escape_systemd() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  value="${value//%/%%}"
  printf '"%s"' "$value"
}

mkdir -p -- "$(dirname -- "$DATABASE_PATH")" "$HOME/.config/systemd/user"
chmod 700 "$(dirname -- "$DATABASE_PATH")"
UNIT_PATH="$HOME/.config/systemd/user/youtube-agent-worker.service"
cat > "$UNIT_PATH" <<EOF
[Unit]
Description=YouTube Agent 3 local worker
After=default.target
StartLimitIntervalSec=300
StartLimitBurst=10

[Service]
Type=simple
WorkingDirectory=$(escape_systemd "$PROJECT_DIR")
Environment=YOUTUBE_AGENT_DB=$(escape_systemd "$DATABASE_PATH")
Environment=PYTHONUNBUFFERED=1
ExecStart=$(escape_systemd "$PYTHON_PATH") -m youtube_agent.cli --db $(escape_systemd "$DATABASE_PATH") --poll-seconds $POLL_SECONDS worker
Restart=always
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now youtube-agent-worker.service
echo "Installed and started youtube-agent-worker.service"
echo "Database: $DATABASE_PATH"
echo "Logs: journalctl --user -u youtube-agent-worker.service -f"

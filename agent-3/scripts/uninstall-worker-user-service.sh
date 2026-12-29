#!/usr/bin/env bash
set -euo pipefail

UNIT="youtube-agent-worker.service"
if ! command -v systemctl >/dev/null 2>&1; then
  echo "systemctl is not available on this host." >&2
  exit 1
fi
systemctl --user disable --now "$UNIT" 2>/dev/null || true
rm -f -- "$HOME/.config/systemd/user/$UNIT"
systemctl --user daemon-reload
echo "Removed $UNIT. Database and project files were left untouched."

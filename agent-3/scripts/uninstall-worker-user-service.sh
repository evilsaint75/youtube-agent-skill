#!/usr/bin/env bash
set -euo pipefail

UNIT="youtube-agent-worker.service"
if ! command -v systemctl >/dev/null 2>&1; then
  echo "systemctl is not available on this host." >&2
  exit 1
fi
if systemctl --user is-active --quiet "$UNIT"; then
  if ! systemctl --user stop "$UNIT"; then
    echo "Could not stop $UNIT; unit file was left in place." >&2
    exit 1
  fi
  for _ in {1..60}; do
    if ! systemctl --user is-active --quiet "$UNIT"; then
      break
    fi
    sleep 0.5
  done
  if systemctl --user is-active --quiet "$UNIT"; then
    echo "$UNIT did not stop within 30 seconds; unit file was left in place." >&2
    exit 1
  fi
fi
systemctl --user disable "$UNIT" 2>/dev/null || true
rm -f -- "$HOME/.config/systemd/user/$UNIT"
systemctl --user daemon-reload
echo "Removed $UNIT. Database and project files were left untouched."

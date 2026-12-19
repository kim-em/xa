#!/usr/bin/env bash
# Install and (re)start the collector as a systemd user service. Idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
POLICY="${XA_POLICY:-$HOME/metacortex/xa}"
unit_dir="${XA_SYSTEMD_USER_DIR:-$HOME/.config/systemd/user}"
unit="$unit_dir/xa-daemon.service"

mkdir -p "$unit_dir"
tmp="$(mktemp "$unit_dir/.xa-daemon.service.XXXXXX")"
sed -e "s|@ROOT@|$ROOT|g" -e "s|@POLICY@|$POLICY|g" "$ROOT/systemd/xa-daemon.service" > "$tmp"
mv "$tmp" "$unit"
echo "    wrote $unit"

if [[ "${XA_SYSTEMD_NO_START:-}" == "1" ]]; then
    exit 0
fi
systemctl --user daemon-reload
systemctl --user enable xa-daemon.service
systemctl --user restart xa-daemon.service
sleep 3
if ! systemctl --user is-active --quiet xa-daemon.service; then
    echo "xa-daemon did not stay up; see $HOME/.local/state/xa/daemon.log" >&2
    exit 1
fi
if [[ "$(loginctl show-user "$USER" --property=Linger --value 2>/dev/null)" != "yes" ]]; then
    echo "warning: lingering is off for $USER, so the collector stops when you log out." >&2
    echo "         Enable it with: loginctl enable-linger $USER" >&2
fi
echo "    xa-daemon.service running"

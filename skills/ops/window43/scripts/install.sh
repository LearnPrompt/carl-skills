#!/usr/bin/env bash
# Build Window43, install its LaunchAgent and start it.
#
# Usage: bash scripts/install.sh              build + install + start
#        bash scripts/install.sh --dry-run    print what would happen, change nothing
#        bash scripts/install.sh --uninstall  stop and remove the LaunchAgent (keeps the app and config)
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
skill_dir="$(cd "$here/.." && pwd)"
label="com.learnprompt.window43"
app="$HOME/Applications/Window43.app"
binary="$app/Contents/MacOS/Window43"
log_path="$HOME/Library/Logs/window43.log"
plist="$HOME/Library/LaunchAgents/$label.plist"
domain="gui/$(id -u)"

mode="install"
case "${1:-}" in
  --dry-run) mode="dry" ;;
  --uninstall) mode="uninstall" ;;
  "") ;;
  *) echo "unknown option: $1" >&2; exit 2 ;;
esac

render_plist() {
  sed -e "s|__APP_BINARY__|$binary|g" -e "s|__LOG_PATH__|$log_path|g" \
    "$skill_dir/launchagent/$label.plist.template"
}

if [ "$mode" = "uninstall" ]; then
  launchctl bootout "$domain/$label" 2>/dev/null || true
  rm -f "$plist"
  echo "LaunchAgent removed. App left in place: $app"
  exit 0
fi

if [ "$mode" = "dry" ]; then
  echo "would build:   $app"
  echo "would write:   $plist"
  echo "--- plist ---"
  render_plist
  exit 0
fi

bash "$here/build.sh" "$HOME/Applications"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
render_plist > "$plist"
launchctl bootout "$domain/$label" 2>/dev/null || true
launchctl bootstrap "$domain" "$plist"
echo "started. Now grant Accessibility to Window43:"
echo "  System Settings > Privacy & Security > Accessibility > + > $app"

#!/usr/bin/env bash
# Build Window43.app from src/main.swift.
#
# Usage: bash scripts/build.sh [output-dir]
#        output-dir defaults to $HOME/Applications
#
# Needs the Xcode Command Line Tools (xcode-select --install) for swiftc.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
skill_dir="$(cd "$here/.." && pwd)"
out_dir="${1:-$HOME/Applications}"
app="$out_dir/Window43.app"

if ! command -v swiftc >/dev/null 2>&1; then
  echo "swiftc not found. Install the Command Line Tools first: xcode-select --install" >&2
  exit 1
fi

mkdir -p "$app/Contents/MacOS"
swiftc -O -o "$app/Contents/MacOS/Window43" "$skill_dir/src/main.swift"
cp "$skill_dir/assets/Info.plist" "$app/Contents/Info.plist"
# Ad-hoc signature, enough for a local app and for the Accessibility list.
codesign --force --sign - "$app"

echo "built: $app"

---
name: window43
description: >-
  Install and configure Window43, a small macOS hotkey tool that snaps the front
  window to a saved reference size and position (default 4:3, for screen
  recordings and tutorials). Use when the user wants a keyboard shortcut to
  resize windows to 4:3 or to a fixed recording size, says "4:3 窗口",
  "窗口快捷键", "录屏窗口尺寸", "把窗口摆回同一个位置", "Window43", or wants to
  re-capture the reference window on a new screen. macOS only. Building the app
  and writing a LaunchAgent change the user's machine, so show the plan
  (install.sh --dry-run) and get a yes before running the real install.
---

# Window43

Snap the front window to a saved reference rect with `Control+Option+3`; capture a new reference with `Control+Option+Shift+3`. macOS 13+, needs `swiftc` (Xcode Command Line Tools).

## Install

1. Confirm macOS and `swiftc` exist (`xcode-select -p`).
2. Run `bash scripts/install.sh --dry-run` from this skill folder and show the user what it will write (`~/Applications/Window43.app`, `~/Library/LaunchAgents/com.learnprompt.window43.plist`).
3. After the user agrees, run `bash scripts/install.sh`.
4. Tell the user to grant **Accessibility** to `~/Applications/Window43.app` (System Settings → Privacy & Security → Accessibility). This cannot be done by script.
5. Verify: `~/Applications/Window43.app/Contents/MacOS/Window43 --check-trust` prints `trusted=true`.

If a previous Window43 build is already running under another label or bundle id, do not overwrite or stop it without asking; two daemons would fight over the same hotkey.

## Set the reference window

Ask the user to put one window where they want it, keep it in front, and press `Control+Option+Shift+3` (a "pop" sound confirms). The config is written to `~/.config/window43/config.json`. Without a capture, Window43 fits a 4:3 window to the visible area of whichever screen the window is on.

From a terminal: `Window43 --capture --delay 3` (switch to the target window within 3 seconds), or `--capture --app <name>`. `Window43 --show` prints the effective config and screens.

## Rules

- Never edit `config.json` without telling the user what changed; `x`/`y` are relative to the screen's top-left, in points.
- Changing a hotkey in the config needs a restart: `launchctl kickstart -k gui/$(id -u)/com.learnprompt.window43`.
- Do not claim it works until the user has pressed the hotkey on a real window once; permission problems only show up then.

See [README.md](./README.md) for the full guide (Chinese + English summary).

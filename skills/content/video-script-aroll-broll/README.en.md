[中文](./README.md) · [English](./README.en.md) · [日本語](./README.ja.md)

# video-script-aroll-broll

A shoot-and-edit-ready video script workflow for code-animation demos, AI tool tutorials, and product walkthroughs. It enforces a 5-section publishing header, a 3-color A-roll / B-roll framing system, per-shot visual references and BGM/SFX cues, a 100% synced teleprompter transcript, and a zero-dependency Python 3 validator.

## Quick Install

```bash
npx skills add LearnPrompt/carl-skills --skill video-script-aroll-broll -g
```

## Single-Turn Usage

After installing, give your agent the topic, existing clips/screenshots, and target platforms in one message:

> Use `video-script-aroll-broll` to write a complete video script for "4 Ways to Eliminate Generic AI Web Templates" covering Xiaohongshu, Douyin, WeChat Channels, and Bilibili, then run the automated checker until 0 FAIL.

Or validate an existing Markdown script directly:

```bash
python3 scripts/check_standard_script.py /absolute/path/to/script.md
```

Run the built-in self-test:

```bash
python3 scripts/check_standard_script.py --self-test
```

## 6 Automated Hard Checks

| # | Check | Rule |
|---|---|---|
| 1 | 5-Section Header Order | Enforces exact order `封面 → 文案 → 标题 → tag → 脚本` (`FAIL` if missing or reordered) |
| 2 | Platform Title Limits | Xiaohongshu primary title **≤20 chars**; WeChat Channels short title **6–16 chars** |
| 3 | Clean Body Copy | Blocks any `#tag` leaked into the `文案` body section |
| 4 | Standard 3-Column Table | Enforces exact 3 columns `字幕 ｜ 画面 ｜ 备注` (timestamps belong in Notes, no 4th column) |
| 5 | A/B-Roll Colors & Audio Cues | Verifies full-screen A-roll (Yellow), 30% PiP (Blue), pure B-roll (Uncolored), plus BGM & SFX cues |
| 6 | Synced Teleprompter Script | Verifies a clean end-of-doc teleprompter transcript synced with the table's subtitle column |

## Directory Layout

```text
video-script-aroll-broll/
├── SKILL.md                         # Agent skill instructions
├── references/
│   └── template.md                  # 5-section spec, 3-color guide, BGM/SFX table & full example
├── scripts/
│   └── check_standard_script.py     # Zero-dependency Python 3 validator (with --self-test)
├── README.md
├── README.en.md
└── README.ja.md
```

## License

MIT License

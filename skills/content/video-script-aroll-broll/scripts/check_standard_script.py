#!/usr/bin/env python3
"""
check_standard_script.py — Zero-dependency automated format & completeness checker
for A-roll / B-roll five-section standard video scripts.

Checks:
  1. Five-section top structure order: 封面 → 文案 → 标题 → tag → 脚本
  2. Platform title length limits: Xiaohongshu <= 20 chars; WeChat Channels 6-16 chars
  3. Clean body copy: no #tag leaked inside 文案 section
  4. Standard 3-column script table: 字幕 | 画面 | 备注
  5. A-roll / B-roll three-color framing markers & BGM / SFX rhythm cues
  6. Synced pure teleprompter script at the end of the document

Usage:
  python3 check_standard_script.py <script.md> [--json] [--allow-single-mode]
  python3 check_standard_script.py --self-test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class CheckResult:
    rule_id: str
    status: str  # PASS | WARN | FAIL
    title: str
    detail: str
    line: int = 0


SECTION_SPECS: List[Tuple[str, str, re.Pattern[str]]] = [
    ("cover", "1. 封面", re.compile(r"^(?:\d+[.、\s]+|[一二三四五六七八九十]+[、.\s]+)?(?:封面|封面方案|封面设计)\b", re.IGNORECASE)),
    ("copy", "2. 文案", re.compile(r"^(?:\d+[.、\s]+|[一二三四五六七八九十]+[、.\s]+)?(?:文案|发布文案|正文文案|视频简介)\b", re.IGNORECASE)),
    ("title", "3. 标题", re.compile(r"^(?:\d+[.、\s]+|[一二三四五六七八九十]+[、.\s]+)?(?:标题|平台标题|标题方案)\b", re.IGNORECASE)),
    ("tag", "4. tag", re.compile(r"^(?:\d+[.、\s]+|[一二三四五六七八九十]+[、.\s]+)?(?:tag|tags|话题标签|标签)(?:\s*[（(].*[）)])?$", re.IGNORECASE)),
    ("script", "5. 脚本", re.compile(r"^(?:\d+[.、\s]+|[一二三四五六七八九十]+[、.\s]+)?(?:脚本|分镜脚本|拍摄与剪辑脚本)(?:\s*[（(].*[）)])?$", re.IGNORECASE)),
]

TELEPROMPTER_HEADING_RE = re.compile(
    r"^(?:\d+[.、\s]+|[一二三四五六七八九十]+[、.\s]+)?(?:.*(?:提词器|纯净口播|纯净连贯口播|连贯口播|口播纯稿|纯口播稿).*)$",
    re.IGNORECASE,
)

HASHTAG_RE = re.compile(r"(?<!\w)#[\u4e00-\u9fffA-Za-z0-9_+-]+")

# A-roll / B-roll three-color framing markers
AROLL_FULL_RE = re.compile(r"(标黄|黄标|黄\s*=\s*全屏|全屏真人|全屏露脸|全屏出镜|A-?roll\s*全屏|🟨|🟡)", re.IGNORECASE)
AROLL_PIP_RE = re.compile(r"(标蓝|蓝标|蓝\s*=\s*小圆窗|小圆窗|小窗出镜|30%\s*小圆窗|画中画|\bPiP\b|🟦|🔵)", re.IGNORECASE)
BROLL_PURE_RE = re.compile(r"(无底色|纯全屏|无人脸|纯配音|纯画面|纯\s*B-?roll|不露脸|⬜|⚪)", re.IGNORECASE)

# BGM & SFX cues
BGM_RE = re.compile(r"(BGM|音乐|配乐|鼓点|律动|BPM|渐弱|压低\s*\d+\s*dB)", re.IGNORECASE)
SFX_RE = re.compile(
    r"(音效|\bBoom\b|\bWhoosh\b|\bBuzz\b|\bPop\b|\bDing\b|\bClick\b|液态滑音|轻风声|破碎声|拍手原声|原声保留|空间声场)",
    re.IGNORECASE,
)

# Visual reference / embedded asset hints
VISUAL_ASSET_RE = re.compile(
    r"(!\[[^\]]*\]\([^)]+\)|\[(?:IMG|FILE):[^\]]+\]|\.(?:mp4|mov|png|jpg|jpeg|webp|svg|html)\b|参考图|构图示意)",
    re.IGNORECASE,
)

PLACEHOLDER_RE = re.compile(r"(【待填[^】]*】|\[TODO[^\]]*\]|待补充|待定占位)", re.IGNORECASE)


def strip_code_fences_keep_indices(lines: Sequence[str]) -> List[Tuple[int, str]]:
    out: List[Tuple[int, str]] = []
    in_fence = False
    for idx, raw in enumerate(lines, start=1):
        if raw.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append((idx, raw))
    return out


def parse_headings(lines: Sequence[str]) -> List[Tuple[int, int, str]]:
    """Return list of (line_no, level, cleaned_heading_text)."""
    headings: List[Tuple[int, int, str]] = []
    for line_no, raw in strip_code_fences_keep_indices(lines):
        m = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", raw.strip())
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            title = re.sub(r"[*_`]", "", title).strip()
            headings.append((line_no, level, title))
    return headings


def locate_five_sections(lines: Sequence[str]) -> Tuple[Dict[str, Tuple[int, int, str]], List[Tuple[str, int, str]]]:
    """Find the five required sections in order of appearance."""
    headings = parse_headings(lines)
    found: Dict[str, Tuple[int, int, str]] = {}
    ordered_hits: List[Tuple[str, int, str]] = []
    for line_no, level, text in headings:
        for key, _label, pattern in SECTION_SPECS:
            if key not in found and pattern.match(text):
                found[key] = (line_no, level, text)
                ordered_hits.append((key, line_no, text))
                break
    return found, ordered_hits


def slice_section(lines: Sequence[str], start_line: int, start_level: int) -> List[Tuple[int, str]]:
    """Return (line_no, raw_line) belonging to the section until next heading of <= start_level."""
    out: List[Tuple[int, str]] = []
    in_fence = False
    for idx in range(start_line, len(lines)):
        raw = lines[idx]
        line_no = idx + 1
        if raw.strip().startswith("```"):
            in_fence = not in_fence
            out.append((line_no, raw))
            continue
        if not in_fence:
            m = re.match(r"^(#{1,6})\s+", raw.strip())
            if m and len(m.group(1)) <= start_level:
                break
        out.append((line_no, raw))
    return out


def parse_markdown_tables(section_lines: Sequence[Tuple[int, str]]) -> List[Dict[str, object]]:
    """Extract markdown pipe tables with header, separator, and data rows."""
    tables: List[Dict[str, object]] = []
    i = 0
    n = len(section_lines)
    in_fence = False
    while i < n:
        line_no, raw = section_lines[i]
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        if "|" in stripped and i + 1 < n:
            next_stripped = section_lines[i + 1][1].strip()
            if re.match(r"^\|?[\s:-]+\|[\s|:-]*$", next_stripped):
                headers = split_table_row(stripped)
                rows: List[Tuple[int, List[str]]] = []
                j = i + 2
                while j < n:
                    r_no, r_raw = section_lines[j]
                    rs = r_raw.strip()
                    if not rs or "|" not in rs or rs.startswith("#"):
                        break
                    cells = split_table_row(rs)
                    if any(c.strip() for c in cells):
                        rows.append((r_no, cells))
                    j += 1
                tables.append({"line": line_no, "headers": headers, "rows": rows})
                i = j
                continue
        i += 1
    return tables


def split_table_row(row: str) -> List[str]:
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    parts: List[str] = []
    buf: List[str] = []
    escaped = False
    for ch in s:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "|":
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return parts


def clean_title_candidate(raw: str) -> str:
    """Strip label prefixes, trailing count notes, markdown formatting, and surrounding quotes."""
    text = raw.strip()
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    # If multiple lines exist inside a cell, take the primary line first.
    first_line = text.splitlines()[0].strip()
    text = first_line
    # Remove markdown bold/code wrappers
    text = re.sub(r"[*_`]", "", text).strip()
    # Remove leading labels like "主推：" / "主推标题：" / "小红书："
    text = re.sub(r"^(?:主推标题|主推|短标题|默认标题|标题)\s*[：:]\s*", "", text)
    # Remove trailing count/note parentheticals like "（19 字，...）" or "(15字)"
    text = re.sub(r"\s*[（(]\s*\d+\s*字[^）)]*[）)]\s*$", "", text)
    # Strip matching outer quotes
    if len(text) >= 2 and (
        (text[0] == "「" and text[-1] == "」")
        or (text[0] == "《" and text[-1] == "》")
        or (text[0] == '"' and text[-1] == '"')
    ):
        text = text[1:-1].strip()
    return text.strip()


def extract_platform_titles(title_lines: Sequence[Tuple[int, str]]) -> Dict[str, Tuple[int, str]]:
    """Extract primary title per platform (xiaohongshu, wechat_channels) from table or list."""
    found: Dict[str, Tuple[int, str]] = {}
    tables = parse_markdown_tables(title_lines)
    for tbl in tables:
        for r_no, cells in tbl["rows"]:  # type: ignore[index]
            if len(cells) < 2:
                continue
            plat = cells[0]
            cand = clean_title_candidate(cells[1])
            if not cand:
                continue
            if "小红书" in plat and "xiaohongshu" not in found:
                found["xiaohongshu"] = (r_no, cand)
            elif "视频号" in plat and "wechat_channels" not in found:
                found["wechat_channels"] = (r_no, cand)

    # Fallback: bullet or key-value lines
    for line_no, raw in title_lines:
        s = re.sub(r"^\s*[-*+]\s*", "", raw.strip())
        s_plain = re.sub(r"[*_`]", "", s)
        m_xhs = re.match(r"^小红书(?:（[^）]*）|\([^)]*\))?\s*[：:]\s*(.+)$", s_plain)
        if m_xhs and "xiaohongshu" not in found:
            cand = clean_title_candidate(m_xhs.group(1))
            if cand:
                found["xiaohongshu"] = (line_no, cand)
        m_wc = re.match(r"^视频号(?:短标题)?(?:（[^）]*）|\([^)]*\))?\s*[：:]\s*(.+)$", s_plain)
        if m_wc and "wechat_channels" not in found:
            cand = clean_title_candidate(m_wc.group(1))
            if cand:
                found["wechat_channels"] = (line_no, cand)

    return found


def normalize_spoken_text(text: str) -> str:
    """Normalize Chinese/English spoken text for subtitle vs teleprompter sync comparison."""
    s = text
    # Remove HTML tags & markdown links/images
    s = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", s)
    s = re.sub(r"\[(?:IMG|FILE):[^\]]+\]", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    # Remove stage directions in Chinese or ASCII parentheses like （拍手） （微顿） （切入播4K...）
    s = re.sub(r"（[^）]{1,40}）", "", s)
    s = re.sub(r"\([^)]{1,40}\)", "", s)
    # Remove color/shot prefixes if any were placed in subtitle column
    s = re.sub(r"^(?:🟨|🟦|⬜|\[标黄\]|\[标蓝\]|\[无底色\]|标黄[：:]|标蓝[：:]|无底色[：:])\s*", "", s)
    # Keep only CJK + ASCII letters + digits
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s)
    return s.lower()


def compute_sync_ratio(table_spoken: str, tele_spoken: str) -> float:
    """Compute character-multiset & bigram overlap ratio between table subtitles and teleprompter."""
    if not table_spoken or not tele_spoken:
        return 0.0
    if table_spoken == tele_spoken:
        return 1.0
    # Use 2-gram Jaccard / Dice overlap for order-sensitive robustness without external deps
    def bigrams(s: str) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        if len(s) < 2:
            counts[s] = 1
            return counts
        for idx in range(len(s) - 1):
            bg = s[idx : idx + 2]
            counts[bg] = counts.get(bg, 0) + 1
        return counts

    b1 = bigrams(table_spoken)
    b2 = bigrams(tele_spoken)
    inter = sum(min(b1[k], b2.get(k, 0)) for k in b1)
    total = sum(b1.values()) + sum(b2.values())
    return (2.0 * inter / total) if total else 0.0


def find_teleprompter_section(lines: Sequence[str], after_line: int) -> Optional[Tuple[int, str, str]]:
    """Locate teleprompter heading and extract its body text after the script table."""
    headings = parse_headings(lines)
    target_idx = -1
    for idx, (line_no, level, text) in enumerate(headings):
        if line_no > after_line and TELEPROMPTER_HEADING_RE.match(text):
            target_idx = idx
            break
    if target_idx == -1:
        # Also allow bold standalone marker line like **纯净连贯口播稿（提词器）**
        for line_no, raw in strip_code_fences_keep_indices(lines):
            if line_no <= after_line:
                continue
            plain = re.sub(r"[*_`]", "", raw.strip())
            if plain and len(plain) <= 60 and TELEPROMPTER_HEADING_RE.match(plain):
                body_lines: List[str] = []
                for idx2 in range(line_no, len(lines)):
                    r2 = lines[idx2]
                    if re.match(r"^#{1,6}\s+", r2.strip()):
                        break
                    body_lines.append(r2)
                return line_no, plain, "\n".join(body_lines).strip()
        return None

    t_line, t_level, t_title = headings[target_idx]
    sec_lines = slice_section(lines, t_line, t_level)
    body = "\n".join(raw for _, raw in sec_lines).strip()
    return t_line, t_title, body


def check_script(text: str, allow_single_mode: bool = False) -> List[CheckResult]:
    lines = text.splitlines()
    results: List[CheckResult] = []

    # 1. Five-section order check
    found, ordered_hits = locate_five_sections(lines)
    expected_keys = [spec[0] for spec in SECTION_SPECS]
    missing_labels = [label for key, label, _ in SECTION_SPECS if key not in found]
    actual_order = [key for key, _, _ in ordered_hits]

    if missing_labels:
        results.append(
            CheckResult(
                rule_id="R1_FIVE_SECTIONS",
                status="FAIL",
                title="五段顶部结构完整性",
                detail=f"缺少必填板块：{', '.join(missing_labels)}（强制顺序：封面 → 文案 → 标题 → tag → 脚本）",
                line=1,
            )
        )
    elif actual_order != expected_keys:
        actual_names = " → ".join(dict((k, l) for k, l, _ in SECTION_SPECS)[k] for k in actual_order)
        results.append(
            CheckResult(
                rule_id="R1_FIVE_SECTIONS",
                status="FAIL",
                title="五段顶部结构顺序",
                detail=f"当前顺序为「{actual_names}」，必须严格为「1. 封面 → 2. 文案 → 3. 标题 → 4. tag → 5. 脚本」",
                line=ordered_hits[0][1],
            )
        )
    else:
        results.append(
            CheckResult(
                rule_id="R1_FIVE_SECTIONS",
                status="PASS",
                title="五段顶部结构顺序",
                detail="封面 → 文案 → 标题 → tag → 脚本 五段完整且顺序正确。",
                line=found["cover"][0],
            )
        )

    # 2. Platform title length limits
    if "title" in found:
        t_line, t_level, _ = found["title"]
        title_lines = slice_section(lines, t_line, t_level)
        plat_titles = extract_platform_titles(title_lines)

        if "xiaohongshu" not in plat_titles:
            results.append(
                CheckResult(
                    rule_id="R2_XHS_TITLE",
                    status="FAIL",
                    title="小红书标题字数（≤20 字）",
                    detail="标题节未检测到小红书主推标题行。",
                    line=t_line,
                )
            )
        else:
            ln, xhs_title = plat_titles["xiaohongshu"]
            length = len(xhs_title)
            if length > 20:
                results.append(
                    CheckResult(
                        rule_id="R2_XHS_TITLE",
                        status="FAIL",
                        title="小红书标题字数（≤20 字）",
                        detail=f"小红书主推标题共 {length} 字（超上限 20 字）：「{xhs_title}」",
                        line=ln,
                    )
                )
            else:
                results.append(
                    CheckResult(
                        rule_id="R2_XHS_TITLE",
                        status="PASS",
                        title="小红书标题字数（≤20 字）",
                        detail=f"小红书主推标题 {length} 字 ≤ 20 字：「{xhs_title}」",
                        line=ln,
                    )
                )

        if "wechat_channels" not in plat_titles:
            results.append(
                CheckResult(
                    rule_id="R2_WECHAT_TITLE",
                    status="FAIL",
                    title="视频号短标题字数（6–16 字）",
                    detail="标题节未检测到视频号短标题行。",
                    line=t_line,
                )
            )
        else:
            ln, wc_title = plat_titles["wechat_channels"]
            length = len(wc_title)
            if length < 6 or length > 16:
                results.append(
                    CheckResult(
                        rule_id="R2_WECHAT_TITLE",
                        status="FAIL",
                        title="视频号短标题字数（6–16 字）",
                        detail=f"视频号短标题共 {length} 字（要求 6–16 字）：「{wc_title}」",
                        line=ln,
                    )
                )
            else:
                results.append(
                    CheckResult(
                        rule_id="R2_WECHAT_TITLE",
                        status="PASS",
                        title="视频号短标题字数（6–16 字）",
                        detail=f"视频号短标题 {length} 字（在 6–16 字范围内）：「{wc_title}」",
                        line=ln,
                    )
                )
    else:
        results.append(
            CheckResult(
                rule_id="R2_TITLES",
                status="FAIL",
                title="平台标题字数校验",
                detail="缺少「标题」节，无法校验小红书与视频号字数。",
                line=1,
            )
        )

    # 3. Clean body copy (no #tag inside 文案)
    if "copy" in found:
        c_line, c_level, _ = found["copy"]
        copy_lines = slice_section(lines, c_line, c_level)
        leaked_tags: List[Tuple[int, str]] = []
        for ln, raw in copy_lines:
            if re.match(r"^\s*#{1,6}\s+", raw) or raw.lstrip().startswith(">"):
                continue
            cleaned_raw = re.sub(r"`[^`]*`", "", raw)
            for m in HASHTAG_RE.finditer(cleaned_raw):
                leaked_tags.append((ln, m.group(0)))
        if leaked_tags:
            sample = ", ".join(f"L{ln}:{tag}" for ln, tag in leaked_tags[:6])
            results.append(
                CheckResult(
                    rule_id="R3_COPY_NO_TAG",
                    status="FAIL",
                    title="文案纯净度（严禁混入 #tag）",
                    detail=f"文案节检测到 {len(leaked_tags)} 处话题标签（应移至「tag」节）：{sample}",
                    line=leaked_tags[0][0],
                )
            )
        else:
            results.append(
                CheckResult(
                    rule_id="R3_COPY_NO_TAG",
                    status="PASS",
                    title="文案纯净度（严禁混入 #tag）",
                    detail="文案节未混入 #tag。",
                    line=c_line,
                )
            )
    else:
        results.append(
            CheckResult(
                rule_id="R3_COPY_NO_TAG",
                status="FAIL",
                title="文案纯净度（严禁混入 #tag）",
                detail="缺少「文案」节，无法校验。",
                line=1,
            )
        )

    # 4 & 5 & 6. Script table, A/B-roll markers, BGM/SFX cues, and Teleprompter sync
    if "script" not in found:
        results.append(
            CheckResult(
                rule_id="R4_THREE_COL_TABLE",
                status="FAIL",
                title="标准三列表格（字幕｜画面｜备注）",
                detail="缺少「脚本」节，无法校验分镜表格。",
                line=1,
            )
        )
        return results

    s_line, s_level, _ = found["script"]
    script_lines = slice_section(lines, s_line, s_level)
    script_tables = parse_markdown_tables(script_lines)

    main_table: Optional[Dict[str, object]] = None
    for tbl in script_tables:
        headers = tbl["headers"]  # type: ignore[index]
        if any("字幕" in h or "台词" in h or "口播" in h for h in headers) or any("画面" in h for h in headers):
            main_table = tbl
            break
    if main_table is None and script_tables:
        main_table = script_tables[0]

    if main_table is None:
        results.append(
            CheckResult(
                rule_id="R4_THREE_COL_TABLE",
                status="FAIL",
                title="标准三列表格（字幕｜画面｜备注）",
                detail="「脚本」节未检测到 Markdown 分镜表格。",
                line=s_line,
            )
        )
        return results

    headers: List[str] = main_table["headers"]  # type: ignore[assignment]
    rows: List[Tuple[int, List[str]]] = main_table["rows"]  # type: ignore[assignment]
    tbl_line: int = main_table["line"]  # type: ignore[assignment]

    col_ok = (
        len(headers) == 3
        and ("字幕" in headers[0])
        and ("画面" in headers[1])
        and ("备注" in headers[2])
    )
    if not col_ok:
        results.append(
            CheckResult(
                rule_id="R4_THREE_COL_TABLE",
                status="FAIL",
                title="标准三列表格（字幕｜画面｜备注）",
                detail=f"当前表头为 {len(headers)} 列「{' ｜ '.join(headers)}」，必须严格为 3 列「字幕 ｜ 画面 ｜ 备注」（时间码统一放备注，不加第 4 列）。",
                line=tbl_line,
            )
        )
    elif not rows:
        results.append(
            CheckResult(
                rule_id="R4_THREE_COL_TABLE",
                status="FAIL",
                title="标准三列表格（字幕｜画面｜备注）",
                detail="分镜表头正确，但表格中没有镜头行。",
                line=tbl_line,
            )
        )
    else:
        results.append(
            CheckResult(
                rule_id="R4_THREE_COL_TABLE",
                status="PASS",
                title="标准三列表格（字幕｜画面｜备注）",
                detail=f"标准 3 列表格校验通过，共 {len(rows)} 条分镜。",
                line=tbl_line,
            )
        )

    # Check 5a: A-roll / B-roll three-color framing markers
    script_text = "\n".join(raw for _, raw in script_lines)
    has_yellow = bool(AROLL_FULL_RE.search(script_text))
    has_blue = bool(AROLL_PIP_RE.search(script_text))
    has_pure = bool(BROLL_PURE_RE.search(script_text))
    matched_modes = sum([has_yellow, has_blue, has_pure])

    if matched_modes == 3 or (allow_single_mode and matched_modes >= 1):
        results.append(
            CheckResult(
                rule_id="R5_AROLL_BROLL",
                status="PASS",
                title="A-roll / B-roll 露脸三色标注",
                detail="已包含全屏露脸（标黄）、30% 小圆窗（标蓝）与纯 B-roll 无人脸（无底色）三类标注。",
                line=s_line,
            )
        )
    else:
        missing_modes = []
        if not has_yellow:
            missing_modes.append("标黄/全屏真人")
        if not has_blue:
            missing_modes.append("标蓝/30%小圆窗")
        if not has_pure:
            missing_modes.append("无底色/纯B-roll无人脸")
        results.append(
            CheckResult(
                rule_id="R5_AROLL_BROLL",
                status="FAIL",
                title="A-roll / B-roll 露脸三色标注",
                detail=f"缺少露脸三色标注维度：{', '.join(missing_modes)}（若整条片确为单一拍法，可传 --allow-single-mode）。",
                line=s_line,
            )
        )

    # Check 5b: BGM & SFX cues
    notes_text = "\n".join(cells[2] for _, cells in rows if len(cells) >= 3)
    cue_scope = notes_text if notes_text.strip() else script_text
    has_bgm = bool(BGM_RE.search(cue_scope))
    has_sfx = bool(SFX_RE.search(cue_scope))

    if has_bgm and has_sfx:
        results.append(
            CheckResult(
                rule_id="R5_BGM_SFX",
                status="PASS",
                title="BGM 与卡点音效标注",
                detail="备注列已同时包含 BGM 音乐切点与卡点音效标注。",
                line=tbl_line,
            )
        )
    else:
        missing_audio = []
        if not has_bgm:
            missing_audio.append("BGM/音乐风格切换")
        if not has_sfx:
            missing_audio.append("卡点音效（Boom/Whoosh/Buzz/Pop/Ding/Click 等）")
        results.append(
            CheckResult(
                rule_id="R5_BGM_SFX",
                status="FAIL",
                title="BGM 与卡点音效标注",
                detail=f"备注列缺少：{' 与 '.join(missing_audio)}。",
                line=tbl_line,
            )
        )

    # Bonus WARN: visual asset / reference embedding in 画面 column
    visuals_text = "\n".join(cells[1] for _, cells in rows if len(cells) >= 2)
    if not VISUAL_ASSET_RE.search(visuals_text):
        results.append(
            CheckResult(
                rule_id="R5_VISUAL_REF_HINT",
                status="WARN",
                title="画面列参考图/素材嵌入提示",
                detail="「画面」列未检测到嵌入图片/视频/SVG 构图或参考图引用，建议画面每次变化时追贴对应参考图或素材文件。",
                line=tbl_line,
            )
        )

    # Bonus WARN: placeholders
    if PLACEHOLDER_RE.search(text):
        results.append(
            CheckResult(
                rule_id="R5_PLACEHOLDER_HINT",
                status="WARN",
                title="占位符残留检查",
                detail="文档中检测到【待填】/TODO/待补充 等未定稿占位符，交稿前请核实替换。",
                line=1,
            )
        )

    # Check 6: Teleprompter section at end + sync check
    table_end_line = rows[-1][0] if rows else tbl_line
    tele = find_teleprompter_section(lines, after_line=table_end_line)
    if tele is None:
        results.append(
            CheckResult(
                rule_id="R6_TELEPROMPTER",
                status="FAIL",
                title="文末同步提词器口播稿",
                detail="分镜表格下方未找到独立「纯净提词器口播稿」小节。",
                line=table_end_line,
            )
        )
    else:
        tele_line, tele_title, tele_body = tele
        table_subtitles = "\n".join(cells[0] for _, cells in rows if len(cells) >= 1)
        norm_table = normalize_spoken_text(table_subtitles)
        norm_tele = normalize_spoken_text(tele_body)

        if not norm_tele:
            results.append(
                CheckResult(
                    rule_id="R6_TELEPROMPTER",
                    status="FAIL",
                    title="文末同步提词器口播稿",
                    detail=f"「{tele_title}」正文为空。",
                    line=tele_line,
                )
            )
        else:
            ratio = compute_sync_ratio(norm_table, norm_tele)
            # Check for leaked production tags in teleprompter
            leaked_prod = re.findall(r"(S\d{2}｜|\bBGM\b|标黄|标蓝|无底色|小圆窗)", tele_body)
            if ratio < 0.75:
                results.append(
                    CheckResult(
                        rule_id="R6_TELEPROMPTER",
                        status="FAIL",
                        title="文末同步提词器口播稿",
                        detail=f"提词器稿与分镜表「字幕」列重合度仅 {ratio:.0%}（要求 ≥75%），请同步两处口播文本。",
                        line=tele_line,
                    )
                )
            elif leaked_prod:
                results.append(
                    CheckResult(
                        rule_id="R6_TELEPROMPTER",
                        status="FAIL",
                        title="文末同步提词器口播稿",
                        detail=f"提词器稿混入制作标记（应解耦至备注）：{', '.join(sorted(set(leaked_prod)))}",
                        line=tele_line,
                    )
                )
            elif ratio < 0.92:
                results.append(
                    CheckResult(
                        rule_id="R6_TELEPROMPTER",
                        status="WARN",
                        title="文末同步提词器口播稿",
                        detail=f"提词器稿与分镜表「字幕」列重合度 {ratio:.0%}（略低于 92%，建议逐句核对保持 100% 同步）。",
                        line=tele_line,
                    )
                )
            else:
                results.append(
                    CheckResult(
                        rule_id="R6_TELEPROMPTER",
                        status="PASS",
                        title="文末同步提词器口播稿",
                        detail=f"提词器稿纯净且与表格「字幕」列高度同步（重合度 {ratio:.0%}）。",
                        line=tele_line,
                    )
                )

    return results


def format_report(path_label: str, results: Sequence[CheckResult]) -> str:
    fails = sum(1 for r in results if r.status == "FAIL")
    warns = sum(1 for r in results if r.status == "WARN")
    passes = sum(1 for r in results if r.status == "PASS")
    lines = [
        f"# 标准视频脚本机检报告：{path_label}",
        "",
        f"结果汇总：**{passes} PASS** | **{warns} WARN** | **{fails} FAIL**",
        "",
        "| 状态 | 规则 | 行号 | 说明 |",
        "|---|---|---:|---|",
    ]
    for r in results:
        detail = r.detail.replace("|", "\\|")
        lines.append(f"| `{r.status}` | {r.title} (`{r.rule_id}`) | {r.line} | {detail} |")
    return "\n".join(lines)


def build_valid_sample_script() -> str:
    return """# 4 招告别 AI 味：纯代码做出电影级互动页

## 1. 封面

| 平台 | 封面大字 / 小标 | 封面构图 |
|---|---|---|
| 小红书 | 大字：告别廉价 AI 味<br>小标：4 个关键词｜附提示词 | 3:4 竖图：上 2/3 放 3D 磨砂渲染高光帧，下 1/3 放精简提示词卡片。 |
| 抖音 | 大字：0 代码做电影级互动页<br>小标：4 招直接抄 | 首帧直接进 3D 隧道破壁亮帧（禁黑帧），居中上方压粗大字。 |

## 2. 文案

| 平台 | 发布正文 / 视频简介（不含标题与 tag） |
|---|---|
| 小红书 | 想让展示页、产品官网或汇报 PPT 告别廉价模板感？这期拆解 4 个实测管用的代码动效关键词：穿越机空间漫游、液态递镜 3D、破壁 3D 汇报页、氛围光影防塑料感，附完整可复用提示词清单。 |
| 视频号 | 不用写一行代码，靠 4 组底层视效词直接生成电影级互动网页。本片含完整演示、局部放大操作与提示词配方。 |

## 3. 标题

| 平台 | 主推标题（严格卡平台字数） | 备选标题（使用条件） |
|---|---|---|
| 小红书（≤20 字） | 主推：4招告别AI味！0代码做电影级互动页（18 字） | 0代码做3D电影级互动网页（附词）（16 字，偏工具搜索） |
| 视频号（短标题 6–16 字） | 0代码做出电影级3D互动页（13 字） | 告别AI味：4个网页视效词（12 字，偏技巧盘点） |
| 抖音 | 别再生成廉价紫蓝模板了！记住这 4 个关键词，0 代码做出电影级 3D 互动页 | — |
| B 站 | 4 招告别廉价 AI 味：0 代码做出电影级 3D 互动网页（附完整提示词与构图拆解） | — |

## 4. tag

| 平台 | 话题标签（直接复制） |
|---|---|
| 小红书 | #代码动画 #网页设计 #AI工作流 #3D动效 #提示词分享 |
| 抖音 | #代码动画 #AI网页设计 #3D互动页 #效率工具 |
| 视频号 | #代码动画 #网页设计 #AI实操 #提示词 |
| B 站 | 代码动画、网页设计、Three.js、AI工作流、前端动效 |

## 5. 脚本

> 露脸三色规则：🟨 标黄 = 全屏真人露脸拍；🟦 标蓝 = 画面铺满放大 + 右下角 30% 小圆窗；⬜ 无底色 = 不露脸纯全屏播 B-roll 成品。

| 字幕（黄=全屏｜蓝=小圆窗） | 画面 | 备注 |
|---|---|---|
| 🟨 想让你的展示页看起来像大牌发布会，而不是廉价模板，记住今天这四招。 | 1. 00:00–00:03（无底色纯全屏，开头留 30% 小圆窗过真人识别）：快切 3 个 3D 成品高光。[IMG:ref_opening_grid.jpg]<br>2. 00:03–00:06（标黄全屏真人）：切全屏真人定调，头顶弹出四招清单。[IMG:ref_presenter_list.jpg] | S01｜00:00–00:06（6s）<br>• 音乐：118 BPM 轻快电子鼓点 0 秒直入<br>• 音效：高光快切配 Boom，清单弹出配 Pop×4 |
| 🟦 第一招叫空间状态机漫游，准备四张连贯视角图，把这段核心提示词发给模型就行。 | 1. 前段（无底色纯全屏无人脸）：播一镜到底海景漫游成品。[FILE:demo_villa_tour.mp4]<br>2. 提示词处（标蓝 + 30% 小圆窗）：深色大字提示词卡片居中停留 3 秒，橙色高亮核心词。[IMG:ref_prompt_card_pip.jpg] | S02｜00:06–00:18（12s）<br>• 音乐：切静奢空间感电子律动<br>• 音效：俯冲配 Whoosh，提示词卡弹出配 Pop |
| ⬜ 最后记住一条铁律，在提示词里写死禁用圆角卡片框，改用一像素发丝线排版，塑料感立刻消失。 | 1. 纯全屏（无底色无人脸）：播 3D 材质旋转对比成品。[FILE:demo_3d_compare.mp4]<br>2. 参数放大（标蓝 + 30% 小圆窗）：右侧 1px 发丝线局部放大 2.2 倍 + 大号光标。[IMG:ref_ui_zoom_pip.jpg]<br>3. 标黄收尾：全屏真人微笑收尾。 | S03｜00:18–00:30（12s）<br>• 音乐：最后 4 秒轻快渐弱收尾<br>• 音效：强调禁用圆角配 Buzz，亮出 1px 细节配 Ding + Click |

### 纯净提词器口播稿（与上表字幕 100% 同步）

想让你的展示页看起来像大牌发布会，而不是廉价模板，记住今天这四招。

第一招叫空间状态机漫游，准备四张连贯视角图，把这段核心提示词发给模型就行。

最后记住一条铁律，在提示词里写死禁用圆角卡片框，改用一像素发丝线排版，塑料感立刻消失。
"""


def run_self_test() -> int:
    valid_md = build_valid_sample_script()

    # Case 1: Valid script must have 0 FAIL
    res_ok = check_script(valid_md)
    fails_ok = [r for r in res_ok if r.status == "FAIL"]
    assert not fails_ok, f"Expected 0 FAIL on valid sample, got: {fails_ok}"

    # Case 2: Reordered five sections -> R1_FIVE_SECTIONS FAIL
    bad_order = valid_md.replace("## 2. 文案", "## TMP_COPY").replace("## 3. 标题", "## 2. 文案").replace("## TMP_COPY", "## 3. 标题")
    # Actually swap 文案 and 标题 headings cleanly
    bad_order = re.sub(r"## 2\. 文案", "## 2. 标题", valid_md, count=1)
    bad_order = re.sub(r"## 3\. 标题", "## 3. 文案", bad_order, count=1)
    r_order = {r.rule_id: r.status for r in check_script(bad_order)}
    assert r_order.get("R1_FIVE_SECTIONS") == "FAIL", f"Expected R1 FAIL on swapped order: {r_order}"

    # Case 3: Overlong Xiaohongshu (>20) and short WeChat Channels (<6) -> R2 FAIL
    bad_titles = valid_md.replace(
        "主推：4招告别AI味！0代码做电影级互动页（18 字）",
        "主推：这是一条远远超过二十个字上限的小红书超长测试标题例子",
    ).replace(
        "0代码做出电影级3D互动页（13 字）",
        "太短了（3 字）",
    )
    r_titles = {r.rule_id: r.status for r in check_script(bad_titles)}
    assert r_titles.get("R2_XHS_TITLE") == "FAIL", f"Expected R2_XHS_TITLE FAIL: {r_titles}"
    assert r_titles.get("R2_WECHAT_TITLE") == "FAIL", f"Expected R2_WECHAT_TITLE FAIL: {r_titles}"

    # Case 4: #tag leaked in 文案 -> R3_COPY_NO_TAG FAIL
    bad_copy = valid_md.replace("附完整可复用提示词清单。", "附完整可复用提示词清单。#代码动画 #偷跑标签")
    r_copy = {r.rule_id: r.status for r in check_script(bad_copy)}
    assert r_copy.get("R3_COPY_NO_TAG") == "FAIL", f"Expected R3_COPY_NO_TAG FAIL: {r_copy}"

    # Case 5: 4-column table -> R4_THREE_COL_TABLE FAIL
    bad_table = valid_md.replace(
        "| 字幕（黄=全屏｜蓝=小圆窗） | 画面 | 备注 |",
        "| 时间 | 字幕（黄=全屏｜蓝=小圆窗） | 画面 | 备注 |",
    ).replace(
        "|---|---|---|",
        "|---|---|---|---|",
    )
    r_tbl = {r.rule_id: r.status for r in check_script(bad_table)}
    assert r_tbl.get("R4_THREE_COL_TABLE") == "FAIL", f"Expected R4_THREE_COL_TABLE FAIL: {r_tbl}"

    # Case 6: Missing A/B-roll markers and missing BGM/SFX -> R5 FAIL
    bad_markers = valid_md
    for token in [
        "黄=全屏", "蓝=小圆窗", "不露脸", "标黄", "标蓝", "无底色",
        "全屏真人", "全屏露脸", "小圆窗", "纯全屏", "无人脸", "纯 B-roll",
        "🟨", "🟦", "⬜", "音乐", "音效", "Boom", "Whoosh", "Buzz",
        "Pop", "Ding", "Click", "BPM", "渐弱",
    ]:
        bad_markers = bad_markers.replace(token, "说明")
    r_m = {r.rule_id: r.status for r in check_script(bad_markers)}
    assert r_m.get("R5_AROLL_BROLL") == "FAIL", f"Expected R5_AROLL_BROLL FAIL: {r_m}"
    assert r_m.get("R5_BGM_SFX") == "FAIL", f"Expected R5_BGM_SFX FAIL: {r_m}"

    # Case 7: Missing / desynced teleprompter -> R6_TELEPROMPTER FAIL
    no_tele = valid_md.split("### 纯净提词器口播稿")[0]
    r_no_tele = {r.rule_id: r.status for r in check_script(no_tele)}
    assert r_no_tele.get("R6_TELEPROMPTER") == "FAIL", f"Expected R6_TELEPROMPTER FAIL when missing: {r_no_tele}"

    desync_tele = valid_md.split("### 纯净提词器口播稿")[0] + "### 纯净提词器口播稿\n\n这是一段完全不一样的随口闲聊，和表格字幕毫无关系。"
    r_desync = {r.rule_id: r.status for r in check_script(desync_tele)}
    assert r_desync.get("R6_TELEPROMPTER") == "FAIL", f"Expected R6_TELEPROMPTER FAIL on desync: {r_desync}"

    # Case 8: Verify CLI file invocation via temp file
    with tempfile.TemporaryDirectory(prefix="std-script-check-") as tmp:
        sample_path = Path(tmp) / "sample.md"
        sample_path.write_text(valid_md, encoding="utf-8")
        cli_results = check_script(sample_path.read_text(encoding="utf-8"))
        assert all(r.status != "FAIL" for r in cli_results)

    print(
        "SELF-TEST PASSED: 8/8 cases verified "
        "(valid_0_fail, section_order, title_limits, copy_no_tag, 3col_table, aroll_broll_and_audio, missing_teleprompter, desync_teleprompter)"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Automated checker for five-section A-roll / B-roll standard video scripts."
    )
    parser.add_argument("path", nargs="?", help="Path to markdown video script file")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    parser.add_argument(
        "--allow-single-mode",
        action="store_true",
        help="Allow single framing mode (e.g. pure B-roll voiceover) instead of requiring all 3 color modes",
    )
    parser.add_argument("--self-test", action="store_true", help="Run built-in deterministic unit tests")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.path:
        parser.error("Please provide a script markdown file path or pass --self-test.")

    fp = Path(args.path).expanduser().resolve()
    if not fp.is_file():
        print(f"Error: file not found: {fp}", file=sys.stderr)
        return 2

    text = fp.read_text(encoding="utf-8", errors="replace")
    results = check_script(text, allow_single_mode=args.allow_single_mode)
    fails = sum(1 for r in results if r.status == "FAIL")

    if args.json:
        payload = {
            "file": str(fp),
            "pass": sum(1 for r in results if r.status == "PASS"),
            "warn": sum(1 for r in results if r.status == "WARN"),
            "fail": fails,
            "results": [asdict(r) for r in results],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(str(fp), results))

    return 1 if fails > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())

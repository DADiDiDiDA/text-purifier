# -*- coding: utf-8 -*-
"""Markdown 表格（GFM pipe table）解析与渲染。

- 解析阶段把「表头 + 分隔行 + 数据行」整体当一个 TextBlock（meta={"table": True}），
  清洗 / 排版 / OCR 修复都原样跳过，避免把表格拆散或改写列结构。
- 输出阶段：
  * TXT / 阅读版：按显示宽度（中文算 2 列）对齐成等宽文本表格；
  * HTML / EPUB：渲染为 <table>；
  * Markdown：原样保留管道表格语法。
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import List, Tuple

_SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")


def split_row(line: str) -> List[str]:
    """拆分 Markdown 表格行（支持首尾竖线可省略、\\| 转义）。"""
    s = (line or "").strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells = re.split(r"(?<!\\)\|", s)
    return [c.strip().replace("\\|", "|") for c in cells]


def is_table_separator(line: str) -> bool:
    """是否为表格分隔行：| --- | :---: | ---: |（必须含竖线，避免把 --- 水平线当表格）。"""
    s = (line or "").strip()
    if "|" not in s or "-" not in s:
        return False
    cells = split_row(s)
    if not cells:
        return False
    return all(_SEP_CELL_RE.match(c) for c in cells)


def parse_table(text: str) -> Tuple[List[List[str]], List[str]]:
    """解析表格块文本，返回 (rows, aligns)。

    rows[0] 是表头；aligns 每列取 "left" / "center" / "right"。
    行长度不齐时按表头列数补齐 / 截断，保证渲染不串列。
    """
    lines = [ln for ln in (text or "").split("\n") if ln.strip()]
    if not lines:
        return [], []
    header = split_row(lines[0])
    aligns = ["left"] * len(header)
    body_start = 1
    if len(lines) >= 2 and is_table_separator(lines[1]):
        sep_cells = split_row(lines[1])
        for i in range(min(len(header), len(sep_cells))):
            c = sep_cells[i].strip()
            if c.startswith(":") and c.endswith(":"):
                aligns[i] = "center"
            elif c.endswith(":"):
                aligns[i] = "right"
        body_start = 2
    rows = [header]
    for ln in lines[body_start:]:
        cells = split_row(ln)
        if len(cells) < len(header):
            cells = cells + [""] * (len(header) - len(cells))
        elif len(cells) > len(header):
            cells = cells[:len(header)]
        rows.append(cells)
    return rows, aligns


def display_width(s: str) -> int:
    """按终端等宽显示宽度计：全角 / 宽字符算 2 列，其余算 1 列。"""
    w = 0
    for ch in s or "":
        if unicodedata.combining(ch):
            continue
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def _pad(s: str, width: int, align: str) -> str:
    pad = max(0, width - display_width(s))
    if align == "right":
        return " " * pad + s
    if align == "center":
        left = pad // 2
        return " " * left + s + " " * (pad - left)
    return s + " " * pad


def render_text_table(text: str) -> str:
    """把表格块渲染成对齐的等宽纯文本（TXT / 阅读版使用）。"""
    rows, aligns = parse_table(text)
    if not rows:
        return ""
    ncol = len(rows[0])
    widths = [0] * ncol
    for row in rows:
        for i, c in enumerate(row):
            widths[i] = max(widths[i], display_width(c))

    def fmt(row: List[str]) -> str:
        return " | ".join(_pad(row[i], widths[i], aligns[i]) for i in range(ncol)).rstrip()

    out = [fmt(rows[0]), "-+-".join("-" * w for w in widths)]
    out.extend(fmt(r) for r in rows[1:])
    return "\n".join(out)


def render_html_table(text: str) -> str:
    """把表格块渲染成 HTML <table>（HTML / EPUB 使用）。"""
    rows, aligns = parse_table(text)
    if not rows:
        return ""
    parts = ['<table class="md-table">', "<thead><tr>"]
    for i, c in enumerate(rows[0]):
        al = aligns[i] if i < len(aligns) else "left"
        parts.append(f'<th style="text-align:{al}">{html.escape(c)}</th>')
    parts.append("</tr></thead>")
    if len(rows) > 1:
        parts.append("<tbody>")
        for row in rows[1:]:
            parts.append("<tr>")
            for i, c in enumerate(row):
                al = aligns[i] if i < len(aligns) else "left"
                parts.append(f'<td style="text-align:{al}">{html.escape(c)}</td>')
            parts.append("</tr>")
        parts.append("</tbody>")
    parts.append("</table>")
    return "".join(parts)

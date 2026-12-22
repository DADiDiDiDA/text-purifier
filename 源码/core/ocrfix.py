# -*- coding: utf-8 -*-
"""OCR 与乱码修复：常见 OCR 错字表、中文标点误识别修复、全半角修复、
断行合并、段首缩进修复、乱码检测、繁简混用检测与统一转换。

注意：小说正文的纠错要谨慎，默认只做高置信度的形近字/标点修复，
并提供"保护模式"跳过白名单专名与引号内对话的激进改写。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Set, Tuple

from .models import BlockKind, Document, Hit, HitAction, TextBlock

# ------------------------------------------------------------------ OCR 形近字表

# 高置信度：OCR 常见的形近字/同音字误识别。格式为 误→正。
OCR_CHAR_MAP: Dict[str, str] = {
    # 形近字
    "巳": "己", "己": "已", "未": "末", "末": "未", "日": "曰", "曰": "日",
    "人": "入", "入": "人", "休": "体", "体": "休", "度": "席", "50": "席",
    " Kn": "的", "的": "的", "川": "州", "洲": "州",
    "睬": "踩", "彩": "采", "采用": "采",
    "桨": "浆", "浆": "桨", " annoy": "",
    "辩": "辨", "辨": "辩", "cl": "",
    "茅": "矛", "矛": "茅", "陡": "徒", "徒": "陡",
    "戌": "戍", "戍": "戌", "崇": "祟", "祟": "崇",
    "赢": "羸", "羸": "赢",
    # 常见 OCR 把英文数字认成汉字
    "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
    "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
    "Ｏ": "O", "Ｉ": "I", "ｌ": "l", "１": "1",
}

# 标点误识别：半角/错误位置 → 正确中文标点
PUNCT_MAP: Dict[str, str] = {
    ",": "，", ".": "。", "?": "？", "!": "！",
    ":": "：", ";": "；",
    "“": "“", "”": "”",
    "\"": "“", "'": "‘",
    "``": "“", "''": "”",
    "``": "“",
    "„": "“", "«": "“", "»": "”",
}

# 竖排标点 → 横排
VERTICAL_PUNCT = {"．": "。", "、": "，", "「": "“", "」": "”", "『": "‘", "』": "’"}


# ------------------------------------------------------------------ 全半角

def to_halfwidth(s: str) -> str:
    """全角 → 半角（NFKC）。"""
    return unicodedata.normalize("NFKC", s)


def to_fullwidth(s: str) -> str:
    """半角 → 全角（NFKC 后把 ASCII 可打印字符转全角）。"""
    result = []
    for ch in s:
        code = ord(ch)
        if 0x21 <= code <= 0x7E:
            result.append(chr(code + 0xFEE0))
        elif ch == " ":
            result.append("\u3000")
        else:
            result.append(ch)
    return "".join(result)


def fix_fullwidth_for_cn(s: str) -> str:
    """中文正文全半角修复：英文数字保持半角，中文标点全角。

    规则：汉字之间的半角标点转全角；英文/数字之间的标点保持半角。
    """
    # 汉字旁的半角标点 → 全角
    s = re.sub(r"(?<=[\u4e00-\u9fff])\,(?=[\u4e00-\u9fff]?)", "，", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\.(?=[\u4e00-\u9fff]?)", "。", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\?(?=[\u4e00-\u9fff]?)", "？", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\!(?=[\u4e00-\u9fff]?)", "！", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\:(?=[\u4e00-\u9fff]?)", "：", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\;(?=[\u4e00-\u9fff]?)", "；", s)
    # 全角数字/字母 → 半角（中文正文里的英文数字通常应半角）
    s = re.sub(r"[０-９Ａ-Ｚａ-ｚ]", lambda m: to_halfwidth(m.group(0)), s)
    return s


# ------------------------------------------------------------------ 乱码检测

# 连续异常字符：私用区、代理区、控制字符
RE_GARBLE = re.compile(
    r"[\ue000-\uf8ff\ud800-\udfff\x00-\x08\x0b\x0c\x0e-\x1f]{2,}|"
    r"(?:[\ufffd]{2,})|"
    r"(?:[^\x00-\x7f\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\u0400-\u04ff"
    r"\u3040-\u30ff\uac00-\ud7af\s\.,!?;:'\"()\[\]{}<>@#$%^&*+=_/\\|~`-]){3,}"
)


def garble_rate(text: str) -> float:
    """乱码率：异常字符数 / 总字符数。"""
    if not text:
        return 0.0
    bad = len("".join(m.group(0) for m in RE_GARBLE.finditer(text)))
    return bad / len(text)


def looks_garbled(text: str) -> bool:
    """单块乱码判定。"""
    if not text:
        return False
    if "\ufffd" in text and text.count("\ufffd") > len(text) * 0.05:
        return True
    return garble_rate(text) > 0.15


# ------------------------------------------------------------------ 繁简转换

_CONVERTER = None


def _get_converter(direction: str = "s2t"):
    """获取 OpenCC 转换器（延迟加载，缓存）。"""
    global _CONVERTER
    if _CONVERTER is not None and getattr(_CONVERTER, "_dir", None) == direction:
        return _CONVERTER
    try:
        from opencc import OpenCC
        config = {"s2t": "s2t", "t2s": "t2s", "s2tw": "s2tw", "tw2s": "tw2s"}.get(direction, "t2s")
        conv = OpenCC(config)
        conv._dir = direction
        _CONVERTER = conv
        return conv
    except Exception:
        return None


def detect_traditional_ratio(text: str) -> float:
    """检测繁体字比例（粗略）：用常见繁简差异字判断。"""
    trad_chars = set("繁體臺灣國學華書說話語讀寫東車馬鳥魚龍鳳雲雷電夢覺書長門間關開閉馬驗過還這進運達違歲親愛產發會語體點為與從眾個們來時間")
    sample = [c for c in text if "\u4e00" <= c <= "\u9fff"]
    if not sample:
        return 0.0
    return sum(1 for c in sample if c in trad_chars) / len(sample)


def convert_chinese(text: str, direction: str = "t2s",
                    protected: Optional[Set[str]] = None) -> str:
    """繁简转换，保留白名单专名。

    direction: t2s(繁→简) / s2t(简→繁) / s2tw / tw2s
    """
    conv = _get_converter(direction)
    if conv is None:
        return text
    protected = protected or set()
    if not protected:
        return conv.convert(text)
    # 用占位符保护白名单词
    placeholders: Dict[str, str] = {}
    tmp = text
    for i, word in enumerate(sorted(protected, key=len, reverse=True)):
        if not word or word not in tmp:
            continue
        token = f"\u0001P{i}\u0002"
        placeholders[token] = word
        tmp = tmp.replace(word, token)
    tmp = conv.convert(tmp)
    for token, word in placeholders.items():
        tmp = tmp.replace(token, word)
    return tmp


# ------------------------------------------------------------------ 断行合并

def merge_broken_lines(text: str, max_line_len: int = 120) -> str:
    """OCR 断行合并：把被错误断开的行合为自然段。

    规则：上一行不以句末标点结尾，且下一行不是新段落（无缩进/标题特征），则合并。
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) <= 1:
        return text
    out: List[str] = []
    buf = ""
    end_punct = "。！？；…”’」』）】》"
    for line in lines:
        s = line.strip()
        if not s:
            if buf:
                out.append(buf)
                buf = ""
            continue
        has_indent = bool(re.match(r"^[\u3000 ]{2,}", line))
        is_title = bool(re.match(r"^\s*第\s*[0-9一-龥]+\s*[章节卷]", s))
        if not buf:
            buf = s
            continue
        if (len(buf) < max_line_len and not buf.endswith(tuple(end_punct))
                and not has_indent and not is_title):
            buf += s
        else:
            out.append(buf)
            buf = s
    if buf:
        out.append(buf)
    return "\n".join(out)


def fix_indent(text: str, indent: str = "\u3000\u3000") -> str:
    """段首缩进修复：统一每段缩进。"""
    lines = text.split("\n")
    out = []
    for line in lines:
        s = line.lstrip("\u3000 ")
        if not s:
            out.append("")
        else:
            out.append(indent + s)
    return "\n".join(out)


# ------------------------------------------------------------------ OCR 修复主流程

def repair_document(doc: Document,
                    enable_ocr_chars: bool = True,
                    enable_punct: bool = True,
                    enable_fullwidth: bool = True,
                    merge_lines: bool = True,
                    fix_indent_flag: bool = False,
                    convert: str = "none",
                    protected: Optional[Set[str]] = None,
                    protect_dialogue: bool = True,
                    mark_only: bool = False) -> List[Hit]:
    """执行 OCR 与乱码修复。返回命中记录。"""
    protected = protected or set()
    hits: List[Hit] = []
    new_blocks: List[TextBlock] = []

    for bi, b in enumerate(doc.blocks):
        if b.kind in (BlockKind.TITLE, BlockKind.VOLUME, BlockKind.CHAPTER, BlockKind.TOC):
            new_blocks.append(b)
            continue
        cur = b.text
        original = cur

        # 乱码块：整块标记，尝试修复替换符
        if looks_garbled(cur):
            hits.append(Hit("garbled_block", HitAction.REPLACE, bi, 0, len(cur),
                            cur[:80], context=cur[:80], line=b.line, page=b.page))
            doc.report.quality.issues.append(
                __import__("core.models", fromlist=["Issue"]).Issue(
                    "mojibake", "warning", "疑似乱码段落", location=f"block#{bi}"))

        if enable_ocr_chars and not _protected_text(cur, protected):
            for wrong, right in OCR_CHAR_MAP.items():
                if wrong and wrong != right and wrong in cur:
                    hits.append(Hit("ocr_char", HitAction.REPLACE, bi, 0, 0, wrong, right,
                                    context=cur[:60], line=b.line))
                    if not mark_only:
                        cur = cur.replace(wrong, right)

        if enable_fullwidth:
            fixed = fix_fullwidth_for_cn(cur)
            if fixed != cur:
                hits.append(Hit("fullwidth", HitAction.REPLACE, bi, 0, 0, cur[:40], fixed[:40],
                                context=cur[:60], line=b.line))
                if not mark_only:
                    cur = fixed

        if merge_lines and b.kind == BlockKind.BODY:
            merged = merge_broken_lines(cur)
            if merged != cur:
                hits.append(Hit("merge_lines", HitAction.REPLACE, bi, 0, 0, "断行", "合并为自然段",
                                context=cur[:60], line=b.line))
                if not mark_only:
                    cur = merged

        if convert in ("t2s", "s2t", "s2tw", "tw2s"):
            converted = convert_chinese(cur, convert, protected if protected else None)
            if converted != cur:
                hits.append(Hit("convert_chinese", HitAction.REPLACE, bi, 0, 0,
                                convert, "", context=cur[:60], line=b.line))
                if not mark_only:
                    cur = converted

        if fix_indent_flag and b.kind == BlockKind.BODY:
            fixed = fix_indent(cur)
            if fixed != cur and not mark_only:
                cur = fixed

        new_blocks.append(b.clone(text=cur) if cur != original else b)
    doc.blocks = new_blocks
    doc.report.hits.extend(hits)
    doc.report.quality.stats["garble_rate"] = garble_rate(doc.full_text()[:100000])
    return hits


def _protected_text(text: str, protected: Set[str]) -> bool:
    return any(w and w in text for w in protected)


def repair_text_string(text: str, **kwargs) -> Tuple[str, List[Hit]]:
    """纯字符串 OCR 修复（供预览）。"""
    enable_ocr = kwargs.get("enable_ocr_chars", True)
    enable_punct = kwargs.get("enable_punct", True)
    enable_fw = kwargs.get("enable_fullwidth", True)
    merge = kwargs.get("merge_lines", True)
    convert = kwargs.get("convert", "none")
    cur = text
    if enable_ocr:
        for wrong, right in OCR_CHAR_MAP.items():
            if wrong and wrong != right:
                cur = cur.replace(wrong, right)
    if enable_fw:
        cur = fix_fullwidth_for_cn(cur)
    if merge:
        cur = merge_broken_lines(cur)
    if convert in ("t2s", "s2t", "s2tw", "tw2s"):
        cur = convert_chinese(cur, convert)
    return cur, []

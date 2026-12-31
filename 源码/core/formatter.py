# -*- coding: utf-8 -*-
"""排版与标点规范化：换行符、空行、空格、缩进、中文标点、引号配对、
省略号、破折号、书名号、全半角、长段拆分、碎段合并、特殊排版保护。"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List

from .models import BlockKind, Document, Hit, HitAction, TextBlock

# ------------------------------------------------------------------ 配置

@dataclass
class FormatOptions:
    """排版配置。"""
    newline: str = "\n"                      # 统一换行符
    normalize_newline: bool = True           # 是否统一换行符
    indent: str = "\u3000\u3000"             # 段首缩进（两个全角空格）
    indent_enabled: bool = True
    blank_between_paras: str = "one"         # none / one / keep
    remove_extra_blanks: bool = True
    remove_extra_spaces: bool = True
    remove_tabs: bool = True
    remove_zero_width: bool = True
    normalize_punct: bool = True
    unify_quotes: bool = True
    unify_ellipsis: bool = True
    unify_dash: bool = True
    unify_book_title: bool = True
    compress_punct: bool = False             # ！！！！→！
    space_cn_en: str = "none"                # none / add / remove
    unicode_nfkc: bool = False
    long_para_split: int = 0                 # 0=不拆分，>0=按字数拆分
    short_para_merge: int = 0                # 0=不合并
    preserve_special: bool = True            # 保护诗歌/歌词/书信


# ------------------------------------------------------------------ 标点规范化

PUNCT_MAP = {
    ",": "，", ";": "；", ":": "：", "?": "？", "!": "！",
    "(": "（", ")": "）",
}

# 中文语境下的半角标点 → 全角（前后有汉字时）
def normalize_punctuation(s: str, unify_quotes: bool = True,
                          unify_ellipsis: bool = True,
                          unify_dash: bool = True,
                          compress: bool = False) -> str:
    """中文标点统一。"""
    # R-04：省略号统一先于"中文间半角标点→全角"执行。
    # 否则 "中文...省略" 的首个点会被 L56 转成 "。"，打断 "..." 连续性而残留 "。.."。
    if unify_ellipsis:
        s = re.sub(r"\.{3,}|。{2,}|…{2,}|⋅{3,}", "……", s)
        s = re.sub(r"(?:…\s*){2,}", "……", s)
    # 中文之间的半角标点
    s = re.sub(r"(?<=[\u4e00-\u9fff])\,(?=\s*[\u4e00-\u9fff]?)", "，", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\.(?=\s*[\u4e00-\u9fff]?)", "。", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\?(?=\s*[\u4e00-\u9fff]?)", "？", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\!(?=\s*[\u4e00-\u9fff]?)", "！", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\:(?=\s*[\u4e00-\u9fff]?)", "：", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\;(?=\s*[\u4e00-\u9fff]?)", "；", s)
    # 中文标点后紧跟汉字时的多余空格
    s = re.sub(r"([，。！？；：、])[ \t]+(?=[\u4e00-\u9fff“”‘’])", r"\1", s)
    # 末尾半角标点（中文句）
    if re.search(r"[\u4e00-\u9fff]", s):
        s = re.sub(r"\.{3,}$", "……", s)
    # 破折号统一
    if unify_dash:
        s = re.sub(r"(?:-{2,}|—{1,}|–{2,})", "——", s)
        s = re.sub(r"(?:——\s*){2,}", "——", s)
    # 引号统一
    if unify_quotes:
        s = s.replace("„", "“").replace("«", "“").replace("»", "”")
        s = s.replace("``", "“").replace("''", "”")
        # 中文语境下的直双引号 → 成对中文引号（交替开/闭）
        if '"' in s and re.search(r"[\u4e00-\u9fff]", s):
            out_q: List[str] = []
            open_q = True
            for ch in s:
                if ch == '"':
                    out_q.append("“" if open_q else "”")
                    open_q = not open_q
                else:
                    out_q.append(ch)
            s = "".join(out_q)
        # 配对修复：奇数个引号补一个
        if s.count("“") > s.count("”"):
            s += "”"
        elif s.count("”") > s.count("“"):
            s = "“" * (s.count("”") - s.count("“")) + s
    # 重复标点压缩
    if compress:
        s = re.sub(r"([！？?！。]){3,}", lambda m: m.group(1)[0], s)
        s = re.sub(r"，{2,}", "，", s)
        s = re.sub(r"。{2,}", "。", s)
    return s


def fix_quote_pairing(s: str) -> str:
    """引号配对检查与修复。"""
    # 简单配对：统计中文引号
    opens = s.count("“")
    closes = s.count("”")
    if opens > closes:
        s += "”" * (opens - closes)
    elif closes > opens:
        s = "“" * (closes - opens) + s
    # 单引号
    opens = s.count("‘")
    closes = s.count("’")
    if opens > closes:
        s += "’" * (opens - closes)
    return s


def normalize_book_title(s: str) -> str:
    """书名号统一：《》。仅替换成对尖括号，避免误伤数学符号。"""
    s = s.replace("⟨", "《").replace("⟩", "》")
    # 仅当成对出现时把 <...> 转为书名号
    s = re.sub(r"<([^<>]{1,40})>", r"《\1》", s)
    return s


def handle_space_cn_en(s: str, mode: str) -> str:
    """中英文之间空格规则。mode: none/keep/add/remove"""
    if mode == "add":
        s = re.sub(r"(?<=[\u4e00-\u9fff])(?=[a-zA-Z0-9])", " ", s)
        s = re.sub(r"(?<=[a-zA-Z0-9])(?=[\u4e00-\u9fff])", " ", s)
    elif mode == "remove":
        s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[a-zA-Z0-9])", "", s)
        s = re.sub(r"(?<=[a-zA-Z0-9])\s+(?=[\u4e00-\u9fff])", "", s)
    return s


# ------------------------------------------------------------------ 特殊排版识别

def is_special_layout(text: str) -> bool:
    """诗歌/歌词/短信/书信等需要保留特殊排版的文本。"""
    lines = [l for l in text.split("\n") if l.strip()]
    if len(lines) >= 3:
        # 诗歌：多行短句，长度接近
        lens = [len(l.strip()) for l in lines]
        if max(lens) <= 30 and sum(1 for l in lines if l.strip().endswith(("，", "。", "；"))) < len(lines) * 0.3:
            return True
    # 书信
    if re.search(r"^(亲爱的|尊敬的|尊敬的|致|To\s)[:：]?\s*$", text, re.I | re.M):
        return True
    if re.search(r"(此致|敬礼|祝\s|顺祝|落款)", text):
        return True
    return False


# ------------------------------------------------------------------ 段落拆分/合并

_SENT_SPLIT_RE = re.compile(r"[^。！？!?…]+(?:[。！？!?…]+[”’」』]?)?")


def split_long_paragraphs(text: str, limit: int) -> str:
    """长段拆分：在句子边界处切分为不超过 limit 字的段落。"""
    if limit <= 0:
        return text
    out: List[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line or len(line) <= limit or is_special_layout(line):
            out.append(raw_line)
            continue
        parts = [m.group(0) for m in _SENT_SPLIT_RE.finditer(line)]
        parts = [p for p in parts if p.strip()]
        if not parts:
            out.append(raw_line)
            continue
        buf = ""
        for part in parts:
            if buf and len(buf) + len(part) > limit:
                out.append(buf)
                buf = part
            else:
                buf += part
        if buf:
            out.append(buf)
    return "\n".join(out)


def merge_short_paragraphs(text: str, threshold: int) -> str:
    """碎段合并：把被错误断开的短段（上一段未以句末标点结束）合并为自然段。"""
    if threshold <= 0:
        return text
    lines = text.split("\n")
    out: List[str] = []
    buf = ""
    enders = ("。", "！", "？", "…", "”", "’", "」", "』", ".", "!", "?")
    for raw in lines:
        s = raw.strip()
        if not s:
            if buf:
                out.append(buf)
                buf = ""
            out.append("")
            continue
        if is_special_layout(s):
            if buf:
                out.append(buf)
                buf = ""
            out.append(s)
            continue
        if len(s) < threshold and (not buf or not buf.rstrip().endswith(enders)):
            buf = (buf + s) if buf else s
            if len(buf) >= threshold:
                out.append(buf)
                buf = ""
        else:
            if buf:
                out.append(buf)
                buf = ""
            out.append(s)
    if buf:
        out.append(buf)
    return "\n".join(out)


# ------------------------------------------------------------------ 文本级格式化

def format_text(text: str, opts: FormatOptions) -> str:
    """对纯文本执行排版规范化。"""
    s = text
    # 换行符统一
    if opts.normalize_newline:
        s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Unicode 规范化
    if opts.unicode_nfkc:
        s = unicodedata.normalize("NFKC", s)
    # 零宽字符
    if opts.remove_zero_width:
        s = re.sub(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", s)
    # 制表符
    if opts.remove_tabs:
        s = s.replace("\t", "")
    # 连续空格
    if opts.remove_extra_spaces:
        s = re.sub(r"[ ]{2,}", " ", s)
        s = re.sub(r"\u3000{3,}", "\u3000\u3000", s)
    # 空行压缩
    lines = s.split("\n")
    if opts.remove_extra_blanks:
        cleaned = []
        blank_run = 0
        for line in lines:
            if line.strip() == "":
                blank_run += 1
                if blank_run <= 1:
                    cleaned.append("")
            else:
                blank_run = 0
                cleaned.append(line)
        lines = cleaned
    s = "\n".join(lines)
    # 标点规范化（逐行）
    if opts.normalize_punct:
        s = "\n".join(normalize_punctuation(
            line, opts.unify_quotes, opts.unify_ellipsis, opts.unify_dash, opts.compress_punct)
            for line in s.split("\n"))
    # 书名号
    if opts.unify_book_title:
        s = "\n".join(normalize_book_title(line) for line in s.split("\n"))
    # 中英文空格
    if opts.space_cn_en != "none":
        s = "\n".join(handle_space_cn_en(line, opts.space_cn_en) for line in s.split("\n"))
    # 长段拆分 / 碎段合并
    if opts.long_para_split > 0:
        s = split_long_paragraphs(s, opts.long_para_split)
    if opts.short_para_merge > 0:
        s = merge_short_paragraphs(s, opts.short_para_merge)
    # 段首缩进
    if opts.indent_enabled:
        out = []
        for line in s.split("\n"):
            stripped = line.lstrip("\u3000 ")
            if stripped:
                out.append(opts.indent + stripped)
            else:
                out.append(line)
        s = "\n".join(out)
    # 段间空行策略
    if opts.blank_between_paras == "one":
        s = re.sub(r"\n{2,}", "\n\n", s)
    elif opts.blank_between_paras == "none":
        s = re.sub(r"\n\s*\n", "\n", s)
    return s


# ------------------------------------------------------------------ 文档级格式化

def format_document(doc: Document, opts: FormatOptions,
                    mark_only: bool = False) -> List[Hit]:
    """对整个文档执行排版规范化（保持章节结构）。"""
    hits: List[Hit] = []
    new_blocks: List[TextBlock] = []
    for bi, b in enumerate(doc.blocks):
        if b.kind in (BlockKind.TITLE, BlockKind.VOLUME, BlockKind.CHAPTER):
            # 标题不加段首缩进
            cur = b.text.strip()
        elif b.kind == BlockKind.TOC:
            cur = b.text
        elif b.kind == BlockKind.SCENE:
            cur = "　　* * *"
        elif b.meta.get("code"):
            # 代码块（Markdown 围栏）：原样保留，避免缩进/空格压缩/引号替换破坏代码
            new_blocks.append(b)
            continue
        elif b.meta.get("table"):
            # Markdown 表格：原样保留，渲染阶段再按输出格式对齐 / 转 <table>
            new_blocks.append(b)
            continue
        elif opts.preserve_special and is_special_layout(b.text):
            # 诗歌/歌词/书信等：保留原排版，不做缩进与合并
            sub_opts = FormatOptions(**{**opts.__dict__, "indent_enabled": False,
                                        "blank_between_paras": "keep",
                                        "long_para_split": 0, "short_para_merge": 0})
            cur = format_text(b.text, sub_opts)
        else:
            cur = format_text(b.text, opts)
        if cur != b.text:
            hits.append(Hit("format", HitAction.REPLACE, bi, 0, len(b.text),
                            b.text[:40], cur[:40], context=b.text[:60], line=b.line))
        if (not mark_only and b.kind == BlockKind.BODY and "\n" in cur
                and not b.meta.get("code")
                and not (opts.preserve_special and is_special_layout(b.text))):
            # 长段拆分（或其它排版产生的多行）拆成独立段落块，保证 EPUB/HTML 段落正确
            parts = [p for p in cur.split("\n") if p.strip()]
            if len(parts) > 1:
                for p in parts:
                    new_blocks.append(b.clone(text=p))
                continue
        new_blocks.append(b.clone(text=cur) if not mark_only else b)
    if not mark_only:
        doc.blocks = new_blocks
    doc.report.hits.extend(hits)
    return hits


# ------------------------------------------------------------------ 场景分隔符

SCENE_STYLES = {
    "star": "　　* * *",
    "dash": "　　———",
    "line": "　　————————",
    "blank": "",
}


def normalize_scene_separators(doc: Document, style: str = "star") -> int:
    """统一场景分隔符。"""
    target = SCENE_STYLES.get(style, SCENE_STYLES["star"])
    count = 0
    for b in doc.blocks:
        if b.kind == BlockKind.SCENE:
            b.text = target
            count += 1
    return count

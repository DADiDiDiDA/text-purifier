# -*- coding: utf-8 -*-
"""多格式解析器：txt / docx / pdf / epub / html / md / json。

设计要点：
    * 统一产出 List[TextBlock]，下游不关心来源格式。
    * 大文件流式：txt 逐行、docx 逐段、pdf 逐页、epub 逐章节，避免整本载入内存。
    * 结构识别：标题 / 正文 / 目录 / 简介 / 作者 / 分卷 / 章节的启发式判定。
    * PDF：页眉页脚页码剔除、双栏阅读顺序重排、竖排转横排、扫描件 OCR 兜底。
    * EPUB：保留章节结构、目录（nav/toc.ncx）与 Dublin Core 元数据。
"""

from __future__ import annotations

import json
import os
import re
from typing import Callable, List, Optional, Tuple

from .encoding import (decode_file, detect_encoding, iter_decoded_chunks,
                       normalize_encoding_name)
from .models import BlockKind, Document, Metadata, TextBlock
from .tables import is_table_separator

# ------------------------------------------------------------------ 结构识别正则

RE_CHAPTER = re.compile(
    r"^\s*(?:第\s*[0-9零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+\s*[章节回卷篇部集话折出幕场]"
    r"|[Cc]hapter\s+[0-9IVXLC]+"
    r"|Chapter\s*[0-9]+"
    r"|第\s*[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+\s*[章节回卷篇部集话折出幕场]"
    r"|[0-9]{1,4}\s*[、.．]\s*\S"
    r"|[0-9]{1,4}\s*[章节回卷篇部集话]"
    r"|[IVXLC]{1,8}\s*[.、]?\s*$)"
)
RE_VOLUME = re.compile(r"^\s*(?:第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[卷部篇]"
                       r"|[Vv]olume\s+[0-9IVXLC]+|[Vv]ol\.\s*[0-9]+"
                       r"|卷\s*[0-9零〇一二两三四五六七八九十百千万]+)")
RE_TOC_LINE = re.compile(r"(?:\.{3,}|…{2,}|—{2,}|- {2,})\s*[0-9]{1,4}\s*$|"
                         r"^\s*(?:目录|目\s*次|contents?|table\s+of\s+contents)\s*$", re.I)
RE_INTRO = re.compile(r"^\s*(?:内容简介|简介|内容简介：|内容提要|摘要|abstract|synopsis|description)\s*[:：]?\s*$", re.I)
RE_AUTHOR = re.compile(r"^\s*(?:作者|author|著者|撰稿)\s*[:：]\s*(.+)$", re.I)
RE_SCENE = re.compile(r"^\s*(?:\*\s*\*\s*\*|[-=～~]{3,}|[＊]{3,}|[·•]{3,})\s*$")
RE_META = re.compile(r"^\s*(?:书名|简介|内容简介|内容提要|摘要|更新时间|字数|标签|"
                     r"出版社|语言|状态|分类|类型|连载状态)\s*[:：]")
RE_BLANK = re.compile(r"^\s*$")


def classify_line(line: str, in_toc: bool = False) -> BlockKind:
    """判定单行文本的类型。"""
    s = line.strip()
    if not s:
        return BlockKind.UNKNOWN
    if RE_SCENE.match(s):
        return BlockKind.SCENE
    if RE_TOC_LINE.search(line) or in_toc and re.match(r"^\s*.{1,40}\s+[0-9]{1,4}\s*$", line):
        return BlockKind.TOC
    if RE_INTRO.match(s):
        return BlockKind.INTRO
    m = RE_AUTHOR.match(s)
    if m:
        return BlockKind.AUTHOR
    if RE_META.match(s):
        return BlockKind.META
    if RE_VOLUME.match(s) and len(s) <= 40:
        return BlockKind.VOLUME
    if RE_CHAPTER.match(s) and len(s) <= 60:
        return BlockKind.CHAPTER
    return BlockKind.BODY


def _mk(kind: BlockKind, text: str, order: int, **kw) -> TextBlock:
    return TextBlock(kind=kind, text=text, order=order, **kw)


# ------------------------------------------------------------------ TXT

def parse_txt(path: str, progress: Optional[Callable[[int, int], None]] = None) -> Tuple[List[TextBlock], str]:
    """流式解析纯文本，返回 (blocks, 编码名)。

    逐块读取并增量解码，内存占用只与块大小和单行长度相关，可处理超大文件。
    """
    blocks: List[TextBlock] = []
    in_toc = False
    toc_run = 0
    line_idx = 0
    enc_name = "UTF-8"
    buf = ""

    def handle_line(line: str):
        nonlocal in_toc, toc_run, line_idx
        line = line.rstrip("\r")
        stripped = line.strip()
        kind = classify_line(line, in_toc)
        if kind == BlockKind.TOC:
            toc_run += 1
            in_toc = toc_run >= 2
        elif stripped:
            toc_run = 0
            in_toc = False
        if kind != BlockKind.UNKNOWN:
            blocks.append(_mk(kind, line, line_idx, line=line_idx + 1))
        line_idx += 1

    for chunk, read, total, enc in iter_decoded_chunks(path):
        enc_name = normalize_encoding_name(enc)
        buf += chunk
        parts = buf.split("\n")
        buf = parts.pop()
        for line in parts:
            handle_line(line)
        if progress:
            progress(read, total)
    if buf:
        handle_line(buf)
    if progress:
        progress(1, 1)
    return blocks, enc_name


# ------------------------------------------------------------------ Markdown

def parse_md(path: str) -> Tuple[List[TextBlock], str]:
    """解析 Markdown：以 # 标题分章，保留列表/引用/代码块/表格。

    GFM 管道表格（表头 + |---| 分隔行 + 数据行）整体收成一个 meta={"table": True}
    的块，后续清洗 / 排版不改写它，输出时按目标格式渲染成对齐表格或 <table>。
    """
    enc, text = decode_file(path)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    blocks: List[TextBlock] = []
    in_code = False
    code_buf: List[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.strip().startswith("```"):
            if in_code:
                blocks.append(_mk(BlockKind.BODY, "\n".join(code_buf), i, line=i + 1,
                                  meta={"code": True}))
                code_buf = []
            in_code = not in_code
            i += 1
            continue
        if in_code:
            code_buf.append(line)
            i += 1
            continue
        # 表格：当前行含竖线且下一行是分隔行（| --- | :---: |）→ 收集连续数据行
        if "|" in line and i + 1 < n and is_table_separator(lines[i + 1]):
            tbuf = [line, lines[i + 1]]
            j = i + 2
            while j < n and lines[j].strip() and "|" in lines[j]:
                tbuf.append(lines[j])
                j += 1
            blocks.append(_mk(BlockKind.BODY, "\n".join(tbuf), i, line=i + 1,
                              meta={"table": True}))
            i = j
            continue
        m = re.match(r"^(#{1,6})\s+(.+)$", line)
        if m:
            level = len(m.group(1))
            kind = BlockKind.TITLE if level == 1 else (
                BlockKind.VOLUME if level == 2 else BlockKind.CHAPTER)
            blocks.append(_mk(kind, m.group(2).strip(), i, line=i + 1,
                              meta={"md_level": level}))
            i += 1
            continue
        if re.match(r"^\s*[-*+]\s+", line) or re.match(r"^\s*\d+\.\s+", line):
            blocks.append(_mk(BlockKind.BODY, line.strip(), i, line=i + 1,
                              meta={"list": True}))
            i += 1
            continue
        if line.strip().startswith(">"):
            blocks.append(_mk(BlockKind.NOTE, line.strip().lstrip("> "), i, line=i + 1))
            i += 1
            continue
        kind = classify_line(line)
        if kind != BlockKind.UNKNOWN:
            blocks.append(_mk(kind, line, i, line=i + 1))
        i += 1
    if in_code and code_buf:
        # 文件末尾未闭合的代码块：保留已收集的内容，避免整段丢失
        code_text = "\n".join(code_buf).rstrip("\n")
        if code_text:
            total_lines = text.count("\n") + 1
            blocks.append(_mk(BlockKind.BODY, code_text, total_lines - 1,
                              line=total_lines, meta={"code": True}))
    return blocks, normalize_encoding_name(enc)


# ------------------------------------------------------------------ HTML

def parse_html(path: str) -> Tuple[List[TextBlock], str]:
    """解析 HTML：优先 beautifulsoup，回退正则去标签。"""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        from bs4 import BeautifulSoup
        # 先按字节样本检测编码，再交给 BeautifulSoup，避免 meta 缺失时误判
        enc_guess, _ = detect_encoding(raw[:262144])
        try:
            soup = BeautifulSoup(raw, "html.parser", from_encoding=enc_guess)
        except Exception:
            soup = BeautifulSoup(raw, "html.parser")
        # 去脚本/样式/隐藏元素
        for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
            tag.decompose()
        for tag in soup.find_all(attrs={"hidden": True}):
            tag.decompose()
        title = soup.title.get_text(strip=True) if soup.title else ""
        blocks: List[TextBlock] = []
        if title:
            blocks.append(_mk(BlockKind.TITLE, title, 0))
        idx = 1
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "li", "blockquote"]):
            if tag.name == "div" and tag.find(
                    ["p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"]):
                continue  # 跳过外层容器，避免与子段落重复提取
            txt = tag.get_text(" ", strip=True)
            if not txt or len(txt) > 20000:
                continue
            name = tag.name
            if name == "h1":
                kind = BlockKind.TITLE
            elif name == "h2":
                kind = BlockKind.VOLUME
            elif name in ("h3", "h4", "h5", "h6"):
                kind = BlockKind.CHAPTER
            elif name == "blockquote":
                kind = BlockKind.NOTE
            else:
                kind = classify_line(txt)
            blocks.append(_mk(kind, txt, idx, line=idx))
            idx += 1
        return blocks, normalize_encoding_name(enc_guess)
    except ImportError:
        enc, text = detect_encoding(raw)
        text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", text)
        text = re.sub(r"(?s)<[^>]+>", "\n", text)
        blocks = []
        for i, line in enumerate(text.split("\n")):
            if line.strip():
                blocks.append(_mk(classify_line(line), line.strip(), i, line=i + 1))
        return blocks, normalize_encoding_name(enc)


# ------------------------------------------------------------------ JSON

def _walk_json(obj, out: List[str], depth: int = 0) -> None:
    """递归展开 JSON 中的字符串值。"""
    if isinstance(obj, str):
        if obj.strip():
            out.append(obj)
    elif isinstance(obj, dict):
        # 常见元数据键优先
        for k in ("title", "author", "name", "intro", "description", "summary"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                out.append(f"{k}: {v}")
        for k, v in obj.items():
            if k in ("title", "author", "name", "intro", "description", "summary"):
                continue
            _walk_json(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _walk_json(v, out, depth + 1)


def parse_json(path: str) -> Tuple[List[TextBlock], str]:
    """解析 JSON：提取全部字符串值，识别章节结构。"""
    enc, text = decode_file(path)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # 允许 BOM / 尾逗号等轻微问题
        cleaned = text.strip().lstrip("\ufeff")
        cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
        data = json.loads(cleaned)
    strings: List[str] = []
    _walk_json(data, strings)
    blocks: List[TextBlock] = []
    for i, s in enumerate(strings):
        kind = classify_line(s)
        blocks.append(_mk(kind, s, i, line=i + 1))
    return blocks, normalize_encoding_name(enc)


# ------------------------------------------------------------------ DOCX

def parse_docx(path: str) -> Tuple[List[TextBlock], str]:
    """解析 DOCX：按段落流式提取，保留标题层级与表格文本。"""
    try:
        from docx import Document as DocxDocument
    except ImportError as e:
        raise RuntimeError("缺少 python-docx，无法解析 .docx") from e
    doc = DocxDocument(path)
    blocks: List[TextBlock] = []
    idx = 0
    for p in doc.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        style_name = (p.style.name or "") if p.style else ""
        style = style_name.lower()
        if "title" in style or style_name == "Title":
            kind = BlockKind.TITLE
        elif style.startswith("heading 1") or style_name == "Heading 1":
            kind = BlockKind.VOLUME
        elif style.startswith("heading") or "标题" in style:
            kind = BlockKind.CHAPTER
        else:
            kind = classify_line(txt)
        blocks.append(_mk(kind, txt, idx, line=idx + 1))
        idx += 1
    # 表格文本
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                blocks.append(_mk(BlockKind.BODY, " | ".join(cells), idx))
                idx += 1
    return blocks, "UTF-8 (docx)"


# ------------------------------------------------------------------ EPUB

def parse_epub(path: str) -> Tuple[List[TextBlock], Metadata, List[str]]:
    """解析 EPUB：保留章节结构、阅读顺序（spine）、目录与 Dublin Core 元数据。"""
    try:
        from ebooklib import epub
        from bs4 import BeautifulSoup
    except ImportError as e:
        raise RuntimeError("缺少 ebooklib / beautifulsoup4，无法解析 .epub") from e

    book = epub.read_epub(path)
    meta = Metadata()
    # Dublin Core 元数据
    for name, key in (("DC", "title"), ("DC", "creator"), ("DC", "description"),
                      ("DC", "language"), ("DC", "date"), ("DC", "publisher")):
        vals = book.get_metadata(name, key)
        if vals:
            val, attrs = vals[0]
            if key == "title":
                meta.title = val
            elif key == "creator":
                meta.author = val
            elif key == "description":
                meta.intro = re.sub(r"<[^>]+>", "", val)
            elif key == "language":
                meta.language = val
            elif key == "date":
                meta.updated_at = val
            elif key == "publisher":
                meta.publisher = val
    for subject, _ in book.get_metadata("DC", "subject"):
        meta.tags.append(subject)

    blocks: List[TextBlock] = []
    toc_titles: List[str] = []

    # 目录（NCX / nav）
    for item in book.toc:
        if isinstance(item, tuple):
            toc_titles.append(str(item[0].title if hasattr(item[0], "title") else item[0]))
            for child in item[1]:
                toc_titles.append(str(getattr(child, "title", "")))
        else:
            toc_titles.append(str(getattr(item, "title", "")))

    # 按 spine 阅读顺序遍历文档
    order = 0
    for spine_id, _linear in book.spine:
        item = book.get_item_with_id(spine_id)
        if item is None or not isinstance(item, epub.EpubHtml):
            continue
        # 跳过导航页（目录已在前面从 book.toc 提取，避免重复）
        if isinstance(item, epub.EpubNav) or item.get_name() in ("nav.xhtml", "toc.xhtml"):
            continue
        soup = BeautifulSoup(item.get_content(), "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        for node in soup.find_all(["h1", "h2", "h3", "h4", "p", "div", "li", "blockquote"]):
            if node.name == "div" and node.find(
                    ["p", "div", "li", "blockquote", "h1", "h2", "h3", "h4"]):
                continue  # 跳过外层容器，避免与子段落重复提取
            txt = node.get_text(" ", strip=True)
            if not txt or len(txt) > 20000:
                continue
            n = node.name
            if n == "h1":
                kind = BlockKind.CHAPTER
            elif n == "h2":
                kind = BlockKind.CHAPTER
            elif n == "h3":
                kind = BlockKind.CHAPTER
            elif n == "blockquote":
                kind = BlockKind.NOTE
            else:
                kind = classify_line(txt)
            blocks.append(_mk(kind, txt, order, line=order + 1,
                              meta={"epub_file": item.get_name()}))
            order += 1
    return blocks, meta, toc_titles


# ------------------------------------------------------------------ PDF

def _is_header_footer(line: str, page_hits: dict) -> bool:
    """判定页眉页脚：纯页码 / 高频重复短行。"""
    s = line.strip()
    if not s:
        return False
    if re.fullmatch(r"[-—–\s]*\d{1,4}[-—–\s]*", s):
        return True
    if re.fullmatch(r"(?:第\s*)?\d{1,4}\s*(?:页|/|of)\s*\d{0,4}", s, re.I):
        return True
    page_hits[s] = page_hits.get(s, 0) + 1
    return False


def _vertical_to_horizontal(lines: List[str]) -> List[str]:
    """竖排转横排：把每个单字/短列拼接为横排行。

    启发式：若大量行长度为 1~2 且标点为竖排样式（．、「」），
    按列从右到左拼接。这里做保守处理，仅在明显竖排特征时触发。
    """
    if len(lines) < 4:
        return lines
    short = sum(1 for l in lines if 0 < len(l.strip()) <= 2)
    if short / len(lines) < 0.7:
        return lines
    vert_marks = sum(1 for l in lines if any(c in l for c in "「」『』．、。"))
    if vert_marks / len(lines) < 0.2:
        return lines
    # 竖排：每行是一列，阅读顺序从右到左（此处输入行顺序已是从右到左时直接拼接）
    merged: List[str] = []
    buf: List[str] = []
    for l in lines:
        s = l.strip()
        if not s:
            if buf:
                merged.append("".join(buf))
                buf = []
            continue
        buf.append(s)
        if len(buf) >= 40:
            merged.append("".join(buf))
            buf = []
    if buf:
        merged.append("".join(buf))
    return merged


def _sort_two_columns(items: List[Tuple[float, float, str]]) -> List[str]:
    """双栏排序：按 x 坐标分成两栏，先左栏从上到下，再右栏从上到下。"""
    if not items:
        return []
    xs = sorted(x for x, _y, _t in items if _t.strip())
    if len(xs) < 8:
        return [t for _x, _y, t in items]
    mid = xs[len(xs) // 2]
    left = [(y, t) for x, y, t in items if x <= mid and t.strip()]
    right = [(y, t) for x, y, t in items if x > mid and t.strip()]
    left.sort(key=lambda p: p[0])
    right.sort(key=lambda p: p[0])
    return [t for _y, t in left] + [t for _y, t in right]


def parse_pdf(path: str, use_ocr: bool = False,
              ocr_func=None,
              progress: Optional[Callable[[int, int], None]] = None) -> Tuple[List[TextBlock], bool]:
    """解析 PDF：逐页提取文本层，去页眉页脚/页码，双栏重排，竖排转横排。

    返回 (blocks, is_scanned)。扫描件在 use_ocr=True 时调用 ocr_func 提取。
    """
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise RuntimeError("缺少 pypdf，无法解析 .pdf") from e

    reader = PdfReader(path)
    total = len(reader.pages)
    blocks: List[TextBlock] = []
    page_hits: dict = {}
    scanned_pages = 0
    order = 0

    # 第一遍：统计【跨页重复】短行（用于页眉页脚判定）。
    # H-16：每页首尾窗口 [:6] + [-6:] 在短页（行数 <= 12）会重叠，
    # 同一行若被重复计数会达到阈值 2，导致单页/短页 PDF 正文被整段误删且
    # 因 meaningful >= 20 不触发 OCR 兜底而静默丢失。
    # 修复：每页窗口先 set 去重，且计数只表示"该行出现在多少个不同页面"。
    for pi, page in enumerate(reader.pages):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        page_lines = txt.split("\n")
        head_tail = {s for l in (page_lines[:6] + page_lines[-6:])
                     if (s := l.strip()) and len(s) < 60}
        for s in head_tail:
            page_hits[s] = page_hits.get(s, 0) + 1
        if progress and pi % 10 == 0:
            progress(pi, total * 2)

    # 阈值：出现在 30% 以上【不同页面】的短行才视为页眉页脚；
    # 单页文档不存在"跨页重复"，不启用页眉页脚剔除（阈值设为 total+1 不可达）。
    hf_threshold = max(2, int(total * 0.3)) if total > 1 else total + 1

    for pi, page in enumerate(reader.pages):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        lines = [l for l in txt.replace("\r", "").split("\n")]

        # 扫描件判定：文本层几乎没有内容
        meaningful = sum(len(l.strip()) for l in lines)
        if meaningful < 20:
            scanned_pages += 1
            if use_ocr and ocr_func is not None:
                try:
                    # v1.4.8：pypdf 页面对象不能直接渲染；把源路径与页索引一并传入，
                    # 由 ocr_pdf_page() 用 PyMuPDF 打开对应页渲染后再识别。
                    ocr_lines = ocr_func(page, path, pi)
                    if ocr_lines:
                        lines = ocr_lines
                except TypeError:
                    # 兼容自定义单参数 ocr_func(page)
                    try:
                        ocr_lines = ocr_func(page)
                        if ocr_lines:
                            lines = ocr_lines
                    except Exception:
                        pass
                except Exception:
                    pass

        # 竖排转换
        lines = _vertical_to_horizontal(lines)
        # 双栏排序（尝试基于文本坐标）
        try:
            items: List[Tuple[float, float, str]] = []

            def visitor(text, cm, tm, font_dict, font_size, _items=items):
                if text.strip():
                    _items.append((float(tm[4]), float(tm[5]), text))

            page.extract_text(visitor_text=visitor)
            if items:
                sorted_lines = _sort_two_columns(items)
                if len(sorted_lines) >= len(lines) * 0.5:
                    lines = sorted_lines
        except Exception:
            pass

        # 去页眉页脚
        cleaned: List[str] = []
        for line in lines:
            s = line.strip()
            if _is_header_footer(line, {}):
                continue
            if page_hits.get(s, 0) >= hf_threshold and len(s) < 60:
                continue
            cleaned.append(line)

        for line in cleaned:
            s = line.strip()
            if not s:
                continue
            kind = classify_line(s)
            blocks.append(_mk(kind, s, order, page=pi + 1, line=order + 1))
            order += 1
        if progress:
            progress(total + pi + 1, total * 2)

    is_scanned = scanned_pages > total * 0.5
    return blocks, is_scanned


# ------------------------------------------------------------------ 统一入口

SUPPORTED = {"txt", "docx", "pdf", "epub", "html", "htm", "md", "markdown", "json"}


def parse_file(path: str, use_ocr: bool = False, ocr_func=None,
               progress: Optional[Callable[[int, int], None]] = None) -> Document:
    """统一解析入口：根据扩展名分派，返回 Document。"""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError(f"不支持的格式: .{ext}")
    doc = Document()
    doc.report.source_path = path
    doc.report.source_format = ext.upper()

    if ext == "txt":
        blocks, enc = parse_txt(path, progress)
        doc.blocks = blocks
        doc.report.encoding = enc
    elif ext == "docx":
        blocks, enc = parse_docx(path)
        doc.blocks = blocks
        doc.report.encoding = enc
    elif ext == "md" or ext == "markdown":
        blocks, enc = parse_md(path)
        doc.blocks = blocks
        doc.report.encoding = enc
    elif ext in ("html", "htm"):
        blocks, enc = parse_html(path)
        doc.blocks = blocks
        doc.report.encoding = enc
    elif ext == "json":
        blocks, enc = parse_json(path)
        doc.blocks = blocks
        doc.report.encoding = enc
    elif ext == "epub":
        blocks, meta, toc = parse_epub(path)
        doc.blocks = blocks
        doc.metadata = meta
        doc.report.encoding = "UTF-8 (epub)"
        if toc:
            toc_block = _mk(BlockKind.TOC, "\n".join(toc), -1)
            doc.blocks.insert(0, toc_block)
    elif ext == "pdf":
        blocks, scanned = parse_pdf(path, use_ocr, ocr_func, progress)
        doc.blocks = blocks
        doc.report.encoding = "文本层/OCR"
        doc.is_scanned = scanned
        if scanned:
            # 扫描版 PDF 的 OCR 回退结果写进报告：识别不到文字时明确提示原因，
            # 不再静默得到一个空文档（用户可在处理报告的「问题」里看到）。
            chars = sum(len(b.text.strip()) for b in blocks)
            if chars < 20:
                if not use_ocr or ocr_func is None:
                    msg = ("检测到扫描版 PDF，但未启用 OCR，几乎没有可提取的文字；"
                           "请在设置里开启 OCR 后重新处理")
                else:
                    msg = ("检测到扫描版 PDF，但 OCR 未能识别出文字"
                           "（可能缺少 OCR 引擎 / 中文语言包，或页面过于模糊）；"
                           "已保留原文本层")
                doc.report.quality.add_issue("ocr_unavailable", "warning", msg)
            else:
                doc.report.quality.add_issue(
                    "ocr_used", "info", f"扫描版 PDF：已通过 OCR 识别出约 {chars} 字文本")

    # 提取作者信息块到元数据
    for b in doc.blocks:
        if b.kind == BlockKind.AUTHOR:
            m = RE_AUTHOR.match(b.text.strip())
            if m and not doc.metadata.author:
                doc.metadata.author = m.group(1).strip()
        if b.kind == BlockKind.TITLE and not doc.metadata.title:
            doc.metadata.title = b.text.strip()
    return doc

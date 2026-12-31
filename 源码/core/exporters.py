# -*- coding: utf-8 -*-
"""输出与报告：TXT / EPUB / HTML / Markdown / Word(.docx) / JSON；净化版/原始版/差异版；
处理报告 JSON；作者话/广告/注释单独导出；阅读版排版。"""

from __future__ import annotations

import difflib
import html
import json
import os
import shutil
from typing import Dict, List, Optional

from .models import BlockKind, Document, now_iso
from .structure import generate_toc
from . import tables

SUPPORTED_OUTPUT = {"txt", "epub", "html", "md", "json", "docx"}


# ------------------------------------------------------------------ 文档渲染

def render_clean_text(doc: Document, with_toc: bool = False,
                       reading_layout: bool = False) -> str:
    """渲染净化后的纯文本。"""
    lines: List[str] = []
    if with_toc:
        toc = generate_toc(doc)
        lines.append("目录")
        lines.extend(toc)
        lines.append("")
        lines.append("")
    if not reading_layout:
        for b in doc.blocks:
            if b.kind == BlockKind.TOC:
                # 目录块始终不直接输出；需要目录时按章节重新生成
                continue
            # Markdown 表格：TXT 输出为按显示宽度对齐的纯文本表格
            lines.append(tables.render_text_table(b.text) if b.meta.get("table") else b.text)
        return "\n".join(lines)

    # 阅读版排版：段首缩进、段间距、章节分页（\f 供阅读器分页）
    out = list(lines)
    heading_kinds = (BlockKind.TITLE, BlockKind.VOLUME, BlockKind.CHAPTER)
    for b in doc.blocks:
        if b.kind == BlockKind.TOC:
            continue
        text = (b.text or "").strip()
        if not text:
            continue
        if b.meta.get("table"):
            # 阅读版：表格对齐输出，不再加段首缩进与分页符
            out.append(tables.render_text_table(b.text))
            out.append("")
            continue
        if b.kind in heading_kinds:
            if out and out[-1] != "":
                out.append("")
            if out:
                out.append("\f")
            out.append(text)
            out.append("")
        elif b.kind == BlockKind.BODY:
            if not text.startswith("\u3000\u3000"):
                text = "\u3000\u3000" + text
            out.append(text)
            out.append("")
        else:
            out.append(text)
            out.append("")
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def render_markdown(doc: Document) -> str:
    """渲染为 Markdown。"""
    lines: List[str] = []
    if doc.metadata.title:
        lines.append(f"# {doc.metadata.title}")
        lines.append("")
    if doc.metadata.author:
        lines.append(f"> 作者：{doc.metadata.author}")
        lines.append("")
    if doc.metadata.intro:
        lines.append("## 简介")
        lines.append(doc.metadata.intro)
        lines.append("")
    for b in doc.blocks:
        if b.kind == BlockKind.TITLE or b.kind == BlockKind.TOC:
            continue
        elif b.kind == BlockKind.VOLUME:
            lines.append(f"## {b.text}")
            lines.append("")
        elif b.kind == BlockKind.CHAPTER:
            lines.append(f"### {b.text}")
            lines.append("")
        else:
            lines.append(b.text)
    return "\n".join(lines)


def render_html(doc: Document, css: str = "") -> str:
    """渲染为 HTML。"""
    title = html.escape(doc.metadata.title or "文本净化器输出")
    parts = [
        "<!DOCTYPE html>", "<html lang=\"zh-CN\">", "<head>",
        '<meta charset="utf-8">',
        f"<title>{title}</title>",
        "<style>",
        css or _default_css(),
        "</style>", "</head>", "<body>",
        '<div class="book">',
    ]
    if doc.metadata.title:
        parts.append(f'<h1 class="book-title">{title}</h1>')
    if doc.metadata.author:
        parts.append(f'<p class="author">作者：{html.escape(doc.metadata.author)}</p>')
    if doc.metadata.intro:
        parts.append(f'<div class="intro">{html.escape(doc.metadata.intro)}</div>')
    for b in doc.blocks:
        if b.meta.get("table"):
            parts.append(tables.render_html_table(b.text))
            continue
        txt = html.escape(b.text)
        if b.kind == BlockKind.TITLE or b.kind == BlockKind.TOC:
            continue
        elif b.kind == BlockKind.VOLUME:
            parts.append(f'<h2 class="volume">{txt}</h2>')
        elif b.kind == BlockKind.CHAPTER:
            parts.append(f'<h3 class="chapter">{txt}</h3>')
        elif b.kind == BlockKind.SCENE:
            parts.append('<div class="scene">* * *</div>')
        else:
            parts.append(f'<p class="body">{txt}</p>')
    parts.extend(["</div>", "</body>", "</html>"])
    return "\n".join(parts)


def _default_css() -> str:
    return """
    body { font-family: "Microsoft YaHei", serif; line-height: 1.9; max-width: 800px;
           margin: 40px auto; padding: 0 24px; color: #2a2a2a; background: #f7f8fa; }
    .book { background: #fff; padding: 40px 56px; border-radius: 14px;
            box-shadow: 0 8px 32px rgba(0,0,0,.08); }
    .book-title { text-align: center; font-size: 28px; margin-bottom: 8px; }
    .author { text-align: center; color: #888; margin-bottom: 32px; }
    .intro { background: #f4f6fa; padding: 16px 20px; border-radius: 10px; color: #555; }
    h2.volume { margin-top: 48px; font-size: 22px; border-bottom: 2px solid #5B8CFF; padding-bottom: 8px; }
    h3.chapter { margin-top: 32px; font-size: 19px; }
    p.body { text-indent: 2em; margin: 8px 0; }
    .scene { text-align: center; color: #aaa; margin: 24px 0; }
    table.md-table { border-collapse: collapse; margin: 16px 0; width: 100%; font-size: 15px; }
    table.md-table th, table.md-table td { border: 1px solid #d8dde6; padding: 6px 12px; }
    table.md-table th { background: #f1f4f9; font-weight: 600; }
    """


# ------------------------------------------------------------------ EPUB 输出

def export_epub(doc: Document, out_path: str) -> None:
    """生成 EPUB，保留目录、章节与元数据。"""
    try:
        from ebooklib import epub
    except ImportError as e:
        raise RuntimeError("缺少 ebooklib，无法输出 EPUB") from e
    book = epub.EpubBook()
    book.set_identifier(f"text-purifier-{now_iso().replace(':', '')}")
    book.set_title(doc.metadata.title or "净化文本")
    book.set_language(doc.metadata.language or "zh")
    if doc.metadata.author:
        book.add_author(doc.metadata.author)
    if doc.metadata.intro:
        # ebooklib 版本差异：优先 set_intro，回退 add_metadata
        try:
            book.set_intro(doc.metadata.intro)
        except AttributeError:
            book.add_metadata("DC", "description", doc.metadata.intro)

    def _epub_paras(blocks):
        out = []
        for b in blocks:
            if b.meta.get("table"):
                out.append(tables.render_html_table(b.text))
            else:
                out.append(f"<p>{html.escape(b.text)}</p>")
        return "".join(out)

    chapters = []
    spine = ["nav"]
    for i, ch in enumerate(doc.chapters):
        c = epub.EpubHtml(title=ch.title or f"第{i + 1}章",
                          file_name=f"chapter_{i:04d}.xhtml", lang="zh")
        paras = _epub_paras(ch.blocks)
        c.content = f"<html><body><h2>{html.escape(ch.title)}</h2>{paras}</body></html>"
        book.add_item(c)
        chapters.append(c)
        spine.append(c)
    if not chapters:
        c = epub.EpubHtml(title="正文", file_name="chapter_0000.xhtml", lang="zh")
        paras = _epub_paras(doc.blocks)
        c.content = f"<html><body>{paras}</body></html>"
        book.add_item(c)
        chapters.append(c)
        spine.append(c)

    book.toc = tuple(chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = spine
    epub.write_epub(out_path, book)


# ------------------------------------------------------------------ Word 输出

DOCX_DEFAULT_LAYOUT = {"font": "微软雅黑", "size": 12.0, "line_spacing": 1.5,
                       "indent": 0.85, "code_font": "Consolas"}


def norm_docx_layout(layout=None) -> dict:
    """Word 排版参数归一化（v1.8.7）：非法 / 缺省值回默认，数值夹到安全范围。

    font: 中西文正文字体；size: 字号 pt(8..22)；line_spacing: 行距倍数(1.0..3.0)；
    indent: 首行缩进 cm(0..2)；code_font: 代码块字体。代码字号随正文缩放。
    """
    out = dict(DOCX_DEFAULT_LAYOUT)
    if not isinstance(layout, dict):
        return out

    def _num(k, lo, hi, default):
        try:
            v = float(layout.get(k))
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, v))

    f = str(layout.get("font") or "").strip()
    if f:
        out["font"] = f
    cf = str(layout.get("code_font") or "").strip()
    if cf:
        out["code_font"] = cf
    out["size"] = _num("size", 8.0, 22.0, out["size"])
    out["line_spacing"] = _num("line_spacing", 1.0, 3.0, out["line_spacing"])
    out["indent"] = _num("indent", 0.0, 2.0, out["indent"])
    return out


def export_docx(doc: Document, out_path: str, layout=None) -> None:
    """生成 Word 文档（.docx）：保留书名 / 分卷 / 章节标题、表格与场景分隔符。

    layout（v1.8.7）：排版参数（见 norm_docx_layout）；None 用默认值。
    """
    try:
        from docx import Document as DocxDocument
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt
    except ImportError as e:
        raise RuntimeError("缺少 python-docx，无法输出 Word 文档") from e

    lay = norm_docx_layout(layout)
    code_size = max(8.0, lay["size"] - 1.5)
    out = DocxDocument()
    normal = out.styles["Normal"]
    normal.font.name = lay["font"]
    normal.font.size = Pt(lay["size"])
    try:
        normal.element.get_or_add_rPr().get_or_add_rFonts().set(
            qn("w:eastAsia"), lay["font"])
    except Exception:
        pass
    try:
        normal.paragraph_format.line_spacing = lay["line_spacing"]
        normal.paragraph_format.space_after = Pt(6)
    except Exception:
        pass

    def _font_run(run, name=None):
        name = name or lay["font"]
        try:
            run.font.name = name
            rpr = run._element.get_or_add_rPr()
            rfonts = rpr.find(qn("w:rFonts"))
            if rfonts is None:
                rfonts = OxmlElement("w:rFonts")
                rpr.append(rfonts)
            rfonts.set(qn("w:eastAsia"), name)
        except Exception:
            pass

    def _heading(text: str, level: int) -> None:
        h = out.add_heading(text or "", level=max(1, min(6, int(level))))
        for r in h.runs:
            _font_run(r)

    def _body(text: str) -> None:
        for line in (text or "").split("\n"):
            p = out.add_paragraph()
            try:
                if lay["indent"] > 0:
                    p.paragraph_format.first_line_indent = Cm(lay["indent"])
            except Exception:
                pass
            _font_run(p.add_run(line))

    def _table(text: str) -> bool:
        rows, aligns = tables.parse_table(text)
        if not rows:
            return False
        ncols = max(len(r) for r in rows)
        t = out.add_table(rows=len(rows), cols=ncols)
        try:
            t.style = "Table Grid"
        except Exception:
            pass
        amap = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                "right": WD_ALIGN_PARAGRAPH.RIGHT,
                "left": WD_ALIGN_PARAGRAPH.LEFT}
        for ri, row in enumerate(rows):
            for ci in range(ncols):
                cell = t.cell(ri, ci)
                p = cell.paragraphs[0]
                al = aligns[ci] if ci < len(aligns) else "left"
                p.alignment = amap.get(al, WD_ALIGN_PARAGRAPH.LEFT)
                run = p.add_run(row[ci] if ci < len(row) else "")
                _font_run(run)
                if ri == 0:
                    run.bold = True
        return True

    cp = out.core_properties
    if doc.metadata.title:
        cp.title = doc.metadata.title
    if doc.metadata.author:
        cp.author = doc.metadata.author
    if doc.metadata.intro:
        cp.comments = doc.metadata.intro

    if doc.metadata.title:
        h = out.add_heading(doc.metadata.title, 0)
        for r in h.runs:
            _font_run(r)
    if doc.metadata.author:
        p = out.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font_run(p.add_run("作者：" + doc.metadata.author))
    if doc.metadata.intro:
        _heading("简介", 2)
        _body(doc.metadata.intro)

    for b in doc.blocks:
        if b.kind in (BlockKind.TITLE, BlockKind.TOC):
            continue
        if b.meta.get("table") and _table(b.text):
            continue
        if b.kind == BlockKind.VOLUME:
            _heading(b.text, 1)
        elif b.kind == BlockKind.CHAPTER:
            _heading(b.text, 2)
        elif b.kind == BlockKind.SCENE:
            p = out.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _font_run(p.add_run("* * *"))
        elif b.meta.get("code"):
            p = out.add_paragraph()
            run = p.add_run(b.text)
            try:
                run.font.name = lay["code_font"]
                rpr = run._element.get_or_add_rPr()
                rfonts = rpr.find(qn("w:rFonts"))
                if rfonts is None:
                    rfonts = OxmlElement("w:rFonts")
                    rpr.append(rfonts)
                rfonts.set(qn("w:eastAsia"), lay["code_font"])
                run.font.size = Pt(code_size)
            except Exception:
                pass
        else:
            _body(b.text)
    out.save(out_path)


# ------------------------------------------------------------------ JSON 输出

def export_json(doc: Document, out_path: str) -> None:
    """输出 JSON 章节结构。"""
    data = {
        "title": doc.metadata.title,
        "author": doc.metadata.author,
        "intro": doc.metadata.intro,
        "tags": doc.metadata.tags,
        "word_count": doc.metadata.word_count,
        "language": doc.metadata.language,
        "fingerprint": doc.report.fingerprint,
        "volumes": [
            {"index": v.index, "title": v.title, "chapters": v.chapters}
            for v in doc.volumes
        ],
        "chapters": [
            {
                "index": c.index, "title": c.title, "raw_title": c.raw_title,
                "number": c.number_normalized, "word_count": c.word_count,
                "flags": c.flags,
                "paragraphs": [b.text for b in c.blocks],
            } for c in doc.chapters
        ],
        "report": doc.report.to_dict(),
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------ 差异版

def render_diff(doc: Document, original_blocks: List[str]) -> str:
    """生成原文 vs 净化后差异对比。"""
    clean_lines = [b.text for b in doc.blocks]
    diff = difflib.unified_diff(
        original_blocks, clean_lines,
        fromfile="原文", tofile="净化后", lineterm="", n=2)
    return "\n".join(diff)


# ------------------------------------------------------------------ 主导出

def export_document(doc: Document, out_dir: str, basename: str,
                    formats: Optional[List[str]] = None,
                    save_original: bool = False,
                    save_diff: bool = False,
                    original_blocks: Optional[List[str]] = None,
                    save_report: bool = True,
                    save_extracted: bool = True,
                    with_toc: bool = False,
                    reading_layout: bool = False,
                    overwrite: bool = False,
                    add_suffix: bool = True,
                    suffix: str = ".净化版",
                    source_path: str = "",
                    keep_original: bool = False,
                    docx_layout: Optional[dict] = None) -> Dict[str, str]:
    """导出全部产物，返回 {类型: 路径}。

    overwrite=True 时输出到源文件所在目录；若输出扩展名与源文件相同且未加后缀，
    将直接覆盖源文件（keep_original=True 会先备份原件）。
    keep_original=True 时会把转换前的源文件复制到「原件备份」子目录。
    """
    formats = formats or []
    outputs: Dict[str, str] = {}
    if overwrite and source_path:
        out_dir = os.path.dirname(os.path.abspath(source_path))
    # basename 可能包含相对子目录（批量处理保留目录结构），逐文件建父目录
    base = os.path.join(out_dir, basename)
    main_stem = base + (suffix if add_suffix else "")

    def _ensure(path: str) -> str:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return path

    def _p(suffix_: str) -> str:
        return _ensure(base + suffix_)

    def _main(fmt: str) -> str:
        return _ensure(main_stem + f".{fmt}")

    # 保留转换前的原件（复制到输出目录的「原件备份」子目录）
    if keep_original and source_path and os.path.exists(source_path):
        backup_dir = os.path.join(out_dir, "原件备份")
        backup_path = os.path.join(backup_dir, os.path.basename(source_path))
        if os.path.abspath(backup_path) != os.path.abspath(source_path):
            os.makedirs(backup_dir, exist_ok=True)
            shutil.copy2(source_path, backup_path)
            outputs["source_backup"] = backup_path

    clean_text = render_clean_text(doc, with_toc, reading_layout)

    for fmt in formats:
        fmt = fmt.lower()
        if fmt not in SUPPORTED_OUTPUT:
            continue
        path = _main(fmt)
        if fmt == "txt":
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(clean_text)
        elif fmt == "md":
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(render_markdown(doc))
        elif fmt == "html":
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(render_html(doc))
        elif fmt == "json":
            export_json(doc, path)
        elif fmt == "epub":
            export_epub(doc, path)
        elif fmt == "docx":
            export_docx(doc, path, docx_layout)
        outputs[fmt] = path

    # 原始版
    if save_original:
        orig_path = _p(".原始版.txt")
        with open(orig_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(original_blocks) if original_blocks else clean_text)
        outputs["original"] = orig_path

    # 差异版
    if save_diff and original_blocks is not None:
        diff_path = _p(".差异版.txt")
        with open(diff_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(render_diff(doc, original_blocks))
        outputs["diff"] = diff_path

    # 先写入主输出路径，再写报告（保证报告里的 output_path 有值）
    first_fmt = None
    for fmt in formats:
        if fmt.lower() in SUPPORTED_OUTPUT:
            first_fmt = fmt.lower()
            break
    if first_fmt:
        doc.report.output_path = outputs.get(first_fmt, "")
    elif outputs:
        doc.report.output_path = next(iter(outputs.values()))

    # 报告
    if save_report:
        report_path = _p(".处理报告.json")
        if not doc.report.output_path:
            doc.report.output_path = report_path
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(doc.report.to_dict(), f, ensure_ascii=False, indent=2)
        outputs["report"] = report_path

    # 作者话/广告/注释单独导出
    if save_extracted and doc.report.extracted:
        for key, values in doc.report.extracted.items():
            if not values:
                continue
            ext_path = _p(f".{key}.txt")
            with open(ext_path, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(values))
            outputs[key] = ext_path

    doc.report.finished_at = now_iso()
    return outputs

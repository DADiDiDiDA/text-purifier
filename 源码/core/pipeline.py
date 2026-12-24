# -*- coding: utf-8 -*-
"""处理流水线：把 解析→清洗→OCR修复→结构→排版→质检→输出 串成完整流程。

对外提供 process_file / process_text 两个主入口，供 GUI 与批量调用。
"""

from __future__ import annotations

import os
import time
from typing import Callable, Dict, List, Optional

from . import cleaner, ocrfix, quality, structure
from .exporters import export_document
from .formatter import FormatOptions, format_document, normalize_scene_separators
from .models import BlockKind, Document, TextBlock, now_iso
from .ocr_engine import ocr_pdf_page
from .parsers import parse_file
from .rules import RuleSet, compile_custom_rules

# ------------------------------------------------------------------ 选项

DEFAULT_PIPELINE_OPTIONS: Dict = {
    "template": "webnovel",
    "rule_overrides": {},
    "custom_rules": [],
    "whitelist": [],
    "blacklist": [],
    "dry_run": False,
    "output_formats": ["txt"],
    "save_original": False,
    "save_diff": False,
    "save_report": True,
    "save_extracted": True,
    "with_toc": False,
    "reading_layout": False,
    "use_ocr": True,
    "scene_style": "star",
    "output_dir": "",
}


class Pipeline:
    """处理流水线。"""

    def __init__(self, options: Optional[Dict] = None):
        self.opts = dict(DEFAULT_PIPELINE_OPTIONS)
        if options:
            self.opts.update(options)
        self.rules = RuleSet(
            self.opts["template"],
            self.opts.get("rule_overrides"),
            self.opts.get("custom_rules"),
            self.opts.get("whitelist"),
            self.opts.get("blacklist"),
        )

    def set_rules(self, rules: RuleSet) -> None:
        self.rules = rules

    def process_file(self, path: str,
                     progress: Optional[Callable[[int, int, str], None]] = None,
                     basename: Optional[str] = None) -> Document:
        """处理单个文件，返回 Document（含报告与输出路径）。"""
        started = time.time()
        report = None
        doc = None
        original_blocks: List[str] = []

        def prog(cur, total, stage=""):
            if progress:
                progress(cur, total, stage)

        # 1. 解析
        prog(0, 100, "解析中")
        try:
            ocr_func = ocr_pdf_page if self.opts.get("use_ocr") else None
            doc = parse_file(path, use_ocr=self.opts["use_ocr"], ocr_func=ocr_func,
                             progress=lambda c, t: prog(int(c / max(1, t) * 25), 100, "解析中"))
        except Exception as e:
            doc = Document()
            doc.report.source_path = path
            doc.report.errors.append(f"解析失败: {e}")

        report = doc.report
        report.template = self.opts["template"]
        report.dry_run = self.opts["dry_run"]
        report.started_at = now_iso()
        report.rules_applied = sorted(self.rules.enabled_ids())
        original_blocks = [b.text for b in doc.blocks]

        if doc.report.errors:
            return doc

        dry_run = bool(self.opts["dry_run"])
        enabled = self.rules.enabled_ids()

        # 2. 噪声剥离
        prog(25, 100, "噪声剥离")
        compiled_custom = compile_custom_rules(self.rules.custom_rules)
        need_clean = bool(enabled & {
            "url", "domain", "qq_group", "wechat", "email", "telephone",
            "pirate_watermark", "request_support", "author_words",
            "anti_piracy_notice", "html_tag", "zero_width",
            "duplicate_paragraph", "duplicate_line",
        }) or bool(compiled_custom) or bool(self.rules.blacklist)
        if need_clean:
            clean_opts = self.rules.clean_opts()
            cleaner.clean_document(
                doc, rules=cleaner.build_rules(enabled),
                whitelist=self.rules.whitelist,
                custom_rules=compiled_custom,
                blacklist=self.rules.blacklist,
                extract_notes=clean_opts.get("extract_notes", True),
                remove_duplicate_lines=self.rules.is_enabled("duplicate_line"),
                remove_duplicate_paras=self.rules.is_enabled("duplicate_paragraph"),
                mark_only=dry_run,
            )

        # 3. OCR 与乱码修复 / 繁简转换
        prog(40, 100, "OCR修复")
        ocr_opts = self.rules.ocrfix_opts()
        convert = "none"
        if self.rules.is_enabled("traditional"):
            convert = ocr_opts.get("convert", "t2s")
        ocrfix.repair_document(
            doc,
            enable_ocr_chars=self.rules.is_enabled("ocr_char"),
            enable_punct=self.rules.is_enabled("punct_ocr"),
            enable_fullwidth=self.rules.is_enabled("fullwidth"),
            merge_lines=self.rules.is_enabled("merge_lines"),
            fix_indent_flag=ocr_opts.get("fix_indent_flag", False),
            convert=convert,
            protected=self.rules.whitelist,
            protect_dialogue=ocr_opts.get("protect_dialogue", True),
            remove_garbled=self.rules.is_enabled("garble") and ocr_opts.get("remove_garbled", False),
            mark_only=dry_run,
        )

        # 3.1 语言规范化：英文大小写 / 数字格式 / 常见错别字
        case_mode = "keep"
        if self.rules.is_enabled("case"):
            case_mode = ocr_opts.get("case_mode", "")
            if not case_mode or case_mode == "keep":
                case_mode = "lower"  # 启用大小写规则但未指定策略时，统一为小写
        ocrfix.apply_language_rules(
            doc,
            case_mode=case_mode,
            fix_numbers=self.rules.is_enabled("number"),
            fix_typos=self.rules.is_enabled("grammar"),
            protected=self.rules.whitelist,
            protect_dialogue=ocr_opts.get("protect_dialogue", True),
            mark_only=dry_run,
        )

        # 4. 章节与结构
        prog(55, 100, "结构处理")
        struct_opts = self.rules.structure_opts()
        structure.repair_chapter_boundaries(doc)
        number_style = struct_opts.get("number_style", "keep") if self.rules.is_enabled("chapter_number") else "keep"
        structure.split_chapters(
            doc,
            auto_split=self.rules.is_enabled("auto_chapter"),
            normalize_titles=self.rules.is_enabled("normalize_title"),
            number_style=number_style,
        )
        structure.extract_metadata(doc)
        # 同步元数据到报告（报告持有独立 Metadata 实例）
        report.metadata = doc.metadata
        if self.rules.is_enabled("missing_chapter") or self.rules.is_enabled("chapter_words"):
            quality.add_structure_issues(doc)
        if self.rules.is_enabled("scene"):
            normalize_scene_separators(doc, self.opts["scene_style"])

        # 5. 排版规范化
        prog(70, 100, "排版规范化")
        fmt_opts = self.rules.format_opts()
        split_threshold = fmt_opts.get("long_para_split", 0) or 600
        merge_threshold = fmt_opts.get("short_para_merge", 0) or 30
        space_mode = "none"
        if self.rules.is_enabled("space_cn_en"):
            space_mode = fmt_opts.get("space_cn_en", "add")
            if not space_mode or space_mode == "none":
                space_mode = "add"
        fmt = FormatOptions(
            indent=fmt_opts.get("indent", "\u3000\u3000"),
            indent_enabled=self.rules.is_enabled("indent"),
            blank_between_paras=fmt_opts.get("blank_between_paras", "one"),
            remove_extra_blanks=self.rules.is_enabled("blank_lines"),
            remove_extra_spaces=self.rules.is_enabled("spaces"),
            remove_zero_width=self.rules.is_enabled("zero_width"),
            normalize_newline=self.rules.is_enabled("newline"),
            normalize_punct=self.rules.is_enabled("punct"),
            unify_quotes=self.rules.is_enabled("quotes"),
            unify_ellipsis=self.rules.is_enabled("ellipsis"),
            unify_dash=self.rules.is_enabled("dash"),
            unify_book_title=self.rules.is_enabled("book_title"),
            compress_punct=self.rules.is_enabled("compress_punct"),
            space_cn_en=space_mode,
            unicode_nfkc=self.rules.is_enabled("unicode_nfkc"),
            long_para_split=split_threshold if self.rules.is_enabled("split_paragraph") else 0,
            short_para_merge=merge_threshold if self.rules.is_enabled("merge_paragraph") else 0,
        )
        format_document(doc, fmt, mark_only=dry_run)
        structure.sync_chapters(doc)

        # 6. 去重与质量评估
        prog(82, 100, "质量评估")
        dedup_stats = quality.deduplicate(
            doc,
            para=self.rules.is_enabled("duplicate_paragraph"),
            chapter=self.rules.is_enabled("duplicate_chapter"),
            mark_only=dry_run,
        )
        structure.sync_chapters(doc)
        report.quality.stats.update(dedup_stats)
        quality.assess_quality(doc)
        quality.compute_fingerprint(doc)

        # 章节统计
        report.chapter_stats = {
            "chapter_count": len(doc.chapters),
            "volume_count": len(doc.volumes),
            "total_words": sum(c.word_count for c in doc.chapters),
            "abnormal_chapters": sum(1 for c in doc.chapters if c.flags),
        }

        # 7. 输出
        prog(90, 100, "输出中")
        out_dir = self.opts["output_dir"] or os.path.join(
            os.path.dirname(path), "净化输出")
        if not basename:
            basename = os.path.splitext(os.path.basename(path))[0]
        effective_toc = self.opts["with_toc"] and self.rules.is_enabled("toc")
        if dry_run:
            # 干跑：只输出报告，不写净化版/原始版/差异版
            if self.opts["save_report"]:
                export_document(
                    doc, out_dir, basename,
                    formats=[], save_report=True,
                    save_extracted=False, with_toc=False, reading_layout=False,
                )
        else:
            export_document(
                doc, out_dir, basename,
                formats=self.opts["output_formats"],
                save_original=self.opts["save_original"],
                save_diff=self.opts["save_diff"],
                original_blocks=original_blocks,
                save_report=self.opts["save_report"],
                save_extracted=self.opts["save_extracted"],
                with_toc=effective_toc,
                reading_layout=self.opts["reading_layout"],
            )

        report.duration_ms = int((time.time() - started) * 1000)
        report.finished_at = now_iso()
        prog(100, 100, "完成")
        return doc

    def process_text(self, text: str, filename: str = "文本") -> Document:
        """处理纯文本字符串（供 UI 预览/粘贴）。"""
        import tempfile
        tmp = os.path.join(tempfile.gettempdir(), f"tp_{int(time.time() * 1000)}.txt")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            opts = dict(self.opts)
            opts["output_formats"] = []
            opts["save_report"] = False
            p = Pipeline(opts)
            p.set_rules(self.rules)
            doc = p.process_file(tmp, basename=filename)
            # 临时文件会被删除，报告里用可读名称代替临时路径
            if doc.report.source_path == tmp:
                doc.report.source_path = filename
            return doc
        finally:
            try:
                os.remove(tmp)
            except Exception:
                pass


def process_file(path: str, options: Optional[Dict] = None,
                 progress=None) -> Document:
    """便捷函数。"""
    return Pipeline(options).process_file(path, progress)

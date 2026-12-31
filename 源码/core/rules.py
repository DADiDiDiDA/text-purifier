# -*- coding: utf-8 -*-
"""规则引擎：规则开关、优先级与顺序、自定义正则/词表/白名单黑名单、
场景模板（网文/出版小说/OCR扫描书/英文小说/LLM训练语料）、干跑模式。"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set

# ------------------------------------------------------------------ 规则定义

@dataclass
class RuleSpec:
    """一条可配置规则。"""
    id: str
    name: str
    category: str              # noise / ocr / structure / format / language
    enabled: bool = True
    priority: int = 100        # 数字越小越先执行
    params: Dict[str, Any] = field(default_factory=dict)


# 默认规则清单（覆盖所有清洗项，可独立开关）
DEFAULT_RULES: List[RuleSpec] = [
    # 噪声剥离
    RuleSpec("url", "去除网址", "noise", params={}),
    RuleSpec("domain", "去除域名", "noise"),
    RuleSpec("qq_group", "去除QQ群", "noise"),
    RuleSpec("wechat", "去除微信/公众号", "noise"),
    RuleSpec("email", "去除邮箱", "noise"),
    RuleSpec("telephone", "去除手机号", "noise"),
    RuleSpec("pirate_watermark", "去除盗版水印", "noise"),
    RuleSpec("request_support", "去除求收藏求月票等", "noise"),
    RuleSpec("author_words", "剥离作者有话说", "noise"),
    RuleSpec("anti_piracy_notice", "去除防盗章提示", "noise"),
    RuleSpec("price_info", "去除价格/充值行", "noise"),
    RuleSpec("html_tag", "去除HTML/脚本", "noise"),
    RuleSpec("zero_width", "去零宽字符", "noise"),
    RuleSpec("duplicate_paragraph", "段落去重", "noise"),
    RuleSpec("duplicate_line", "重复行去除", "noise"),
    RuleSpec("duplicate_chapter", "重复章检测", "noise"),
    # OCR 修复
    RuleSpec("ocr_char", "OCR形近字修复", "ocr"),
    RuleSpec("punct_ocr", "标点误识别修复", "ocr"),
    RuleSpec("fullwidth", "全半角修复", "ocr"),
    RuleSpec("merge_lines", "断行合并", "ocr"),
    RuleSpec("garble", "乱码检测", "ocr"),
    RuleSpec("traditional", "繁简转换", "ocr", enabled=False),
    # 结构
    RuleSpec("auto_chapter", "自动分章", "structure"),
    RuleSpec("normalize_title", "章节标题标准化", "structure"),
    RuleSpec("chapter_number", "编号统一", "structure"),
    RuleSpec("toc", "目录生成", "structure"),
    RuleSpec("missing_chapter", "缺章检测", "structure"),
    RuleSpec("chapter_words", "字数异常检测", "structure"),
    # 排版
    RuleSpec("newline", "换行符统一", "format"),
    RuleSpec("blank_lines", "空行处理", "format"),
    RuleSpec("spaces", "空格处理", "format"),
    RuleSpec("indent", "段首缩进", "format"),
    RuleSpec("punct", "中文标点统一", "format"),
    RuleSpec("quotes", "引号统一与配对", "format"),
    RuleSpec("ellipsis", "省略号统一", "format"),
    RuleSpec("dash", "破折号统一", "format"),
    RuleSpec("book_title", "书名号统一", "format"),
    RuleSpec("compress_punct", "重复标点压缩", "format", enabled=False),
    RuleSpec("space_cn_en", "中英文空格", "format", enabled=False),
    RuleSpec("split_paragraph", "长段拆分", "format", enabled=False),
    RuleSpec("merge_paragraph", "碎段合并", "format", enabled=False),
    RuleSpec("scene", "场景分隔符统一", "format"),
    # 语言
    RuleSpec("unicode_nfkc", "Unicode NFKC", "language", enabled=False),
    RuleSpec("case", "英文大小写", "language", enabled=False),
    RuleSpec("number", "数字格式统一", "language", enabled=False),
    RuleSpec("grammar", "语法纠错", "language", enabled=False),
]


# ------------------------------------------------------------------ 场景模板

SCENE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "webnovel": {
        "label": "网文",
        "desc": "去水印、求票、防盗章",
        "rules": {
            "url": True, "domain": True, "qq_group": True, "wechat": True,
            "email": True, "telephone": True, "pirate_watermark": True,
            "request_support": True, "author_words": True, "anti_piracy_notice": True, "price_info": True,
            "html_tag": True, "zero_width": True, "duplicate_paragraph": True,
            "duplicate_line": True, "duplicate_chapter": True,
            "ocr_char": False, "punct_ocr": False, "fullwidth": True, "merge_lines": False,
            "garble": True, "traditional": False,
            "auto_chapter": True, "normalize_title": True, "chapter_number": True,
            "toc": True, "missing_chapter": True, "chapter_words": True,
            "newline": True, "blank_lines": True, "spaces": True, "indent": True,
            "punct": True, "quotes": True, "ellipsis": True, "dash": True,
            "book_title": True, "space_cn_en": False, "split_paragraph": False,
            "merge_paragraph": False, "scene": True,
            "unicode_nfkc": False, "case": False, "number": False, "grammar": False,
        },
        "format": {"indent": "\u3000\u3000", "indent_enabled": True,
                   "blank_between_paras": "one", "normalize_punct": True,
                   "unify_quotes": True, "unify_ellipsis": True, "unify_dash": True,
                   "compress_punct": False, "space_cn_en": "none", "unicode_nfkc": False},
        "structure": {"normalize_titles": True, "number_style": "keep"},
        "clean": {"extract_notes": True, "remove_duplicate_lines": True,
                  "remove_duplicate_paras": True},
        "ocrfix": {"enable_ocr_chars": False, "enable_punct": True,
                   "enable_fullwidth": True, "merge_lines": False, "fix_indent_flag": False,
                   "convert": "none", "protect_dialogue": True,
                   "remove_garbled": False, "case_mode": "keep"},
    },
    "published": {
        "label": "出版小说",
        "desc": "温和清洗，保留排版专名",
        "rules": {
            "url": True, "domain": True, "qq_group": True, "wechat": True,
            "email": True, "telephone": True, "pirate_watermark": False,
            "request_support": False, "author_words": False, "anti_piracy_notice": False, "price_info": True,
            "html_tag": True, "zero_width": True, "duplicate_paragraph": True,
            "duplicate_line": True, "duplicate_chapter": True,
            "ocr_char": False, "punct_ocr": False, "fullwidth": True, "merge_lines": False,
            "garble": True, "traditional": True,
            "auto_chapter": True, "normalize_title": True, "chapter_number": True,
            "toc": True, "missing_chapter": True, "chapter_words": True,
            "newline": True, "blank_lines": True, "spaces": True, "indent": True,
            "punct": True, "quotes": True, "ellipsis": True, "dash": True,
            "book_title": True, "space_cn_en": False, "split_paragraph": False,
            "merge_paragraph": False, "scene": True,
            "unicode_nfkc": False, "case": False, "number": True, "grammar": False,
        },
        "format": {"indent": "\u3000\u3000", "indent_enabled": True,
                   "blank_between_paras": "one", "normalize_punct": True,
                   "unify_quotes": True, "unify_ellipsis": True, "unify_dash": True,
                   "compress_punct": False, "space_cn_en": "none", "unicode_nfkc": False},
        "structure": {"normalize_titles": True, "number_style": "chinese"},
        "clean": {"extract_notes": True, "remove_duplicate_lines": True,
                  "remove_duplicate_paras": True},
        "ocrfix": {"enable_ocr_chars": False, "enable_punct": True,
                   "enable_fullwidth": True, "merge_lines": False, "fix_indent_flag": False,
                   "convert": "t2s", "protect_dialogue": True,
                   "remove_garbled": False, "case_mode": "keep"},
    },
    "ocr_book": {
        "label": "OCR扫描书",
        "desc": "断行合并、形近字、标点修复",
        "rules": {
            "url": True, "domain": True, "qq_group": True, "wechat": True,
            "email": True, "telephone": True, "pirate_watermark": True,
            "request_support": True, "author_words": True, "anti_piracy_notice": True, "price_info": True,
            "html_tag": True, "zero_width": True, "duplicate_paragraph": True,
            "duplicate_line": True, "duplicate_chapter": True,
            "ocr_char": True, "punct_ocr": True, "fullwidth": True, "merge_lines": True,
            "garble": True, "traditional": True,
            "auto_chapter": True, "normalize_title": True, "chapter_number": True,
            "toc": True, "missing_chapter": True, "chapter_words": True,
            "newline": True, "blank_lines": True, "spaces": True, "indent": True,
            "punct": True, "quotes": True, "ellipsis": True, "dash": True,
            "book_title": True, "space_cn_en": False, "split_paragraph": False,
            "merge_paragraph": True, "scene": True,
            "unicode_nfkc": False, "case": False, "number": False, "grammar": False,
        },
        "format": {"indent": "\u3000\u3000", "indent_enabled": True,
                   "blank_between_paras": "one", "normalize_punct": True,
                   "unify_quotes": True, "unify_ellipsis": True, "unify_dash": True,
                   "compress_punct": False, "space_cn_en": "none", "unicode_nfkc": False},
        "structure": {"normalize_titles": True, "number_style": "arabic"},
        "clean": {"extract_notes": True, "remove_duplicate_lines": True,
                  "remove_duplicate_paras": True},
        "ocrfix": {"enable_ocr_chars": True, "enable_punct": True,
                   "enable_fullwidth": True, "merge_lines": True, "fix_indent_flag": True,
                   "convert": "t2s", "protect_dialogue": True,
                   "remove_garbled": True, "case_mode": "keep"},
    },
    "english": {
        "label": "英文小说",
        "desc": "保留大小写，清理广告",
        "rules": {
            "url": True, "domain": True, "qq_group": False, "wechat": False,
            "email": True, "telephone": False, "pirate_watermark": True,
            "request_support": True, "author_words": True, "anti_piracy_notice": False, "price_info": True,
            "html_tag": True, "zero_width": True, "duplicate_paragraph": True,
            "duplicate_line": True, "duplicate_chapter": True,
            "ocr_char": False, "punct_ocr": False, "fullwidth": False, "merge_lines": False,
            "garble": True, "traditional": False,
            "auto_chapter": True, "normalize_title": False, "chapter_number": True,
            "toc": True, "missing_chapter": True, "chapter_words": True,
            "newline": True, "blank_lines": True, "spaces": True, "indent": False,
            "punct": False, "quotes": False, "ellipsis": False, "dash": False,
            "book_title": False, "space_cn_en": False, "split_paragraph": False,
            "merge_paragraph": False, "scene": True,
            "unicode_nfkc": False, "case": False, "number": False, "grammar": False,
        },
        "format": {"indent": "", "indent_enabled": False,
                   "blank_between_paras": "one", "normalize_punct": False,
                   "unify_quotes": False, "unify_ellipsis": False, "unify_dash": False,
                   "compress_punct": False, "space_cn_en": "none", "unicode_nfkc": False},
        "structure": {"normalize_titles": False, "number_style": "keep"},
        "clean": {"extract_notes": True, "remove_duplicate_lines": True,
                  "remove_duplicate_paras": True},
        "ocrfix": {"enable_ocr_chars": False, "enable_punct": False,
                   "enable_fullwidth": False, "merge_lines": False, "fix_indent_flag": False,
                   "convert": "none", "protect_dialogue": True,
                   "remove_garbled": False, "case_mode": "keep"},
    },
    "llm_corpus": {
        "label": "LLM训练语料",
        "desc": "深度去噪去重，输出纯文本",
        "rules": {
            "url": True, "domain": True, "qq_group": True, "wechat": True,
            "email": True, "telephone": True, "pirate_watermark": True,
            "request_support": True, "author_words": True, "anti_piracy_notice": True, "price_info": True,
            "html_tag": True, "zero_width": True, "duplicate_paragraph": True,
            "duplicate_line": True, "duplicate_chapter": True,
            "ocr_char": True, "punct_ocr": True, "fullwidth": True, "merge_lines": True,
            "garble": True, "traditional": True,
            "auto_chapter": True, "normalize_title": True, "chapter_number": True,
            "toc": False, "missing_chapter": True, "chapter_words": True,
            "newline": True, "blank_lines": True, "spaces": True, "indent": False,
            "punct": True, "quotes": True, "ellipsis": True, "dash": True,
            "book_title": True, "space_cn_en": False, "split_paragraph": True,
            "merge_paragraph": True, "scene": False,
            "unicode_nfkc": True, "case": False, "number": True, "grammar": False,
        },
        "format": {"indent": "", "indent_enabled": False,
                   "blank_between_paras": "none", "normalize_punct": True,
                   "unify_quotes": True, "unify_ellipsis": True, "unify_dash": True,
                   "compress_punct": False, "space_cn_en": "none", "unicode_nfkc": True},
        "structure": {"normalize_titles": True, "number_style": "arabic"},
        "clean": {"extract_notes": False, "remove_duplicate_lines": True,
                  "remove_duplicate_paras": True},
        "ocrfix": {"enable_ocr_chars": True, "enable_punct": True,
                   "enable_fullwidth": True, "merge_lines": True, "fix_indent_flag": False,
                   "convert": "t2s", "protect_dialogue": False,
                   "remove_garbled": True, "case_mode": "keep"},
    },
    "general": {
        "label": "通用文本",
        "desc": "去广告去重，统一排版",
        "rules": {
            "url": True, "domain": True, "qq_group": True, "wechat": True,
            "email": True, "telephone": True, "pirate_watermark": True,
            "request_support": True, "author_words": True, "anti_piracy_notice": True, "price_info": True,
            "html_tag": True, "zero_width": True, "duplicate_paragraph": True,
            "duplicate_line": True, "duplicate_chapter": False,
            "ocr_char": False, "punct_ocr": False, "fullwidth": True, "merge_lines": False,
            "garble": True, "traditional": False,
            "auto_chapter": True, "normalize_title": False, "chapter_number": False,
            "toc": False, "missing_chapter": False, "chapter_words": False,
            "newline": True, "blank_lines": True, "spaces": True, "indent": False,
            "punct": True, "quotes": True, "ellipsis": True, "dash": True,
            "book_title": True, "space_cn_en": False, "split_paragraph": False,
            "merge_paragraph": False, "scene": False,
            "unicode_nfkc": False, "case": False, "number": False, "grammar": False,
        },
        "format": {"indent": "", "indent_enabled": False,
                   "blank_between_paras": "one", "normalize_punct": True,
                   "unify_quotes": True, "unify_ellipsis": True, "unify_dash": True,
                   "compress_punct": False, "space_cn_en": "none", "unicode_nfkc": False},
        "structure": {"normalize_titles": False, "number_style": "keep"},
        "clean": {"extract_notes": True, "remove_duplicate_lines": True,
                  "remove_duplicate_paras": True},
        "ocrfix": {"enable_ocr_chars": False, "enable_punct": True,
                   "enable_fullwidth": True, "merge_lines": False, "fix_indent_flag": False,
                   "convert": "none", "protect_dialogue": True,
                   "remove_garbled": False, "case_mode": "keep"},
    },
}

DEFAULT_TEMPLATE = "webnovel"


# ------------------------------------------------------------------ RuleSet

class RuleSet:
    """规则集：管理开关、优先级、自定义规则。"""

    def __init__(self, template: str = DEFAULT_TEMPLATE,
                 overrides: Optional[Dict[str, bool]] = None,
                 custom_rules: Optional[List[Dict[str, Any]]] = None,
                 whitelist: Optional[List[str]] = None,
                 blacklist: Optional[List[str]] = None):
        self.template = template if template in SCENE_TEMPLATES else DEFAULT_TEMPLATE
        self.overrides: Dict[str, bool] = dict(overrides or {})
        self.custom_rules = custom_rules or []
        self.whitelist: Set[str] = set(whitelist or [])
        self.blacklist: List[str] = blacklist or []
        self._rules = self._build()

    def _build(self) -> List[RuleSpec]:
        tmpl = SCENE_TEMPLATES.get(self.template, SCENE_TEMPLATES[DEFAULT_TEMPLATE])
        enabled_map = tmpl.get("rules", {})
        rules: List[RuleSpec] = []
        for spec in DEFAULT_RULES:
            r = RuleSpec(**asdict(spec))
            if r.id in enabled_map:
                r.enabled = bool(enabled_map[r.id])
            if r.id in self.overrides:
                r.enabled = bool(self.overrides[r.id])
            rules.append(r)
        rules.sort(key=lambda r: r.priority)
        return rules

    def is_enabled(self, rule_id: str) -> bool:
        for r in self._rules:
            if r.id == rule_id:
                return r.enabled
        return False

    def enabled_ids(self) -> Set[str]:
        return {r.id for r in self._rules if r.enabled}

    def get_rules(self) -> List[RuleSpec]:
        return self._rules

    def format_opts(self) -> Dict[str, Any]:
        return dict(SCENE_TEMPLATES[self.template].get("format", {}))

    def structure_opts(self) -> Dict[str, Any]:
        return dict(SCENE_TEMPLATES[self.template].get("structure", {}))

    def clean_opts(self) -> Dict[str, Any]:
        return dict(SCENE_TEMPLATES[self.template].get("clean", {}))

    def ocrfix_opts(self) -> Dict[str, Any]:
        return dict(SCENE_TEMPLATES[self.template].get("ocrfix", {}))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "template": self.template,
            "overrides": self.overrides,
            "custom_rules": self.custom_rules,
            "whitelist": sorted(self.whitelist),
            "blacklist": self.blacklist,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RuleSet":
        return cls(d.get("template", DEFAULT_TEMPLATE),
                   d.get("overrides"), d.get("custom_rules"),
                   d.get("whitelist"), d.get("blacklist"))


def compile_custom_rules(custom_rules: List[Dict[str, Any]]):
    """编译自定义正则规则。"""
    compiled = []
    for r in custom_rules:
        try:
            compiled.append((r.get("name", "custom"), re.compile(r["pattern"]),
                             r.get("replacement", ""), r.get("enabled", True)))
        except Exception:
            continue
    return compiled

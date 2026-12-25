# -*- coding: utf-8 -*-
"""数据模型：贯穿解析→清洗→结构→输出全流程的数据结构。"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class BlockKind(str, Enum):
    """文本块类型。"""
    TITLE = "title"            # 书名 / 大标题
    VOLUME = "volume"          # 分卷标题
    CHAPTER = "chapter"        # 章节标题
    BODY = "body"              # 正文
    TOC = "toc"                # 目录
    INTRO = "intro"            # 简介
    AUTHOR = "author"          # 作者信息
    META = "meta"              # 元数据
    NOTE = "note"              # 作者有话说 / 注释
    AD = "ad"                  # 广告 / 水印
    SCENE = "scene"            # 场景分隔符
    UNKNOWN = "unknown"


@dataclass
class TextBlock:
    """一个文本块：解析和清洗的最小单元。"""
    kind: BlockKind
    text: str
    page: int = 0                       # 来源页码（PDF）
    line: int = 0                       # 来源行号
    order: int = 0                      # 全局顺序
    chapter_index: int = -1             # 所属章节序号
    volume_index: int = -1              # 所属卷序号
    meta: Dict[str, Any] = field(default_factory=dict)

    def clone(self, **kw) -> "TextBlock":
        data = {
            "kind": self.kind, "text": self.text, "page": self.page,
            "line": self.line, "order": self.order,
            "chapter_index": self.chapter_index, "volume_index": self.volume_index,
            "meta": dict(self.meta),
        }
        data.update(kw)
        return TextBlock(**data)


@dataclass
class Chapter:
    """章节。"""
    index: int
    number: str                         # 原始编号（如 "十二" / "12" / "XII"）
    number_normalized: int = 0          # 归一化后的数字编号
    title: str = ""
    raw_title: str = ""
    blocks: List[TextBlock] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)   # 防盗章/重复章/缺章/号异常
    word_count: int = 0
    duplicate_of: int = -1

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


@dataclass
class Volume:
    """分卷。"""
    index: int
    title: str = ""
    raw_title: str = ""
    chapters: List[int] = field(default_factory=list)


@dataclass
class Metadata:
    """书籍元数据。"""
    title: str = ""
    author: str = ""
    intro: str = ""
    tags: List[str] = field(default_factory=list)
    word_count: int = 0
    updated_at: str = ""
    publisher: str = ""
    language: str = ""
    source: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)


class HitAction(str, Enum):
    """命中处理动作。"""
    REMOVE = "remove"       # 删除
    REPLACE = "replace"     # 替换
    KEEP = "keep"           # 保留（仅标记）
    EXTRACT = "extract"     # 单独提取


@dataclass
class Hit:
    """规则命中记录（用于审核报告与差异对比）。"""
    rule: str
    action: HitAction
    block_index: int
    start: int
    end: int
    original: str
    replacement: str = ""
    context: str = ""
    line: int = 0
    page: int = 0


@dataclass
class Issue:
    """质量问题标记。"""
    kind: str               # missing_chapter / duplicate_chapter / abnormal_number / ...
    severity: str           # info / warning / error
    message: str
    location: str = ""
    detail: Dict[str, Any] = field(default_factory=dict)


@dataclass
class QualityReport:
    """质量评估报告。"""
    score: float = 100.0            # 0~100
    readability: float = 100.0
    noise_free: float = 100.0
    structure_complete: float = 100.0
    duplicate_rate: float = 0.0
    ad_density: float = 0.0
    mojibake_rate: float = 0.0
    issues: List[Issue] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)

    def add_issue(self, kind: str, severity: str, message: str, **kw) -> None:
        self.issues.append(Issue(kind, severity, message, **kw))


@dataclass
class ProcessingReport:
    """完整处理报告。"""
    source_path: str = ""
    output_path: str = ""
    source_format: str = ""
    encoding: str = ""
    started_at: str = ""
    finished_at: str = ""
    duration_ms: int = 0
    dry_run: bool = False
    template: str = ""
    hits: List[Hit] = field(default_factory=list)
    quality: QualityReport = field(default_factory=QualityReport)
    metadata: Metadata = field(default_factory=Metadata)
    rules_applied: List[str] = field(default_factory=list)
    chapter_stats: Dict[str, Any] = field(default_factory=dict)
    extracted: Dict[str, List[str]] = field(default_factory=dict)  # 作者话/广告/注释
    fingerprint: str = ""
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_path": self.source_path,
            "output_path": self.output_path,
            "source_format": self.source_format,
            "encoding": self.encoding,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "dry_run": self.dry_run,
            "template": self.template,
            "metadata": {
                "title": self.metadata.title, "author": self.metadata.author,
                "intro": self.metadata.intro, "tags": self.metadata.tags,
                "word_count": self.metadata.word_count,
                "updated_at": self.metadata.updated_at,
                "language": self.metadata.language,
            },
            "rules_applied": self.rules_applied,
            "hits": [
                {
                    "rule": h.rule, "action": h.action.value,
                    "block_index": h.block_index, "start": h.start, "end": h.end,
                    "original": h.original, "replacement": h.replacement,
                    "context": h.context, "line": h.line, "page": h.page,
                } for h in self.hits
            ],
            "quality": {
                "score": self.quality.score,
                "readability": self.quality.readability,
                "noise_free": self.quality.noise_free,
                "structure_complete": self.quality.structure_complete,
                "duplicate_rate": self.quality.duplicate_rate,
                "ad_density": self.quality.ad_density,
                "mojibake_rate": self.quality.mojibake_rate,
                "issues": [{"kind": i.kind, "severity": i.severity,
                            "message": i.message, "location": i.location}
                           for i in self.quality.issues],
                "stats": self.quality.stats,
            },
            "chapter_stats": self.chapter_stats,
            "extracted_counts": {k: len(v) for k, v in self.extracted.items()},
            "fingerprint": self.fingerprint,
            "errors": self.errors,
        }


@dataclass
class Document:
    """解析后的完整文档。"""
    blocks: List[TextBlock] = field(default_factory=list)
    chapters: List[Chapter] = field(default_factory=list)
    volumes: List[Volume] = field(default_factory=list)
    metadata: Metadata = field(default_factory=Metadata)
    report: ProcessingReport = field(default_factory=ProcessingReport)
    read_order: str = "horizontal"     # horizontal / vertical
    column_count: int = 1
    is_scanned: bool = False
    original_blocks: List[str] = field(default_factory=list)  # 净化前原文（对比预览用）

    def full_text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


def fingerprint(text: str) -> str:
    """生成文本指纹（SHA-256，去空白后），用于版权比对。"""
    normalized = "".join(text.split()).encode("utf-8", errors="ignore")
    return hashlib.sha256(normalized).hexdigest()


def now_iso() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")

# -*- coding: utf-8 -*-
"""去重与质量评估：段落/章节去重、相似段落合并、重复率/广告密度/乱码率统计、
章节字数统计、质量评分、盗版源特征识别。"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Dict, List, Set, Tuple

from .models import BlockKind, Document, QualityReport, TextBlock, fingerprint
from .ocrfix import garble_rate

AD_KEYWORDS = re.compile(
    r"(?:最新网址|请收藏|小说网|文学网|免费阅读|无弹窗|QQ群|公众号|微信|求收藏|求月票|"
    r"支持正版|防盗章|盗版|书友|书迷|加群|手机阅读)", re.I)


def _norm(text: str) -> str:
    """归一化文本用于去重：去空白与标点。"""
    return re.sub(r"[\s\W_]+", "", text)


def deduplicate(doc: Document, para: bool = True, chapter: bool = True,
                similar_threshold: float = 0.92,
                mark_only: bool = False) -> Dict[str, int]:
    """段落去重 + 章节去重 + 相似段落合并。返回统计。

    mark_only=True（干跑）：只统计并标记重复（flags/duplicate_of），
    不实际移除 doc.blocks，保证干跑"只记录不修改"。报告统计仍反映
    "会被移除"的数量。
    """
    stats = {"paragraphs_removed": 0, "chapters_removed": 0, "similar_merged": 0}

    if para:
        seen: Set[str] = set()
        kept: List[TextBlock] = []
        for b in doc.blocks:
            if b.kind != BlockKind.BODY:
                kept.append(b)
                continue
            key = _norm(b.text)
            if len(key) >= 10 and key in seen:
                stats["paragraphs_removed"] += 1
                continue
            seen.add(key)
            kept.append(b)
        if not mark_only:
            doc.blocks = kept

    if chapter and doc.chapters:
        from .structure import sync_chapters
        sync_chapters(doc)
        seen_ch: Dict[str, int] = {}
        dup_indices: Set[int] = set()
        chapter_by_index = {c.index: c for c in doc.chapters}
        for c in doc.chapters:
            key = _norm(c.text)[:2000]
            if len(key) >= 50 and key in seen_ch:
                stats["chapters_removed"] += 1
                if "重复章" not in c.flags:
                    c.flags.append("重复章")
                c.duplicate_of = seen_ch[key]
                dup_indices.add(c.index)
            elif len(key) >= 50:
                seen_ch[key] = c.index
        # 相似章节（基于前 400 字）
        sigs = [(c.index, _norm(c.text)[:500]) for c in doc.chapters if c.index not in dup_indices]
        for i in range(len(sigs)):
            for j in range(i + 1, len(sigs)):
                a, b = sigs[i], sigs[j]
                if abs(len(a[1]) - len(b[1])) > 100:
                    continue
                if SequenceMatcher(None, a[1][:400], b[1][:400]).ratio() >= similar_threshold:
                    dup_indices.add(b[0])
                    stats["similar_merged"] += 1
                    cb = chapter_by_index.get(b[0])
                    if cb is not None:
                        if "重复章" not in cb.flags:
                            cb.flags.append("重复章")
                        cb.duplicate_of = a[0]
                    break
        # 实际移除重复章节对应的正文块（章节条目保留并带 flag，便于报告）
        # mark_only=True 时（干跑）不真正移除 blocks，仅统计与标记
        if dup_indices and not mark_only:
            before = len(doc.blocks)
            doc.blocks = [b for b in doc.blocks if b.chapter_index not in dup_indices]
            stats["chapter_blocks_removed"] = before - len(doc.blocks)

    return stats


def assess_quality(doc: Document) -> QualityReport:
    """综合质量评估。"""
    qr = doc.report.quality
    text = doc.full_text()
    n = len(text) or 1

    # 乱码率
    qr.mojibake_rate = garble_rate(text[:200000])

    # 广告密度
    ad_lines = sum(1 for line in text.split("\n") if AD_KEYWORDS.search(line))
    total_lines = sum(1 for line in text.split("\n") if line.strip()) or 1
    qr.ad_density = ad_lines / total_lines

    # 重复率（段落级）
    paras = [_norm(b.text) for b in doc.blocks if b.kind == BlockKind.BODY and len(b.text) >= 10]
    if paras:
        counts = Counter(paras)
        dup = sum(c - 1 for c in counts.values() if c > 1)
        qr.duplicate_rate = dup / len(paras)

    # 结构完整度
    chapters = doc.chapters
    if chapters:
        nums = [c.number_normalized for c in chapters if c.number_normalized > 0]
        if nums:
            expected = set(range(min(nums), max(nums) + 1))
            missing = len(expected - set(nums))
            qr.structure_complete = max(0.0, 100.0 - missing / len(expected) * 100)
        else:
            qr.structure_complete = 60.0
    else:
        qr.structure_complete = 40.0

    # 可读性：乱码/广告/重复惩罚
    qr.readability = max(0.0, 100.0 - qr.mojibake_rate * 200 - qr.ad_density * 100)

    # 噪声自由度
    qr.noise_free = max(0.0, 100.0 - qr.ad_density * 150 - qr.duplicate_rate * 100)

    # 综合评分
    qr.score = round(
        qr.readability * 0.35 + qr.noise_free * 0.35 + qr.structure_complete * 0.30, 1)

    # 盗版源特征识别
    pirate_signals = {
        "watermark": len(re.findall(r"小说网|文学网|最新网址|请收藏", text)),
        "anti_piracy": len(re.findall(r"防盗章|请勿订阅|本章重复", text)),
        "ad_paragraphs": ad_lines,
    }
    qr.stats["pirate_signals"] = pirate_signals
    qr.stats["total_chars"] = n
    qr.stats["total_paragraphs"] = len(paras)
    qr.stats["total_chapters"] = len(chapters)

    if pirate_signals["watermark"] > 3:
        qr.add_issue("pirate_source", "warning", f"检测到较多盗版水印（{pirate_signals['watermark']}处）")
    if qr.mojibake_rate > 0.1:
        qr.add_issue("high_mojibake", "error", f"乱码率偏高：{qr.mojibake_rate:.1%}")
    if qr.duplicate_rate > 0.15:
        qr.add_issue("high_duplicate", "warning", f"重复率偏高：{qr.duplicate_rate:.1%}")
    if qr.ad_density > 0.1:
        qr.add_issue("high_ad", "warning", f"广告密度偏高：{qr.ad_density:.1%}")

    return qr


def add_structure_issues(doc: Document) -> None:
    """把结构检测问题并入报告。"""
    from .structure import detect_structure_issues
    for issue in detect_structure_issues(doc):
        doc.report.quality.issues.append(issue)


def compute_fingerprint(doc: Document) -> str:
    """计算文本指纹。"""
    fp = fingerprint(doc.full_text())
    doc.report.fingerprint = fp
    return fp

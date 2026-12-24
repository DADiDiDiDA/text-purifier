# -*- coding: utf-8 -*-
"""章节与结构处理：自动分章、标题标准化、分卷、目录生成、编号修复、
缺章/重复章/字数异常检测、元数据提取。"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from .models import BlockKind, Chapter, Document, Issue, Metadata, TextBlock, Volume

# ------------------------------------------------------------------ 中文数字

CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
             "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000}
CN_BIG = {"万": 10000, "亿": 100000000}
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def cn_to_int(s: str) -> Optional[int]:
    """中文数字转整数（支持 万/亿，如 三万五千）。"""
    s = s.strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total = 0
    section = 0
    num = 0
    for ch in s:
        if ch in CN_DIGITS:
            num = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            unit = CN_UNITS[ch]
            section += (num if num else 1) * unit
            num = 0
        elif ch in CN_BIG:
            section += num
            total += (section if section else 1) * CN_BIG[ch]
            section = 0
            num = 0
        else:
            return None
    return total + section + num


def roman_to_int(s: str) -> Optional[int]:
    """罗马数字转整数。"""
    s = s.strip().upper()
    if not s or any(c not in ROMAN for c in s):
        return None
    total = 0
    prev = 0
    for ch in reversed(s):
        v = ROMAN[ch]
        total += v if v >= prev else -v
        prev = v
    return total


def parse_chapter_number(title: str) -> Tuple[str, Optional[int]]:
    """从章节标题提取编号，返回 (原始编号串, 归一化整数)。"""
    s = title.strip()
    patterns = [
        (r"第\s*([0-9零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+)\s*[章节回卷篇部集话折出幕场]", cn_to_int),
        (r"[Cc]hapter\s+([0-9IVXLC]+)", lambda x: int(x) if x.isdigit() else roman_to_int(x)),
        (r"[Vv]ol(?:ume)?\.?\s*([0-9IVXLC]+)", lambda x: int(x) if x.isdigit() else roman_to_int(x)),
        (r"^\s*([0-9]{1,5})\s*[、.．章节回卷篇部集话]", lambda x: int(x)),
        (r"^\s*([IVXLC]{1,8})\s*[.、]", roman_to_int),
    ]
    for pat, conv in patterns:
        m = re.search(pat, s)
        if m:
            raw = m.group(1)
            return raw, conv(raw)
    return "", None


# ------------------------------------------------------------------ 章节标题标准化

RE_TRAILING_NUM = re.compile(r"[\s\-—_·.]+[0-9]{1,4}\s*$")


def normalize_chapter_title(raw: str, use_cn: bool = False) -> str:
    """把章节标题标准化为「第X章 标题」。"""
    number, num = parse_chapter_number(raw)
    # 去掉原有的编号前缀
    body = re.sub(r"^\s*(?:第\s*[0-9零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+\s*[章节回卷篇部集话折出幕场]"
                  r"|[Cc]hapter\s+[0-9IVXLC]+"
                  r"|[Vv]ol(?:ume)?\.?\s*[0-9IVXLC]+"
                  r"|[0-9]{1,5}\s*[、.．]"
                  r"|[IVXLC]{1,8}\s*[.、])\s*", "", raw).strip()
    body = RE_TRAILING_NUM.sub("", body).strip(" :：·-—")
    if num is None:
        return raw.strip()
    number_str = _int_to_cn(num) if use_cn else str(num)
    if body:
        return f"第{number_str}章 {body}"
    return f"第{number_str}章"


def _int_to_cn(n: int) -> str:
    """整数转中文数字（简化版，覆盖 1~9999）。"""
    if n <= 0:
        return "零"
    if n < 10:
        return "零一二三四五六七八九"[n]
    if n < 20:
        return "十" + ("零一二三四五六七八九"[n - 10] if n > 10 else "")
    if n < 100:
        return "零一二三四五六七八九"[n // 10] + "十" + ("零一二三四五六七八九"[n % 10] if n % 10 else "")
    if n < 1000:
        h = "零一二三四五六七八九"[n // 100]
        rest = n % 100
        if rest == 0:
            return h + "百"
        if rest < 10:
            return h + "百零" + "零一二三四五六七八九"[rest]
        return h + "百" + _int_to_cn(rest)
    if n < 10000:
        t = "零一二三四五六七八九"[n // 1000]
        rest = n % 1000
        if rest == 0:
            return t + "千"
        if rest < 100:
            return t + "千零" + _int_to_cn(rest)
        return t + "千" + _int_to_cn(rest)
    # 万以上：直接返回阿拉伯数字，避免复杂读法
    return str(n)


def normalize_volume_title(raw: str) -> str:
    """卷标题标准化为「第X卷 标题」。"""
    m = re.search(r"第\s*([0-9零〇一二两三四五六七八九十百千万]+)\s*[卷部篇]", raw)
    if not m:
        return raw.strip()
    num = cn_to_int(m.group(1))
    body = re.sub(r"^\s*第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[卷部篇]\s*", "", raw).strip()
    n = _int_to_cn(num) if num is not None else m.group(1)
    return f"第{n}卷" + (f" {body}" if body else "")


# ------------------------------------------------------------------ 分章

def split_chapters(doc: Document, auto_split: bool = True,
                   normalize_titles: bool = True,
                   number_style: str = "arabic") -> None:
    """根据 CHAPTER / VOLUME 块把文档分章、分卷。

    number_style: arabic / chinese / keep
    """
    use_cn = number_style == "chinese"
    chapters: List[Chapter] = []
    volumes: List[Volume] = []
    cur_chapter: Optional[Chapter] = None
    cur_volume: Optional[Volume] = None
    chapter_idx = 0
    volume_idx = 0
    pending_chapter_blocks: List[TextBlock] = []

    def flush():
        nonlocal cur_chapter
        if cur_chapter is not None:
            cur_chapter.blocks = pending_chapter_blocks[:]
            cur_chapter.word_count = sum(len(b.text.strip()) for b in pending_chapter_blocks)
            chapters.append(cur_chapter)
            if cur_volume is not None:
                cur_volume.chapters.append(cur_chapter.index)

    for b in doc.blocks:
        if b.kind == BlockKind.VOLUME:
            flush()
            pending_chapter_blocks = []
            cur_chapter = None
            cur_volume = Volume(index=volume_idx, title=normalize_volume_title(b.text),
                                raw_title=b.text)
            volumes.append(cur_volume)
            volume_idx += 1
            continue
        if b.kind == BlockKind.CHAPTER:
            flush()
            pending_chapter_blocks = []
            if cur_volume is None:
                # 没有显式分卷时建立隐式「正文」卷，保证章节归属稳定
                cur_volume = Volume(index=volume_idx, title="正文")
                volumes.append(cur_volume)
                volume_idx += 1
            raw_num, num = parse_chapter_number(b.text)
            title = normalize_chapter_title(b.text, use_cn) if normalize_titles else b.text.strip()
            cur_chapter = Chapter(
                index=chapter_idx, number=raw_num,
                number_normalized=num or 0,
                title=title, raw_title=b.text.strip(),
                flags=[],
            )
            b.chapter_index = chapter_idx
            b.volume_index = cur_volume.index
            chapter_idx += 1
            continue
        if cur_chapter is None:
            if b.kind in (BlockKind.TITLE, BlockKind.AUTHOR, BlockKind.INTRO,
                          BlockKind.META, BlockKind.TOC):
                # 卷首元数据/目录/书名页不属于正文，不创建「卷首」章节
                b.chapter_index = -1
                b.volume_index = cur_volume.index if cur_volume else -1
                continue
            if auto_split:
                # 未分章前的正文归入「卷首」章，占用一个独立 index
                if cur_volume is None:
                    cur_volume = Volume(index=0, title="正文")
                    volumes.append(cur_volume)
                    volume_idx = 1
                cur_chapter = Chapter(index=chapter_idx, number="0", number_normalized=0,
                                      title="卷首", raw_title="卷首")
                chapter_idx += 1
            else:
                continue
        b.chapter_index = cur_chapter.index
        b.volume_index = cur_volume.index if cur_volume else -1
        pending_chapter_blocks.append(b)

    flush()
    doc.chapters = chapters
    doc.volumes = volumes
    doc.report.chapter_stats = {
        "chapter_count": len(chapters),
        "volume_count": len(volumes),
        "total_words": sum(c.word_count for c in chapters),
    }


def sync_chapters(doc: Document) -> None:
    """在 blocks 被改写（排版/去重/清洗）后，重新同步各章节的 blocks 与字数。

    章节标题块（CHAPTER / VOLUME）本身不计入正文 blocks，与分章时保持一致。
    """
    by_index = {c.index: c for c in doc.chapters}
    for c in doc.chapters:
        c.blocks = []
    for b in doc.blocks:
        if b.kind in (BlockKind.CHAPTER, BlockKind.VOLUME):
            continue
        c = by_index.get(b.chapter_index)
        if c is not None:
            c.blocks.append(b)
    for c in doc.chapters:
        c.word_count = sum(len(x.text.strip()) for x in c.blocks)


# ------------------------------------------------------------------ 目录生成

def generate_toc(doc: Document) -> List[str]:
    """生成目录文本行。"""
    lines: List[str] = []
    for v in doc.volumes:
        # 隐式「正文」卷（原始卷标题为空）不输出卷名，避免目录多一行
        if v.title and (v.raw_title or v.title != "正文"):
            lines.append(v.title)
        for ci in v.chapters:
            if 0 <= ci < len(doc.chapters):
                c = doc.chapters[ci]
                lines.append(c.title or f"第{c.index + 1}章")
    if not lines:
        lines = [c.title or f"第{c.index + 1}章" for c in doc.chapters]
    return lines


# ------------------------------------------------------------------ 结构检测

def detect_structure_issues(doc: Document) -> List[Issue]:
    """缺章、跳章、重复章、章节号异常、字数异常检测。"""
    issues: List[Issue] = []
    seen_numbers: Dict[int, int] = {}
    chapters = doc.chapters

    # 章节号异常 / 重复
    prev_valid: int = 0
    for c in chapters:
        if c.number_normalized <= 0:
            if c.raw_title in ("卷首", "正文") or c.title in ("卷首", "正文"):
                continue
            issues.append(Issue("abnormal_number", "warning",
                                f"章节号无法识别: {c.raw_title}",
                                location=f"章节#{c.index}"))
            c.flags.append("章节号异常")
            continue
        if c.number_normalized in seen_numbers:
            other = seen_numbers[c.number_normalized]
            issues.append(Issue("duplicate_chapter", "warning",
                                f"章节号 {c.number_normalized} 重复（#{other} 与 #{c.index}）",
                                location=f"章节#{c.index}"))
            c.flags.append("重复章")
            c.duplicate_of = other
        else:
            seen_numbers[c.number_normalized] = c.index
        if prev_valid > 0 and c.number_normalized > prev_valid + 1:
            missing = list(range(prev_valid + 1, c.number_normalized))
            issues.append(Issue("missing_chapter", "warning",
                                f"疑似缺章: {prev_valid + 1}~{c.number_normalized - 1}",
                                location=f"章节#{c.index}",
                                detail={"missing": missing}))
            c.flags.append("缺章")
        if c.number_normalized > prev_valid:
            prev_valid = c.number_normalized

    # 字数异常（低于平均值 20% 或高于 5 倍）
    if chapters:
        counts = [c.word_count for c in chapters if c.word_count > 0]
        if counts:
            avg = sum(counts) / len(counts)
            for c in chapters:
                if c.word_count == 0:
                    issues.append(Issue("empty_chapter", "warning",
                                        f"空章节: {c.title}", location=f"章节#{c.index}"))
                    c.flags.append("空章")
                elif c.word_count < avg * 0.2:
                    issues.append(Issue("short_chapter", "info",
                                        f"字数偏少({c.word_count}): {c.title}",
                                        location=f"章节#{c.index}"))
                elif c.word_count > avg * 5:
                    issues.append(Issue("long_chapter", "info",
                                        f"字数偏多({c.word_count}): {c.title}",
                                        location=f"章节#{c.index}"))

    # 防盗章 / 替换章提示检测
    antipiracy_patterns = [
        r"防盗章", r"防盗", r"本章由.{0,10}提供", r"请\s*(\d+)\s*分钟[后再来看]",
        r"替换章节", r"本章重复", r"章节缺失", r"此章为.{0,6}占位",
        r"作者有话说.{0,20}防盗", r"不要订阅本章", r"订阅本章无效",
    ]
    for c in chapters:
        text = c.text[:500]
        for pat in antipiracy_patterns:
            if re.search(pat, text):
                issues.append(Issue("anti_piracy", "warning",
                                    f"疑似防盗/替换章提示: {pat}",
                                    location=f"章节#{c.index}"))
                c.flags.append("防盗章")
                break

    return issues


# ------------------------------------------------------------------ 元数据提取

def extract_metadata(doc: Document) -> Metadata:
    """从书名/作者/简介块中提取元数据。"""
    meta = doc.metadata
    for b in doc.blocks[:80]:
        text = b.text.strip()
        if b.kind == BlockKind.TITLE and not meta.title:
            meta.title = text
            continue
        if b.kind == BlockKind.AUTHOR and not meta.author:
            m = re.match(r"^\s*(?:作者|author|著者)\s*[:：]\s*(.+)$", text, re.I)
            meta.author = (m.group(1) if m else text).strip()
            continue
        if b.kind == BlockKind.INTRO and not meta.intro:
            meta.intro = text
            continue
        # 从 BODY / META 块中识别 书名/作者/简介/标签/字数/更新时间 等键值行
        m = re.match(r"^\s*(书名|作者|author|著者|简介|内容简介|内容提要|摘要|"
                     r"更新时间|字数|标签|出版社|语言)\s*[:：]\s*(.+)$", text, re.I)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if key in ("书名",) and not meta.title:
                meta.title = val
            elif key in ("作者", "author", "著者") and not meta.author:
                meta.author = val
            elif key in ("简介", "内容简介", "内容提要", "摘要") and not meta.intro:
                meta.intro = val
            elif key == "更新时间":
                meta.updated_at = val
            elif key == "字数":
                try:
                    meta.word_count = int(re.sub(r"[^0-9]", "", val) or 0)
                except ValueError:
                    pass
            elif key == "标签":
                meta.tags = [t.strip() for t in re.split(r"[,，、\s]+", val) if t.strip()]
            elif key == "出版社":
                meta.publisher = val
            elif key == "语言":
                meta.language = val
    if not meta.word_count:
        meta.word_count = sum(b.word_count for b in doc.chapters)
    return meta


def repair_chapter_boundaries(doc: Document) -> int:
    """章节边界修复：把误判为标题的正文降级，把混入正文的标题升级。"""
    fixed = 0
    for b in doc.blocks:
        if b.kind == BlockKind.CHAPTER:
            # 标题块太长（>60字）或含句末标点，多半是正文被误判
            if len(b.text.strip()) > 60 or re.search(r"[。！？；]$", b.text.strip()):
                b.kind = BlockKind.BODY
                fixed += 1
        elif b.kind == BlockKind.BODY:
            s = b.text.strip()
            # H-08：正文短句（如"第三章，终于来了。他说完这句话。"）虽以章号开头，
            # 但含句末标点，属于正文而非章节标题；而"第一章，初入江湖"这类带逗号
            # 的真实标题不含句末标点，仍可正常升级。
            # 与上方 CHAPTER 降级分支（含句末标点即降级）保持对称判定。
            m = re.match(r"^\s*第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[章节回卷篇部集话]", s)
            if (m and len(s) <= 60
                    and not re.search(r"[。！？；!?]", s)):
                b.kind = BlockKind.CHAPTER
                fixed += 1
    return fixed

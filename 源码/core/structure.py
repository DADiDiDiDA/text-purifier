# -*- coding: utf-8 -*-
"""章节与结构处理：自动分章、标题标准化、分卷、目录生成、编号修复、
缺章/重复章/字数异常检测、元数据提取。"""

from __future__ import annotations

import os
import re
import time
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


ROMAN_FULL = {"Ⅰ": 1, "Ⅱ": 2, "Ⅲ": 3, "Ⅳ": 4, "Ⅴ": 5, "Ⅵ": 6, "Ⅶ": 7,
              "Ⅷ": 8, "Ⅸ": 9, "Ⅹ": 10, "Ⅺ": 11, "Ⅻ": 12}

# 章节编号的数字字符类（含罗马数字单字符）
RE_CH_NUM = r"[0-9零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+"

# 章节标题的编号前缀（单层；normalize 时循环剥除多层叠加）
RE_CH_PREFIX = re.compile(
    r"^\s*(?:第\s*" + RE_CH_NUM + r"\s*[章节回卷篇部集话折出幕场]"
    r"|[Cc]hapter\s+[0-9IVXLC]+"
    r"|Chapter\s*[0-9]+"
    r"|[Vv]ol(?:ume)?\.?\s*[0-9IVXLC]+"
    r"|[0-9]{1,5}\s*[、.．]"
    r"|[IVXLC]{1,8}\s*[.、])\s*")


def _roman_full_to_int(s: str):
    total = 0
    for ch in s:
        v = ROMAN_FULL.get(ch)
        if v is None:
            return None
        total += v
    return total or None


def _cn_or_roman(s: str) -> Optional[int]:
    """编号字符类转换：常规中文数字用 cn_to_int；全单字符罗马数字（Ⅰ-Ⅻ）用映射。"""
    if s and all(ch in ROMAN_FULL for ch in s):
        return _roman_full_to_int(s)
    return cn_to_int(s)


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
        (r"第\s*(" + RE_CH_NUM + r")\s*[章节回卷篇部集话折出幕场]", _cn_or_roman),
        (r"[Cc]hapter\s+([0-9IVXLC]+)", lambda x: int(x) if x.isdigit() else roman_to_int(x)),
        (r"[Vv]ol(?:ume)?\.?\s*([0-9IVXLC]+)", lambda x: int(x) if x.isdigit() else roman_to_int(x)),
        (r"^\s*卷\s*(" + RE_CH_NUM + r")", _cn_or_roman),
        (r"^\s*([0-9]{1,5})\s*[、.．章节回卷篇部集话]", lambda x: int(x)),
        (r"^\s*([0-9]{1,5})\s*$", lambda x: int(x)),
        (r"^\s*([0-9]{1,5})\s+(?=\S)", lambda x: int(x)),
        (r"^\s*([IVXLC]{1,8})\s*[.、]", roman_to_int),
    ]
    for pat, conv in patterns:
        m = re.search(pat, s)
        if m:
            raw = m.group(1)
            try:
                return raw, conv(raw)
            except Exception:
                return raw, None
    return "", None


# ------------------------------------------------------------------ 章节标题标准化

RE_TRAILING_NUM = re.compile(r"[\s\-—_·.]+[0-9]{1,4}\s*$")


def normalize_chapter_title(raw: str, use_cn: bool = False) -> str:
    """把章节标题标准化为「第X章 标题」。

    v1.8.0：编号前缀循环剥除（最多 4 层，"第二章 第2章 xxx" → "第2章 xxx"），
    正文开头与本章同号的编号一并去除，不再出现「第二章 第2章 xxx」叠加。
    """
    number, num = parse_chapter_number(raw)
    body = raw.strip()
    for _ in range(4):
        new_body = RE_CH_PREFIX.sub("", body, count=1).strip()
        if new_body == body or not new_body:
            break
        body = new_body
    body = RE_TRAILING_NUM.sub("", body).strip(" :：·-—")
    if num is None:
        return raw.strip()
    number_str = _int_to_cn(num) if use_cn else str(num)
    dup = re.compile(r"^第\s*" + re.escape(number_str) + r"\s*[章节回卷篇部集话]\s*")
    body = dup.sub("", body).strip(" :：·-—")
    if body and (body == number_str or body == str(num)):
        body = ""
    if body:
        return f"第{number_str}章 {body}"
    return f"第{number_str}章"


def _int_to_cn(n: int, _in_unit: bool = False) -> str:
    """整数转中文数字（简化版，覆盖 1~9999）。

    _in_unit=True 表示处于百/千位的余数位置，此时 10~19 需带前导「一」
    （110 读作「一百一十」而非「一百十」）。
    """
    if n <= 0:
        return "零"
    if n < 10:
        return "零一二三四五六七八九"[n]
    if n < 20:
        if n == 10:
            return "一十" if _in_unit else "十"
        return ("一十" if _in_unit else "十") + "零一二三四五六七八九"[n - 10]
    if n < 100:
        return "零一二三四五六七八九"[n // 10] + "十" + ("零一二三四五六七八九"[n % 10] if n % 10 else "")
    if n < 1000:
        h = "零一二三四五六七八九"[n // 100]
        rest = n % 100
        if rest == 0:
            return h + "百"
        if rest < 10:
            return h + "百零" + "零一二三四五六七八九"[rest]
        return h + "百" + _int_to_cn(rest, True)
    if n < 10000:
        t = "零一二三四五六七八九"[n // 1000]
        rest = n % 1000
        if rest == 0:
            return t + "千"
        if rest < 100:
            return t + "千零" + _int_to_cn(rest, True)
        return t + "千" + _int_to_cn(rest, True)
    # 万以上：直接返回阿拉伯数字，避免复杂读法
    return str(n)


def normalize_volume_title(raw: str, use_cn: bool = False) -> str:
    """卷标题标准化为「第X卷 标题」（支持 第N卷 / 卷N 两种写法；默认阿拉伯数字）。"""
    s = (raw or "").strip()
    m = re.search(r"第\s*(" + RE_CH_NUM + r")\s*[卷部篇]", s)
    if m:
        num = _cn_or_roman(m.group(1))
        body = re.sub(r"^\s*第\s*" + RE_CH_NUM + r"\s*[卷部篇]\s*", "", s).strip()
    else:
        m2 = re.match(r"^\s*卷\s*(" + RE_CH_NUM + r")\s*(.*)$", s)
        if not m2:
            return s
        num = _cn_or_roman(m2.group(1))
        body = m2.group(2).strip()
    if num is None:
        return s
    n = _int_to_cn(num) if use_cn else str(num)
    return f"第{n}卷" + (f" {body}" if body else "")


# ------------------------------------------------------------------ 分章

_RE_SUPP = re.compile(r"（\s*补\s*）|\(\s*补\s*\)|【\s*补\s*】|\[\s*补\s*\]|补更|补发|重发|修订|补充章节|补章")


def split_chapters(doc: Document, auto_split: bool = True,
                   normalize_titles: bool = True,
                   number_style: str = "arabic") -> None:
    """根据 CHAPTER / VOLUME 块把文档分章、分卷。

    number_style: arabic / chinese / keep

    v1.8.0：
    * 裸数字正文行（如 "9"）在编号衔接时提升为章节；
    * 补充章（第N章（补）/补更/重发…）并入同编号主章，不再多计一章；
    * 归一化标题回写到章节/卷标题块，正文与目录编号一致。
    """
    def _use_cn_for(txt: str) -> bool:
        if number_style == "chinese":
            return True
        if number_style == "keep":
            return bool(re.match(r"^\s*第\s*[零〇一二两三四五六七八九十百千万]+", txt or ""))
        return False

    # 预处理：裸数字正文行 → 章节（仅当编号与上一章衔接，避免把页码/年份当章节）
    if auto_split:
        last_num = 0
        for b in doc.blocks:
            if b.kind == BlockKind.CHAPTER:
                _, num = parse_chapter_number(b.text)
                if num:
                    last_num = num
            elif b.kind == BlockKind.BODY:
                t = b.text.strip()
                if re.fullmatch(r"[0-9]{1,4}", t):
                    n = int(t)
                    if last_num and n == last_num + 1:
                        b.kind = BlockKind.CHAPTER

    chapters: List[Chapter] = []
    volumes: List[Volume] = []
    cur_chapter: Optional[Chapter] = None
    cur_volume: Optional[Volume] = None
    chapter_idx = 0
    volume_idx = 0
    pending_chapter_blocks: List[TextBlock] = []
    supp_pairs: List[tuple] = []          # (补充章, 其标题块)

    def flush():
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
            vtitle = normalize_volume_title(b.text, _use_cn_for(b.text))
            if normalize_titles:
                b.text = vtitle
            cur_volume = Volume(index=volume_idx, title=vtitle, raw_title=b.text)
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
            title = normalize_chapter_title(b.text, _use_cn_for(b.text)) if normalize_titles else b.text.strip()
            cur_chapter = Chapter(
                index=chapter_idx, number=raw_num,
                number_normalized=num or 0,
                title=title, raw_title=b.text.strip(),
                flags=[],
            )
            if _RE_SUPP.search(b.text):
                supp_pairs.append((cur_chapter, b))
            if normalize_titles:
                b.text = title          # 标题块回写归一化标题，正文与目录一致
            b.chapter_index = chapter_idx
            b.volume_index = cur_volume.index
            chapter_idx += 1
            continue
        if cur_chapter is None:
            if not b.text.strip():
                # 卷首空白块不建「卷首」章
                b.chapter_index = -1
                b.volume_index = cur_volume.index if cur_volume else -1
                continue
            if b.kind in (BlockKind.TITLE, BlockKind.AUTHOR, BlockKind.INTRO,
                          BlockKind.META, BlockKind.TOC):
                # 卷首元数据/目录/书名页不属于正文，不创建「卷首」章节
                b.chapter_index = -1
                b.volume_index = cur_volume.index if cur_volume else -1
                continue
            if b.kind == BlockKind.BODY:
                _t = b.text.strip()
                # 卷首页：书名行（短、无句末标点）或「作者：/简介：」等键值行，不算正文章节
                _front = (re.match(r"^(书名|作者|著者|author|简介|内容简介|内容提要|摘要|"
                                   r"更新时间|字数|标签|出版社|语言)\s*[:：]", _t, re.I)
                          or (len(_t) <= 20 and not re.search(r"[。！？；，,.!?;]", _t)))
                if _front:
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

    # 补充章合并：与同编号主章合并（正文保留、不新增章、标题行移除）
    if auto_split and supp_pairs:
        by_num: Dict[int, Chapter] = {}
        for c in chapters:
            by_num.setdefault(c.number_normalized, c)
        merged_ids = set()
        merged_old = set()
        for c, tblock in supp_pairs:
            base = by_num.get(c.number_normalized)
            if base is not None and base is not c:
                base.blocks.extend(c.blocks)
                for bb in c.blocks:
                    bb.chapter_index = base.index
                base.word_count += c.word_count
                merged_ids.add(id(c))
                merged_old.add(c.index)
                doc.blocks = [bb for bb in doc.blocks if bb is not tblock]
            else:
                c.flags.append("supplement")
        if merged_ids:
            doc.chapters = [c for c in chapters if id(c) not in merged_ids]
            remap = {}
            for new_idx, c in enumerate(doc.chapters):
                if c.index != new_idx:
                    remap[c.index] = new_idx
                    c.index = new_idx
            for b in doc.blocks:
                if b.chapter_index in remap:
                    b.chapter_index = remap[b.chapter_index]
            for v in doc.volumes:
                v.chapters = [ci for ci in v.chapters if ci not in merged_old]
                v.chapters = [remap.get(ci, ci) for ci in v.chapters]

    sync_chapters(doc)
    doc.report.chapter_stats = {
        "chapter_count": len(doc.chapters),
        "volume_count": len(doc.volumes),
        "total_words": sum(c.word_count for c in doc.chapters),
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


# ------------------------------------------------------------------ 标题优化

# 常见站点/广告噪声词（用于识别标题中的推广尾巴与括号注水）
_TITLE_NOISE_WORDS = (
    r"www\.|https?://|\.com\b|\.net\b|\.org\b|\.cn\b|笔趣阁|小说网|文学网|中文网|"
    r"阅读网|全书网|最新章节|全文阅读|全文下载|无弹窗|手机阅读|免费阅读|"
    r"TXT下载|全集下载|收藏本站|加入书签|推荐票|月票|首发|完结"
)
_TITLE_NOISE = re.compile(_TITLE_NOISE_WORDS, re.I)


def optimize_title(text: str) -> str:
    """优化书名/文档标题：去掉站点名、广告括号、推广尾巴与多余空白。

    只处理标题本身，不改动正文；对没有噪声的标题保持原样。
    """
    if not text:
        return text
    s = text.strip()
    # 1) 去掉包含噪声词的括号片段：【...】[...](...)（...）
    for pat in (
        r"【[^】]*" + _TITLE_NOISE_WORDS + r"[^】]*】",
        r"\[[^\]]*" + _TITLE_NOISE_WORDS + r"[^\]]*\]",
        r"（[^）]*" + _TITLE_NOISE_WORDS + r"[^）]*）",
        r"\([^)]*" + _TITLE_NOISE_WORDS + r"[^)]*\)",
    ):
        s = re.sub(pat, "", s, flags=re.I)
    # 2) 去掉分隔符后面的站点尾巴：书名 - xxx小说网 / 书名_www.xxx.com
    s = re.sub(
        r"\s*[-_|—–~·:：]\s*[^-_|—–~·:：]*" + _TITLE_NOISE_WORDS + r"[^-_|—–~·:：]*$",
        "", s, flags=re.I)
    # 3) 去掉首尾装饰符号与书名号
    s = s.strip(" \t\r\n《》<>\"'“”‘’·•")
    # 4) 压缩连续空白
    s = re.sub(r"\s+", " ", s).strip()
    return s or text.strip()


_WIN_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(name: str, fallback: str = "文本") -> str:
    """把标题清洗为可用的文件名（去掉系统非法字符）。"""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip())
    s = s.strip(" ._-")
    if len(s) > 80:
        s = s[:80].rstrip(" ._-")
    if not s:
        return fallback
    # Windows 保留设备名（CON/NUL/COM1…）无法创建普通文件，补下划线规避
    if s.split(".", 1)[0].strip().upper() in _WIN_RESERVED:
        s += "_"
    return s


# 输出文件名模板可用变量
NAME_TEMPLATE_VARS = ("书名", "作者", "原文件名", "章节", "章节数", "日期")


def render_name_template(template: str, *, title: str = "", author: str = "",
                         source_stem: str = "", chapter: str = "",
                         chapter_count: int = 0) -> str:
    """根据模板生成输出相对路径（支持 `/` 或 `\\` 创建子目录）。

    变量：{书名} {作者} {原文件名} {章节} {章节数} {日期}
    - 变量值为空时该段自动省略（如无作者则 {书名}-{作者} → 书名），不会出现「未知作者」；
    - 分隔符收拢为单个 `-`，首尾多余分隔符剔除；
    - 未知变量会被清除；每个路径片段都会做文件名安全清洗。
    """
    tpl = (template or "").strip()
    if not tpl:
        return source_stem
    values = {
        "书名": (title or source_stem or "未命名").strip(),
        "作者": (author or "").strip(),
        "原文件名": (source_stem or "未命名").strip(),
        "章节": (chapter or "").strip(),
        "章节数": f"{chapter_count}章" if chapter_count else "",
        "日期": time.strftime("%Y%m%d"),
    }
    # v1.8.0：先按模板自身的路径分隔符切段，再在段内替换变量 ——
    # 变量值（书名/章节标题等）里出现的 / \ 会被 sanitize_filename 替换为 _，
    # 不会再被误当作子目录切分（如书名 "123/45678" → 单个文件 123_45678）。
    parts: List[str] = []
    # 单次正则替换：避免变量值里本身带 {作者} 之类文本被二次展开，未知占位符替换为空
    _ph = re.compile(r"\{([^{}]*)\}")
    for seg in re.split(r"[\\/]+", tpl):
        if not seg:
            continue
        seg = _ph.sub(lambda m: values.get(m.group(1), ""), seg)
        # 分隔符收拢：连续/带空白的 - _ — – 折叠为单个 -；首尾多余分隔符剔除
        seg = re.sub(r"\s*[-_—–]+\s*", "-", seg)
        seg = seg.strip().strip("-_. ")
        if not seg:
            continue
        safe = sanitize_filename(seg, "")
        if safe:
            parts.append(safe)
    if not parts:
        return source_stem
    return os.path.join(*parts)

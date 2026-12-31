# -*- coding: utf-8 -*-
"""OCR 与乱码修复：常见 OCR 错字表、中文标点误识别修复、全半角修复、
断行合并、段首缩进修复、乱码检测、繁简混用检测与统一转换。

注意：小说正文的纠错要谨慎，纠错表采用「词组级」替换而非单字替换，
避免把正常行文中的常用字误改（例如 人/入、未/末、体/休 等形近字）。
并提供"保护模式"跳过白名单专名与引号内对话的激进改写。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Set, Tuple

from .models import BlockKind, Document, Hit, HitAction, Issue, TextBlock

# ------------------------------------------------------------------ 纠错词表
# 单字对换（如 人↔入）在正常文本上会造成大面积误伤，因此只保留「错误词组」到
# 「正确词组」的单向映射：只有出现明确的错误词组时才修正，既能覆盖 OCR 常见
# 形近/同音误识，也不会破坏正常行文。

OCR_PHRASE_FIXES: Dict[str, str] = {
    # 己 / 已 / 巳
    "自已": "自己", "己经": "已经", "巳经": "已经", "己有": "已有", "己吃": "已吃",
    # 曰 / 日
    "今曰": "今日", "生曰": "生日", "节曰": "节日", "曰本": "日本", "曰常": "日常",
    "曰记": "日记", "曰期": "日期", "假曰": "假日", "平曰": "平日",
    # 入 / 人
    "进人": "进入", "加人": "加入", "出人": "出入", "投人": "投入", "深人": "深入",
    "收人": "收入", "输人": "输入", "融人": "融入", "切人": "切入", "陷人": "陷入",
    # 末 / 未
    "周未": "周末", "期未": "期末", "年未": "年末", "月未": "月末", "粉未": "粉末",
    "泡未": "泡沫", "末来": "未来",
    # 体 / 休
    "身休": "身体", "具休": "具体", "整休": "整体", "团休": "团体", "集休": "集体",
    "媒休": "媒体", "休验": "体验", "休现": "体现", "休会": "体会", "休力": "体力",
    # 候 / 侯
    "时侯": "时候", "问侯": "问候", "等侯": "等候", "侯车": "候车",
    # 崇 / 祟
    "鬼鬼崇崇": "鬼鬼祟祟", "作崇": "作祟",
    # 其它常见 OCR 误识
    "按耐": "按捺", "好象": "好像", "图象": "图像", "录象": "录像",
    "松驰": "松弛", "震憾": "震撼", "气慨": "气概", "脉博": "脉搏",
}

# 常见错别字（用于 grammar 规则，可被白名单/对话保护跳过）
COMMON_TYPO_FIXES: Dict[str, str] = {
    "安份": "安分", "按装": "安装", "甘败下风": "甘拜下风", "自抱自弃": "自暴自弃",
    "针贬": "针砭", "一愁莫展": "一筹莫展", "穿流不息": "川流不息", "精萃": "精粹",
    "重迭": "重叠", "渡假": "度假", "防碍": "妨碍", "幅射": "辐射",
    "不径而走": "不胫而走", "不落巢臼": "不落窠臼", "再接再励": "再接再厉",
    "谈笑风声": "谈笑风生", "变本加利": "变本加厉", "走头无路": "走投无路",
    "一如继往": "一如既往", "世外桃园": "世外桃源", "出奇不意": "出其不意",
    "额首称庆": "额手称庆", "耳儒目染": "耳濡目染", "蜂涌而至": "蜂拥而至",
    "汗流夹背": "汗流浃背", "和霭可亲": "和蔼可亲", "病入膏盲": "病入膏肓",
    "迫不急待": "迫不及待", "既使": "即使", "既便": "即便", "既将": "即将",
    "即然": "既然", "在见": "再见", "在次": "再次", "在说": "再说",
    "做为": "作为", "做用": "作用", "做者": "作者", "佩带": "佩戴",
    "带帽子": "戴帽子",
}

# 竖排标点 → 横排
VERTICAL_PUNCT = {"．": "。", "、": "，", "「": "“", "」": "”", "『": "‘", "』": "’"}

# 对话引号区间（用于保护引号内的口语/方言/对话，避免被激进改写）
_DIALOGUE_RE = re.compile(
    r"“[^”]{0,2000}”|\"[^\"]{0,2000}\"|「[^」]{0,2000}」|『[^』]{0,2000}』"
)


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


# ------------------------------------------------------------------ 标点修复

def fix_ocr_punctuation(s: str) -> str:
    """OCR 常见标点误识别修复（保守、高置信度）。

    只处理高置信问题：标点前后的多余空格、重复的中文逗号/句号。
    引号配对、省略号、破折号等统一在排版层完成。
    """
    # 汉字与中文标点之间多余空格
    s = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+([，。！？；：、])", r"\1", s)
    s = re.sub(r"([《【（])[ \t]+(?=[\u4e00-\u9fff])", r"\1", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+([》】）])", r"\1", s)
    # 中文标点之后紧跟汉字时的多余空格
    s = re.sub(r"([，。！？；：、])[ \t]+(?=[\u4e00-\u9fff“”‘’])", r"\1", s)
    # OCR 重复标点（仅压缩中文逗号/句号的重复，保留 ！！！/？？？ 的强调）
    s = re.sub(r"，{2,}", "，", s)
    s = re.sub(r"。{2,}", "。", s)
    # 顿号误识别为逗号的情况（并列短词之间）不做激进处理
    return s


# ------------------------------------------------------------------ 乱码检测

# 连续异常字符：私用区、代理区、控制字符等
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
    """单块乱码判定（用于报告标记）。"""
    if not text:
        return False
    if "\ufffd" in text and text.count("\ufffd") > len(text) * 0.05:
        return True
    return garble_rate(text) > 0.15


def is_severely_garbled(text: str) -> bool:
    """严重乱码判定（用于整块剔除，阈值高于 looks_garbled）。"""
    if not text:
        return False
    if "\ufffd" in text and text.count("\ufffd") >= max(2, len(text) * 0.15):
        return True
    return garble_rate(text) > 0.45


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


# ------------------------------------------------------------------ 词组替换

def _replace_phrases(text: str, mapping: Dict[str, str]) -> Tuple[str, List[Tuple[str, str, int]]]:
    """按词组表替换，返回 (新文本, [(错误词, 正确词, 次数)])。"""
    changes: List[Tuple[str, str, int]] = []
    for wrong, right in mapping.items():
        if wrong and wrong in text:
            count = text.count(wrong)
            text = text.replace(wrong, right)
            changes.append((wrong, right, count))
    return text, changes


def _replace_phrases_protected(text: str, mapping: Dict[str, str],
                               protect_dialogue: bool) -> Tuple[str, List[Tuple[str, str, int]]]:
    """带对话保护的词组替换：protect_dialogue=True 时跳过引号内区间。"""
    if not protect_dialogue:
        return _replace_phrases(text, mapping)
    out: List[str] = []
    changes: List[Tuple[str, str, int]] = []
    pos = 0
    for m in _DIALOGUE_RE.finditer(text):
        if m.start() > pos:
            seg, ch = _replace_phrases(text[pos:m.start()], mapping)
            out.append(seg)
            changes.extend(ch)
        out.append(m.group(0))  # 引号内对话原样保留
        pos = m.end()
    if pos < len(text):
        seg, ch = _replace_phrases(text[pos:], mapping)
        out.append(seg)
        changes.extend(ch)
    return "".join(out), changes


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


# ------------------------------------------------------------------ 语言规范化

_CASE_SENT_END = "。！？.!?…"


def normalize_english_case(text: str, mode: str = "keep") -> str:
    """英文大小写策略：keep / lower / upper / sentence / title。"""
    if mode == "keep" or not text:
        return text
    if mode == "lower":
        return text.lower()
    if mode == "upper":
        return text.upper()
    if mode == "sentence":
        out: List[str] = []
        cap = True
        for ch in text:
            if cap and ch.isalpha():
                out.append(ch.upper())
                cap = False
                continue
            out.append(ch)
            if ch in _CASE_SENT_END:
                cap = True
            elif not ch.isspace() and ch not in "\"'“”‘’（）()【】[]《》":
                cap = False
        return "".join(out)
    if mode == "title":
        out_t: List[str] = []
        word_start = True
        for ch in text:
            if ch.isalpha():
                out_t.append(ch.upper() if word_start else ch.lower())
                word_start = False
            else:
                out_t.append(ch)
                if ch in " \t\r\n-—":
                    word_start = True
        return "".join(out_t)
    return text


_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９％", "0123456789%")


def normalize_numbers(text: str) -> str:
    """数字/符号格式统一（保守）：全角数字→半角、％→%、数值与百分号间去空格。"""
    s = text.translate(_FULLWIDTH_DIGITS)
    s = re.sub(r"(\d)[ \t]+%", r"\1%", s)
    return s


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
                    remove_garbled: bool = False,
                    mark_only: bool = False) -> List[Hit]:
    """执行 OCR 与乱码修复。返回命中记录。"""
    protected = protected or set()
    hits: List[Hit] = []
    new_blocks: List[TextBlock] = []

    for bi, b in enumerate(doc.blocks):
        if b.meta.get("table"):
            # Markdown 表格：列结构 / 对齐依赖原始空白，不参与 OCR 修复与行合并
            new_blocks.append(b)
            continue
        if b.kind in (BlockKind.TITLE, BlockKind.VOLUME, BlockKind.CHAPTER, BlockKind.TOC,
                 BlockKind.META, BlockKind.INTRO, BlockKind.AUTHOR):
            # 标题/卷名/章名/目录不参与 OCR 字符修复，但繁简转换对标题同样生效
            if convert in ("t2s", "s2t", "s2tw", "tw2s"):
                converted = convert_chinese(b.text, convert, protected if protected else None)
                if converted != b.text:
                    hits.append(Hit("convert_chinese", HitAction.REPLACE, bi, 0, 0,
                                    convert, "", context=b.text[:60], line=b.line))
                    if not mark_only:
                        new_blocks.append(b.clone(text=converted))
                        continue
            new_blocks.append(b)
            continue
        cur = b.text
        original = cur

        # 乱码块：标记；严重乱码在启用时整块剔除
        severely = False
        if looks_garbled(cur):
            severely = is_severely_garbled(cur)
            hits.append(Hit("garbled_block", HitAction.REPLACE, bi, 0, len(cur),
                            cur[:80], context=cur[:80], line=b.line, page=b.page))
            doc.report.quality.issues.append(
                Issue("mojibake", "warning", "疑似乱码段落", location=f"block#{bi}"))
        if severely and remove_garbled:
            hits.append(Hit("garbled_remove", HitAction.REMOVE, bi, 0, len(cur),
                            cur[:80], context=cur[:80], line=b.line, page=b.page))
            if not mark_only:
                continue

        if enable_ocr_chars and not _protected_text(cur, protected):
            fixed, changes = _replace_phrases_protected(
                cur, OCR_PHRASE_FIXES, protect_dialogue)
            for wrong, right, count in changes:
                hits.append(Hit("ocr_char", HitAction.REPLACE, bi, 0, 0, wrong, right,
                                context=f"{wrong} → {right}（{count} 处）", line=b.line))
            if fixed != cur:
                cur = fixed

        if enable_punct:
            fixed_p = fix_ocr_punctuation(cur)
            if fixed_p != cur:
                hits.append(Hit("punct_ocr", HitAction.REPLACE, bi, 0, 0, cur[:40], fixed_p[:40],
                                context=cur[:60], line=b.line))
                if not mark_only:
                    cur = fixed_p

        if enable_fullwidth and not _protected_text(cur, protected):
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
            if fixed != cur:
                hits.append(Hit("fix_indent", HitAction.REPLACE, bi, 0, 0, "缩进", "统一",
                                context=cur[:60], line=b.line))
                if not mark_only:
                    cur = fixed

        if mark_only:
            # 干跑模式：不修改正文，保留原块
            new_blocks.append(b)
        else:
            new_blocks.append(b.clone(text=cur) if cur != original else b)
    doc.blocks = new_blocks
    doc.report.hits.extend(hits)
    doc.report.quality.stats["garble_rate"] = garble_rate(doc.full_text()[:100000])
    return hits


def apply_language_rules(doc: Document,
                         case_mode: str = "keep",
                         fix_numbers: bool = False,
                         fix_typos: bool = False,
                         protected: Optional[Set[str]] = None,
                         protect_dialogue: bool = True,
                         mark_only: bool = False) -> List[Hit]:
    """语言规范化：英文大小写、数字格式、常见错别字（白名单+对话保护）。"""
    protected = protected or set()
    hits: List[Hit] = []
    if case_mode == "keep" and not fix_numbers and not fix_typos:
        return hits
    new_blocks: List[TextBlock] = []
    for bi, b in enumerate(doc.blocks):
        if b.kind in (BlockKind.TITLE, BlockKind.VOLUME, BlockKind.CHAPTER, BlockKind.TOC) \
                or b.meta.get("table"):
            new_blocks.append(b)
            continue
        cur = b.text
        original = cur
        if _protected_text(cur, protected):
            new_blocks.append(b)
            continue

        if case_mode != "keep" and re.search(r"[A-Za-z]", cur):
            fixed = normalize_english_case(cur, case_mode)
            if fixed != cur:
                hits.append(Hit("case", HitAction.REPLACE, bi, 0, 0, cur[:40], fixed[:40],
                                context=cur[:60], line=b.line))
                if not mark_only:
                    cur = fixed

        if fix_numbers:
            fixed = normalize_numbers(cur)
            if fixed != cur:
                hits.append(Hit("number", HitAction.REPLACE, bi, 0, 0, cur[:40], fixed[:40],
                                context=cur[:60], line=b.line))
                if not mark_only:
                    cur = fixed

        if fix_typos:
            fixed, changes = _replace_phrases_protected(cur, COMMON_TYPO_FIXES, protect_dialogue)
            for wrong, right, count in changes:
                hits.append(Hit("grammar", HitAction.REPLACE, bi, 0, 0, wrong, right,
                                context=f"{wrong} → {right}（{count} 处）", line=b.line))
            if fixed != cur:
                if not mark_only:
                    cur = fixed

        if mark_only:
            new_blocks.append(b)
        else:
            new_blocks.append(b.clone(text=cur) if cur != original else b)
    doc.blocks = new_blocks
    doc.report.hits.extend(hits)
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
        cur, _ = _replace_phrases_protected(cur, OCR_PHRASE_FIXES, True)
    if enable_punct:
        cur = fix_ocr_punctuation(cur)
    if enable_fw:
        cur = fix_fullwidth_for_cn(cur)
    if merge:
        cur = merge_broken_lines(cur)
    if convert in ("t2s", "s2t", "s2tw", "tw2s"):
        cur = convert_chinese(cur, convert)
    return cur, []

# -*- coding: utf-8 -*-
"""噪声剥离（小说专用）：盗版水印/网址/QQ群/公众号/广告语、作者话、
页眉页脚页码、重复广告段落、防盗章提示、HTML/脚本/隐藏字符、重复行列章。

支持：白名单保护（命中白名单的文本跳过规则）、单独提取作者话/广告/注释。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from .models import BlockKind, Document, Hit, HitAction, TextBlock

# ------------------------------------------------------------------ 噪声规则库

# 每条规则：(名称, 正则, 替换模板, 是否单独提取)
class _Rule:
    __slots__ = ("name", "pattern", "replacement", "extract", "flags", "dialogue_safe")

    def __init__(self, name, pattern, replacement="", extract="", flags=0,
                 dialogue_safe=False):
        self.name = name
        self.pattern = re.compile(pattern, flags)
        self.replacement = replacement
        self.extract = extract
        # dialogue_safe=True：匹配位于成对引号（台词）内时跳过，避免误伤角色对话
        self.dialogue_safe = dialogue_safe


# URL / 水印尾部允许的字符：不含空白及常见中英文标点、引号（R-02/R-03）。
# 中文逗号/句号不是 \s，旧写法 [^\s<>]{2,} / \S{0,30} 会把后文正文一并吞掉。
_URL_TAIL = r"[^\s<>，。！？；：、\x27\x22“”‘’()（）【】\[\]]"

# 引号内台词区间（单/双/中英文成对引号）；仅用于 dialogue_safe 规则
_QUOTE_PAIRS = (("\x27", "\x27"), ("\x22", "\x22"), ("“", "”"), ("‘", "’"))

# 与正文同形的水印前缀：仅此分支在引号内受台词保护；
# "最新网址/请收藏/免费阅读"等明确广告词即使在引号内也照常清除，避免真广告漏清。
_AMBIGUOUS_WATERMARK_RE = re.compile(r"本(?:书|站|章节).{0,12}(?:由|来自|出自)", re.I)


def _dialogue_spans(text: str) -> List[Tuple[int, int]]:
    """返回成对引号覆盖的 [start, end) 区间。"""
    spans: List[Tuple[int, int]] = []
    for op, cl in _QUOTE_PAIRS:
        i = 0
        while True:
            a = text.find(op, i)
            if a < 0:
                break
            b = text.find(cl, a + len(op))
            if b < 0:
                break
            spans.append((a, b + len(cl)))
            i = b + len(cl)
    return spans


def _in_dialogue(start: int, end: int, spans: List[Tuple[int, int]]) -> bool:
    """匹配是否完整落在某个台词引号区间内。"""
    return any(a <= start and end <= b for a, b in spans)


def _strip_new_empty_quotes(before: str, after: str) -> str:
    """清除因删除广告子串而新产生的空成对引号（R-01：不留 '' / "" / “” / ‘’）。

    只删除本次清洗净增的空引号对，原文已有的空引号不动。
    """
    if after == before:
        return after
    for op, cl in _QUOTE_PAIRS:
        empty = op + cl
        extra = after.count(empty) - before.count(empty)
        while extra > 0:
            idx = after.find(empty)
            if idx < 0:
                break
            after = after[:idx] + after[idx + len(empty):]
            extra -= 1
    return after


def build_rules(enabled: Optional[Set[str]] = None) -> List[_Rule]:
    """构建噪声规则集。enabled 为 None 时全部启用。"""
    rules = [
        # --- 网址 / 域名 / 联系方式 ---
        # R-03：url 只删 url 本身，不吞标点后的正文
        _Rule("url", r"(?:https?://|www\.)" + _URL_TAIL + r"{2,}", "", flags=re.I),
        _Rule("domain", r"(?:[a-zA-Z0-9\u4e00-\u9fff-]+\.)+(?:com|cn|net|org|info|xyz|top|club|site|cc|me|io)\b", "", flags=re.I),
        _Rule("qq_group", r"(?:QQ群|QQ|扣扣|企鹅群)\s*[:：]?\s*[0-9]{5,12}", "", extract="ads"),
        _Rule("wechat", r"(?:微信|威信|V信|公众号|vx|WX|weixin)\s*[:：]?\s*[a-zA-Z0-9_-]{5,20}", "", extract="ads", flags=re.I),
        _Rule("email", r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b", ""),
        _Rule("telephone", r"(?<!\d)1[3-9]\d{9}(?!\d)", ""),
        # --- 盗版站点水印 ---
        # R-02：尾部只吃连续非标点 token，不跨中文标点/引号吞噬正文；
        #       "本(书|站|章节)…由/来自/出自"与正文同形，加 dialogue_safe 保护引号内台词。
        _Rule("pirate_watermark",
              r"(?:本(?:书|站|章节).{0,12}(?:由|来自|出自)|最新网址|请收藏|收藏网址|"
              r"免费阅读|无弹窗|全文阅读|手机阅读)" + _URL_TAIL + r"{0,30}",
              "", extract="ads", dialogue_safe=True),
        _Rule("watermark_suffix", r"[【\[]?[^】\]]{0,10}(?:小说网|文学网|书网|中文网|阅读网|pirate)[^】\]]{0,10}[】\]]?$", ""),
        # --- 求收藏 / 求票 / 作者话 ---
        _Rule("request_support",
              r"(?:求收藏|求月票|求推荐|求打赏|求订阅|求票|求追读|求评论|求鲜花|求评价票|"
              r"请支持正版|支持正版|订阅支持|感谢订阅|谢谢订阅|投月票|求自动订阅|求催更)"
              r"[，。！？\s,.!?]{0,3}", "", extract="ads"),
        _Rule("author_words",
              r"(?:作者有话说|作者的话|PS\s*[:：]?|P\.S\.?|附注)[:：]?[^\n]{0,200}|"
              r"感谢.{0,10}支持", "", extract="notes", flags=re.I),
        # --- 防盗 / 替换 / 缺章提示 ---
        _Rule("anti_piracy_notice",
              r"(?:防盗章|本章防盗.{0,20}|请\s*\d+\s*分钟[后再来看]|"
              r"本章为防盗|订阅后才能看|此章为替换章|本章内容重复|章节缺失占位|"
              r"请勿订阅本章|本章无需订阅)[^\n]{0,40}", "", extract="ads"),
        # 价格 / 充值 / 广告合作等站点价签行（整行删除）
        _Rule("price_info",
              r"(?:^|\n)\s*[（(]?\s*(?:价格|售价|单价|定价|折扣价|优惠价|原价|现价|"
              r"充值|广告|商务合作|广告合作)\s*[:：][^\n]{0,60}",
              "", flags=re.M, extract="ads"),
        # --- 乱码 / 隐藏字符 ---
        _Rule("zero_width", r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]", ""),
        _Rule("replacement_char", r"\ufffd{2,}", ""),
        _Rule("html_tag", r"<\s*/?\s*[a-zA-Z][^>]{0,200}>", ""),
        _Rule("script_block", r"(?is)<\s*(script|style|iframe|noscript)[^>]*>.*?<\s*/\s*\1\s*>", ""),
    ]
    if enabled is not None:
        rules = [r for r in rules if r.name in enabled]
    return rules


# 广告密度判定：短行 + 明显的广告关键词
AD_KEYWORDS = re.compile(
    r"(?:最新网址|请收藏|小说网|文学网|免费阅读|无弹窗|QQ群|公众号|微信|求收藏|求月票|"
    r"支持正版|防盗章|盗版|书友|书迷|加群|看小说|手机阅读|请记住|域名)", re.I)

# 用于"纯广告整删 vs 混合段保护"估算的强广告子串（与 build_rules 的规则同源；
# 避免在真删除前先动正文，仅用于估算剩余正文量）
_STRONG_AD_RE = re.compile(
    r"(?:https?://|www\.)" + _URL_TAIL + r"{2,}"
    r"|[a-zA-Z0-9\u4e00-\u9fff-]+\.(?:com|cn|net|org|info|xyz|top|club|site|cc|me|io)\b"
    r"|(?:QQ群|QQ|扣扣|企鹅群)\s*[:：]?\s*[0-9]{5,12}"
    r"|(?:微信|威信|V信|公众号|vx|WX|weixin)\s*[:：]?\s*[a-zA-Z0-9_-]{5,20}"
    r"|(?:求收藏|求月票|求推荐|求打赏|求订阅|求票|求追读|求评论|求鲜花|求评价票|"
    r"请支持正版|支持正版|订阅支持|感谢订阅|谢谢订阅|投月票|求自动订阅|求催更)[，。！？\s,.!?]{0,3}"
    r"|(?:本(?:书|站|章节).{0,12}(?:由|来自|出自)|最新网址|请收藏|收藏网址|"
    r"免费阅读|无弹窗|全文阅读|手机阅读)" + _URL_TAIL + r"{0,30}"
    r"|(?:加群|书友群|书迷群|读者群)\s*[:：]?\s*[0-9]{4,12}"
    r"|[【\[]?[^】\]]{0,10}(?:小说网|文学网|书网|中文网|阅读网)[^】\]]{0,10}[】\]]?$",
    re.I)


def _is_ad_paragraph(text: str) -> bool:
    """判定整段是否为广告（整段删除的候选）。

    策略（v1.4.6 起，实测修正）：
      * 先剥离强广告子串（url/公众号/求票/水印/群号等），估算剩余 "正文量"。
      * **剩余正文 >= 4 字**（去除标点空白后）→ 视为「正文 + 广告」混合段，
        **不整段删**，交由逐条规则仅删广告子串、保留正文（曾实测"萧炎进入了
        内门。求收藏！求月票！"整段被误删的正面前车）。
      * 剩余正文 < 4 字 → 纯广告段，整段删除。
    阈值说明：
      * 4 字下限：覆盖"嗯。""好的"等极短正文保留；纯广告剥离后通常剩 0~2 个
        数字/符号，不会被误保护。
      * 设计原则：**宁可漏清、不误删正文**——凡是混有可读正文的段落一律不整段
        删，广告子串由逐条规则清理；该保守策略可能使少量纯广告句（如
        "支持他的作品吧，订阅支持。"）因含正文而被保留，属预期行为，不是缺陷。
      * len(s) > 200 或空行不做整删判定（沿用旧逻辑）。
    """
    s = text.strip()
    if not s or len(s) > 200:
        return False
    stripped = _STRONG_AD_RE.sub("", s)
    body = re.sub(r"[\s，。！？；：、,.!?;:：\"'“”‘’()（）[\]【】\-—_]+", "", stripped)
    if len(body) >= 4:
        return False  # 混合段：不整段删，交给逐条规则清广告子串
    return bool(AD_KEYWORDS.search(s))


def _protected(text: str, whitelist: Set[str]) -> bool:
    """白名单保护：文本中若包含白名单词条，则跳过清洗。"""
    if not whitelist:
        return False
    return any(w and w in text for w in whitelist)


def clean_document(doc: Document, rules: Optional[List[_Rule]] = None,
                   whitelist: Optional[Set[str]] = None,
                   custom_rules: Optional[List[tuple]] = None,
                   blacklist: Optional[List[str]] = None,
                   extract_notes: bool = True,
                   remove_duplicate_lines: bool = True,
                   remove_duplicate_paras: bool = True,
                   mark_only: bool = False) -> List[Hit]:
    """对文档执行噪声剥离。返回命中记录列表。

    custom_rules: [(name, compiled_pattern, replacement, enabled)]，来自规则引擎。
    blacklist: 需要直接从正文删除的词/短语列表。
    mark_only=True 时只报告、不修改（干跑）。
    """
    whitelist = whitelist or set()
    rules = rules if rules is not None else build_rules()
    custom_rules = custom_rules or []
    blacklist = [w for w in (blacklist or []) if w]
    hits: List[Hit] = []
    extracted: Dict[str, List[str]] = {"notes": [], "ads": [], "comments": []}

    new_blocks: List[TextBlock] = []
    for bi, b in enumerate(doc.blocks):
        text = b.text
        if b.meta.get("table"):
            # Markdown 表格：整块原样保留，规则清洗可能删掉单元格/竖线，破坏列结构
            new_blocks.append(b)
            continue
        if _protected(text, whitelist):
            new_blocks.append(b)
            continue
        # 广告段落整体判定
        if b.kind == BlockKind.BODY and _is_ad_paragraph(text):
            hits.append(Hit("ad_paragraph", HitAction.REMOVE, bi, 0, len(text),
                            text, context=text[:60], line=b.line, page=b.page))
            if extract_notes:
                extracted["ads"].append(text)
            if not mark_only:
                continue
        cur = text
        spans = _dialogue_spans(cur)
        for rule in rules:
            for m in list(rule.pattern.finditer(cur)):
                original = m.group(0)
                if not original:
                    continue
                # R-02：与正文同形的盗版水印模式（如"本书由…创作"）位于台词引号内时跳过，
                # 避免 "角色说：'这本书由我创作，请多指教。'" 被吞成 "角色说：'这"
                if (rule.dialogue_safe and _in_dialogue(m.start(), m.end(), spans)
                        and _AMBIGUOUS_WATERMARK_RE.match(original)):
                    continue
                repl = rule.replacement
                hits.append(Hit(
                    rule.name, HitAction.REMOVE if not rule.extract else HitAction.EXTRACT,
                    bi, m.start(), m.end(), original, repl,
                    context=cur[max(0, m.start() - 20):m.end() + 20],
                    line=b.line, page=b.page,
                ))
                if rule.extract and extract_notes:
                    extracted.setdefault(rule.extract, []).append(original)
                if not mark_only:
                    cur = cur.replace(original, repl)
        # 自定义正则规则（按编译顺序应用）
        for cr in custom_rules:
            try:
                name, pattern, repl = cr[0], cr[1], cr[2]
                enabled = cr[3] if len(cr) > 3 else True
            except Exception:
                continue
            if not enabled:
                continue
            try:
                matches = list(pattern.finditer(cur))
            except Exception:
                continue
            if not matches:
                continue
            for m in matches:
                original = m.group(0)
                if not original:
                    continue
                hits.append(Hit(name, HitAction.REPLACE, bi, m.start(), m.end(),
                                original, repl, context=cur[max(0, m.start() - 20):m.end() + 20],
                                line=b.line, page=b.page))
            if not mark_only:
                try:
                    cur = pattern.sub(repl, cur)
                except Exception:
                    pass
        # 黑名单词条：直接删除
        for word in blacklist:
            if word in cur:
                cnt = cur.count(word)
                hits.append(Hit("blacklist", HitAction.REMOVE, bi, 0, 0, word, "",
                                context=f"删除 {cnt} 处: 「{word}」", line=b.line, page=b.page))
                if not mark_only:
                    cur = cur.replace(word, "")
                else:
                    # 干跑：记录一次就够，不重复统计
                    pass
        # R-01：广告子串被删后若引号内变空，连同空引号一起清除，不留 '' / "" / “”
        if not mark_only:
            cur = _strip_new_empty_quotes(text, cur)
        if not mark_only and b.kind == BlockKind.BODY and text.strip() and not cur.strip():
            # 整块内容被清除（价格/广告/水印行）→ 移除该块，不留空行
            continue
        if cur != text or mark_only:
            new_blocks.append(b.clone(text=cur))
        else:
            new_blocks.append(b)
    doc.blocks = new_blocks

    # 重复行 / 重复段落去除
    if remove_duplicate_paras and not mark_only:
        seen: Set[str] = set()
        kept: List[TextBlock] = []
        for bi, b in enumerate(doc.blocks):
            if b.kind != BlockKind.BODY or b.meta.get("table"):
                kept.append(b)
                continue
            key = re.sub(r"\s+", "", b.text)
            if len(key) >= 12 and key in seen:
                hits.append(Hit("duplicate_paragraph", HitAction.REMOVE, bi, 0, len(b.text),
                                b.text[:80], context=b.text[:60], line=b.line))
                extracted.setdefault("duplicates", []).append(b.text)
                continue
            seen.add(key)
            kept.append(b)
        doc.blocks = kept

    if remove_duplicate_lines and not mark_only:
        kept2: List[TextBlock] = []
        last_line = ""
        last_kind = None
        for bi, b in enumerate(doc.blocks):
            s = b.text.strip()
            if b.meta.get("table"):
                kept2.append(b)
                last_line, last_kind = s, b.kind
                continue
            if b.kind == BlockKind.BODY and s and s == last_line and b.kind == last_kind:
                hits.append(Hit("duplicate_line", HitAction.REMOVE, bi, 0, len(s), s,
                                context=s[:60], line=b.line))
                continue
            kept2.append(b)
            last_line = s
            last_kind = b.kind
        doc.blocks = kept2

    doc.report.hits.extend(hits)
    doc.report.extracted.update({k: v for k, v in extracted.items() if v})
    doc.report.quality.stats["ad_hits"] = len([h for h in hits if h.rule in ("ad_paragraph", "request_support")])
    return hits


def clean_text_string(text: str, rules: Optional[List[_Rule]] = None,
                      whitelist: Optional[Set[str]] = None) -> Tuple[str, List[Hit]]:
    """对纯文本字符串执行噪声剥离（供预览/单文件快速清洗）。"""
    whitelist = whitelist or set()
    rules = rules if rules is not None else build_rules()
    hits: List[Hit] = []
    if _protected(text, whitelist):
        return text, hits
    cur = text
    spans = _dialogue_spans(cur)
    for rule in rules:
        for m in list(rule.pattern.finditer(cur)):
            original = m.group(0)
            if not original:
                continue
            if rule.dialogue_safe and _in_dialogue(m.start(), m.end(), spans):
                continue
            hits.append(Hit(rule.name, HitAction.REPLACE, 0, m.start(), m.end(),
                            original, rule.replacement,
                            context=cur[max(0, m.start() - 20):m.end() + 20]))
            cur = cur.replace(original, rule.replacement)
    cur = _strip_new_empty_quotes(text, cur)
    return cur, hits

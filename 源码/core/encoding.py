# -*- coding: utf-8 -*-
"""编码检测与解码。

支持：UTF-8（含 BOM）、UTF-16（LE/BE，含 BOM）、GBK、GB18030、Big5。
策略：BOM 优先 → 字节特征统计 + charset-normalizer → 逐候选严格解码打分 → 回退。
"""

from __future__ import annotations

import codecs
import os
from typing import Iterator, Optional, Tuple

# 候选编码（按优先级）。BOM 已在 detect_bom 单独处理，这里不再列 utf-8-sig。
# GB18030 是 GBK 超集，放在 GBK 之前作为中文兜底。
CANDIDATES = ["utf-8", "utf-16", "utf-16-le", "utf-16-be",
              "gbk", "gb18030", "big5"]

# 常见中文字符用于打分（覆盖高频字，判定解码结果是否"像中文"）
_COMMON_CN = set("的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品活场车进行日期”）")


def detect_bom(data: bytes) -> Optional[str]:
    """根据 BOM 判断编码。4 字节 BOM 必须先于 2 字节判断（UTF-32-LE 以 FF FE 开头）。"""
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if data.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le"
    if data.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be"
    if data.startswith(b"\xff\xfe"):
        return "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return "utf-16-be"
    return None


def _score(text: str) -> float:
    """给解码结果打分：常见中文字比例 + 可读字符比例 - 替换符惩罚。"""
    if not text:
        return 0.0
    sample = text[:20000]
    n = len(sample)
    cn = sum(1 for c in sample if c in _COMMON_CN)
    readable = sum(1 for c in sample
                   if c.isprintable() or c in "\n\r\t")
    bad = sample.count("\ufffd")
    # 常见中文字占比权重最高；GBK 解码错时会出现生僻字，cn 比例骤降
    return (cn / n) * 100.0 + (readable / n) * 10.0 - bad * 5.0


def detect_encoding(data: bytes) -> Tuple[str, str]:
    """检测字节流编码。

    返回 (编码名, 解码后的文本)。编码名是实际用于解码的 codec 名。
    """
    if not data:
        return "utf-8", ""

    bom = detect_bom(data)
    if bom:
        try:
            # UTF-16 带 BOM 用 utf-16 codec 解码，消费 BOM（避免 \ufeff 残留进正文，
            # 影响随后基于行首正则的解析，如 markdown 标题 / 章节分类）。
            if bom in ("utf-16-le", "utf-16-be"):
                text16 = data.decode("utf-16", errors="replace")
                # H-02：\xff\xfe / \xfe\xff 也可能只是 UTF-8 正文的开头字节（假 BOM）。
                # 仅凭前缀就认定 UTF-16 会把整本 UTF-8 中文解成乱码；
                # 若去掉前 2 字节后 UTF-8 严格解码成功，则按解码质量裁决：
                # 只有当 UTF-16 结果显著更可读时才采信 BOM，否则判为假 BOM 走 UTF-8。
                # 真 UTF-16 BOM 的裸字节按 UTF-8 解会夹杂 NUL/不可读字符，得分远低于 UTF-16。
                try:
                    text8 = data[2:].decode("utf-8", errors="strict")
                except UnicodeDecodeError:
                    text8 = None
                if text8 is not None and _score(text8) >= _score(text16) - 1.0:
                    return "utf-8", text8
                return bom, text16
            text = data.decode(bom, errors="replace")
            return bom, text
        except Exception:
            pass

    # UTF-16 无 BOM：空字节呈规律性交替（偶数位或奇数位大量为 0）
    if len(data) >= 4:
        pairs = min(len(data) // 2, 2000)
        head = data[:pairs * 2]
        even_zero = sum(1 for i in range(0, len(head), 2) if head[i] == 0)
        odd_zero = sum(1 for i in range(1, len(head), 2) if head[i] == 0)
        ratio_even = even_zero / max(1, pairs)
        ratio_odd = odd_zero / max(1, pairs)
        if ratio_even > 0.85:
            try:
                return "utf-16-be", data.decode("utf-16-be", errors="replace")
            except Exception:
                pass
        if ratio_odd > 0.85:
            try:
                return "utf-16-le", data.decode("utf-16-le", errors="replace")
            except Exception:
                pass

    # 先尝试 charset-normalizer（若可用）
    external_guess = None
    try:
        from charset_normalizer import from_bytes
        match = from_bytes(data[:200000]).best()
        if match is not None and match.encoding:
            enc = match.encoding.lower().replace("_", "-")
            external_guess = enc
            if enc in ("utf-8", "ascii", "us-ascii"):
                external_guess = "utf-8"
            elif enc in ("gb18030", "gbk"):
                # 两者都可解码 GBK 文本时优先标为 GBK；真正的 GB18030 字符会用严格解码被选中
                external_guess = "gbk"
    except Exception:
        pass

    # 严格解码所有候选并按中文可读性打分
    best_enc, best_text, best_score = "utf-8", "", -1e9
    order = list(CANDIDATES)
    if external_guess and external_guess in order:
        order.remove(external_guess)
        order.insert(0, external_guess)

    for enc in order:
        try:
            text = data.decode(enc, errors="strict")
        except (UnicodeDecodeError, LookupError):
            # 严格失败时再试 replace，但打分会因替换符下降
            try:
                text = data.decode(enc, errors="replace")
            except Exception:
                continue
        s = _score(text)
        if s > best_score:
            best_enc, best_text, best_score = enc, text, s

    # 纯英文/ASCII 文本：打分都接近，优先 utf-8
    if best_score < 5.0:
        try:
            return "utf-8", data.decode("utf-8", errors="replace")
        except Exception:
            pass
    return best_enc, best_text


def decode_file(path: str) -> Tuple[str, str]:
    """读取文件并检测编码，返回 (编码名, 文本)。"""
    with open(path, "rb") as f:
        data = f.read()
    return detect_encoding(data)


def detect_file_encoding(path: str, sample_size: int = 262144) -> str:
    """仅读取文件头部样本检测编码（避免整本读入内存）。"""
    with open(path, "rb") as f:
        sample = f.read(sample_size)
    enc, _ = detect_encoding(sample)
    return enc


def iter_decoded_chunks(path: str, chunk_size: int = 65536
                        ) -> Iterator[Tuple[str, int, int, str]]:
    """流式解码文件：逐块产出 (文本块, 已读字节, 总字节, 编码名)。

    先读头部样本检测编码，再用增量解码器按块解码，内存占用只与块大小相关。
    """
    enc = detect_file_encoding(path)
    codec = enc
    with open(path, "rb") as f:
        head = f.read(4)
    # 带 BOM 的 UTF-16-LE/BE 用 utf-16 解码器消费 BOM，避免残留 \ufeff
    if enc == "utf-16-le" and head.startswith(b"\xff\xfe"):
        codec = "utf-16"
    elif enc == "utf-16-be" and head.startswith(b"\xfe\xff"):
        codec = "utf-16"
    try:
        decoder = codecs.getincrementaldecoder(codec)(errors="replace")
    except LookupError:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    total = os.path.getsize(path) or 1
    read = 0
    first = True
    # H-02：假 BOM（UTF-8 正文以 \xff\xfe / \xfe\xff 开头）在 detect_encoding 中按 UTF-8
    # 解码并丢弃伪 BOM 前缀；流式路径需同步跳过这 2 字节，避免 \ufffd\ufffd 残留正文开头。
    skip_fake_bom = (enc == "utf-8" and
                     (head.startswith(b"\xff\xfe") or head.startswith(b"\xfe\xff")))
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            raw_len = len(chunk)
            if skip_fake_bom:
                chunk = chunk[2:]
                skip_fake_bom = False
            read += raw_len
            text = decoder.decode(chunk)
            if not text:
                continue
            if first:
                first = False
                if text.startswith("\ufeff"):
                    text = text[1:]
            yield text, read, total, enc
        tail = decoder.decode(b"", final=True)
        if tail:
            yield tail, read, total, enc


def normalize_encoding_name(enc: str) -> str:
    """把内部 codec 名统一为展示名。"""
    mapping = {
        "utf-8-sig": "UTF-8 (BOM)", "utf-8": "UTF-8",
        "utf-16": "UTF-16 (BOM)", "utf-16-le": "UTF-16 LE",
        "utf-16-be": "UTF-16 BE", "gbk": "GBK", "gb18030": "GB18030",
        "big5": "Big5", "ascii": "ASCII",
    }
    return mapping.get(enc.lower(), enc.upper())

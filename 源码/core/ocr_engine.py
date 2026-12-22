# -*- coding: utf-8 -*-
"""OCR 引擎封装：RapidOCR（ONNXRuntime，纯离线、可打包）。

提供：
    * 单例惰性加载（首次使用时才加载模型，避免启动慢）
    * 图片 / PDF 页 OCR
    * 结果按阅读顺序排序（双栏/竖排启发式）
    * 与 parsers.parse_pdf 的 ocr_func 接口对接
"""

from __future__ import annotations

import io
import threading
from typing import List, Optional, Tuple

_engine = None
_lock = threading.Lock()
_init_error: Optional[str] = None


def get_engine():
    """获取 RapidOCR 单例（线程安全，惰性加载）。"""
    global _engine, _init_error
    if _engine is not None:
        return _engine
    with _lock:
        if _engine is not None:
            return _engine
        if _init_error is not None:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
        except Exception as e:
            _init_error = str(e)
            return None
    return _engine


def is_available() -> bool:
    """OCR 引擎是否可用。"""
    return get_engine() is not None


def ocr_image(image) -> List[str]:
    """OCR 一张图片（PIL.Image / numpy.ndarray / bytes / 路径）。返回文本行列表。"""
    engine = get_engine()
    if engine is None:
        return []
    try:
        result, _elapse = engine(image)
    except Exception:
        try:
            result = engine(image)[0]
        except Exception:
            return []
    if not result:
        return []
    # result: [[box, text, score], ...]
    items = []
    for item in result:
        try:
            box, text, score = item[0], item[1], item[2]
            if not text or float(score) < 0.5:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            items.append((min(xs), min(ys), str(text)))
        except Exception:
            continue
    if not items:
        return []
    # 判定双栏：x 分布是否明显分簇
    xs = sorted(x for x, _y, _t in items)
    if len(xs) >= 6:
        mid = xs[len(xs) // 2]
        left = [(y, t) for x, y, t in items if x <= mid]
        right = [(y, t) for x, y, t in items if x > mid]
        # 两栏都有足够内容才分栏
        if len(left) >= 3 and len(right) >= 3:
            left.sort(key=lambda p: p[0])
            right.sort(key=lambda p: p[0])
            return [t for _y, t in left] + [t for _y, t in right]
    items.sort(key=lambda p: (p[1], p[0]))
    return [t for _x, _y, t in items]


def ocr_pdf_page(page) -> List[str]:
    """OCR 一页 PDF：渲染为图片后识别。"""
    try:
        # PyMuPDF 优先（渲染快），回退 pypdf + PIL
        try:
            import fitz  # PyMuPDF
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            img_bytes = pix.tobytes("png")
            return ocr_image(img_bytes)
        except ImportError:
            pass
        # 回退：pypdf 页面无法直接渲染，返回空，由上层提示
        return []
    except Exception:
        return []


def ocr_pdf_path(path: str, dpi: int = 200, progress=None) -> List[str]:
    """对整份 PDF 做 OCR（需要 PyMuPDF 或 pdf2image）。返回全部文本行。"""
    try:
        import fitz
        doc = fitz.open(path)
        lines: List[str] = []
        total = len(doc)
        for i, page in enumerate(doc):
            pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72))
            lines.extend(ocr_image(pix.tobytes("png")))
            if progress:
                progress(i + 1, total)
        doc.close()
        return lines
    except ImportError:
        return []
    except Exception:
        return []

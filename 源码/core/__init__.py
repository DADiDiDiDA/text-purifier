# -*- coding: utf-8 -*-
"""文本净化器核心处理包。

模块职责：
    models      数据模型（章节、元数据、报告、命中记录）
    encoding    编码检测与解码
    parsers     多格式解析器（txt/docx/pdf/epub/html/md/json）
    structure   章节与结构识别、分章、编号修复
    cleaner     噪声剥离（小说专用）
    ocrfix      OCR 错字/标点/乱码修复
    formatter   排版与标点规范化
    rules       规则引擎、白名单、场景模板
    quality     去重与质量评估
    exporters   输出与报告
    ocr_engine  OCR 引擎封装（RapidOCR）
    batch       批量并发与断点续跑
    pipeline    处理流水线调度
"""

__version__ = "1.0.0"

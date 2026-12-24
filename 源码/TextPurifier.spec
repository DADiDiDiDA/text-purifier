# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 单文件打包配置（文本净化器）。

关键点：
    * RapidOCR 的 ONNX 模型与 onnxruntime DLL 必须随包收集（collect_all）。
    * PySide6 插件、ebooklib 模板、opencc 词表一并收集。
    * 单文件 exe，无控制台，UPX 压缩。
"""
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = []
binaries = []
hiddenimports = []

# --- OCR 引擎（含模型）---
for pkg in ("rapidocr_onnxruntime", "onnxruntime"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# --- 扫描 PDF 渲染（PyMuPDF / fitz）---
# v1.4.8：ocr_pdf_page() 用 fitz 渲染扫描 PDF 页面；不收集时打包后静默返回空。
for pkg in ("fitz", "pymupdf"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# --- 其它需要收集数据的库 ---
for pkg in ("ebooklib", "opencc", "chardet", "charset_normalizer", "bs4", "lxml"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass

# --- PySide6 插件 ---
hiddenimports += [
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtNetwork",
]

# --- 应用自身模块 ---
hiddenimports += [
    "core", "core.models", "core.encoding", "core.parsers", "core.structure",
    "core.cleaner", "core.ocrfix", "core.formatter", "core.rules",
    "core.quality", "core.exporters", "core.ocr_engine", "core.batch", "core.pipeline",
]

# 图标资源（ICO 供 exe/任务栏，PNG 供 QIcon 回退）
datas += [("assets/icon.ico", "assets"), ("assets/icon.png", "assets")]

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtQml",
              "matplotlib", "tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="文本净化器",
    icon=["assets/icon.ico"],
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=["onnxruntime.dll", "onnxruntime_providers_shared.dll"],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

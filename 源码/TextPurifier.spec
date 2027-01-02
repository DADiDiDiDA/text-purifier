# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 目录分发（onedir / standalone）打包配置（文本净化器）。

关键点：
    * RapidOCR 的 ONNX 模型与 onnxruntime DLL 必须随包收集（collect_all）。
    * PySide6 插件、ebooklib 模板、opencc 词表、PyMuPDF 渲染组件一并收集。
    * v1.8.1 起由 onefile 改为 onedir：产出 dist\\文本净化器\\文本净化器.exe +
      _internal\\（DLL / PYD / 模型 / assets）。启动时不再把压缩包解压到
      %TEMP%\\_MEIxxxx，消除每次启动的解压开销；部署时 exe 与 _internal\\
      必须保持同级（见 README「从源码运行 / 重新打包」）。
    * 不启用 UPX：避免加载 DLL 时二次解压，与「去掉启动解压开销」目标一致。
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
    "diag",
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

# --- onedir：exe 只含引导器与 PYZ，其余依赖交给 COLLECT 输出到 _internal\ ---
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="文本净化器",
    icon=["assets/icon.ico"],
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # v1.8.10：程序必须管理员运行——exe 清单要求提权（启动即弹 UAC），
    # 文件读写 / 批处理 / 进程清理等操作全部以管理员身份执行
    uac_admin=True,
    contents_directory="_internal",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="文本净化器",
)

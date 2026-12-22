# -*- coding: utf-8 -*-
"""文本净化器 · TextPurifier 主窗口与应用入口。

玻璃风格 UI（复用参考工具 theme/backdrop），功能：文件/文本处理、规则配置、
批量处理、报告中心、设置。核心处理由 core 包完成。
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
import threading
import time
import traceback

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThread, Signal, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QIcon, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QTextCursor)
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                               QSpinBox, QStackedWidget, QTextEdit, QVBoxLayout, QWidget)

import core.pipeline as pipeline_mod
from core.batch import BatchProcessor, scan_folder
from core.models import BlockKind
from core.parsers import SUPPORTED
from core.rules import SCENE_TEMPLATES, RuleSet
from theme import (THEME, build_qss, glyph_font, icon_font_family, GLYPH, qc, rgba,
                   btn_radius, PRESET_ORDER, PRESET_LABELS)
from backdrop import BACKDROP, paint_glass
from widgets import (Card, NavButton, ToggleSwitch, SegmentedControl, StatTile, Tag,
                     Toast, SectionHeading)

APP_NAME = "文本净化器"
APP_VERSION = "1.1.0"
CONFIG_DIR = "config"
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
OUTPUT_DIR = "输出"


def resource_path(rel: str) -> str:
    """兼容 PyInstaller 单文件模式的资源路径。"""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, rel)
    return os.path.abspath(rel)


def app_root() -> str:
    """可写的应用根目录：优先 exe 所在目录，不可写时回退 %APPDATA%。"""
    if getattr(sys, "frozen", False):
        root = os.path.dirname(sys.executable)
    else:
        root = os.path.dirname(os.path.abspath(__file__))
    try:
        test = os.path.join(root, ".write_test")
        with open(test, "w") as f:
            f.write("1")
        os.remove(test)
        return root
    except Exception:
        import tempfile
        fallback = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "TextPurifier")
        os.makedirs(fallback, exist_ok=True)
        return fallback


ROOT = app_root()
CONFIG_PATH = os.path.join(ROOT, CONFIG_PATH)
OUTPUT_DIR = os.path.join(ROOT, OUTPUT_DIR)


# ------------------------------------------------------------------ 亚克力模糊

class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]


def apply_acrylic(hwnd, enabled, tint_hex="#15171C", alpha=0xB4):
    try:
        c = QColor(tint_hex)
        abgr = (alpha << 24) | (c.blue() << 16) | (c.green() << 8) | c.red()
        accent = ACCENT_POLICY(3 if enabled else 1, 0, abgr, 0)
        data = WINDOWCOMPOSITIONATTRIBDATA(19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p),
                                           ctypes.sizeof(accent))
        ctypes.windll.user32.SetWindowCompositionAttribute(int(hwnd), ctypes.byref(data))
        return True
    except Exception:
        return False


def set_rounded_corners(hwnd):
    try:
        ctypes.windll.user32.SetWindowLongW(int(hwnd), -20, 0x00080000 | 0x00040000)
    except Exception:
        pass


# ------------------------------------------------------------------ 配置

DEFAULT_CONFIG = {
    "theme": {"preset": "acrylic", "mode": "auto", "blur": True},
    "processing": {
        "template": "webnovel",
        "output_formats": ["txt"],
        "save_original": False, "save_diff": False, "save_report": True,
        "save_extracted": True, "with_toc": False, "reading_layout": False,
        "use_ocr": True, "scene_style": "star", "max_workers": 4,
        "reading_layout": False, "dry_run": False,
        "whitelist": [], "blacklist": [], "custom_rules": [],
        "rule_overrides": {},
    },
    "geometry": {"width": 1180, "height": 780},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if not os.path.exists(CONFIG_PATH):
        return cfg
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user = json.load(f)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except Exception:
        bak = CONFIG_PATH + ".corrupt"
        try:
            os.replace(CONFIG_PATH, bak)
        except Exception:
            pass
    return cfg


def save_config(cfg):
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


# ------------------------------------------------------------------ 工作线程

class ProcessWorker(QThread):
    finished_ok = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)

    def __init__(self, path, options, rules, basename=None, text_content=None):
        super().__init__()
        self.path = path
        self.options = options
        self.rules = rules
        self.basename = basename
        self.text_content = text_content

    def run(self):
        try:
            p = pipeline_mod.Pipeline(self.options)
            p.set_rules(self.rules)
            if self.text_content is not None:
                doc = p.process_text(self.text_content, basename=self.basename or "文本")
            else:
                doc = p.process_file(self.path,
                                     progress=lambda c, t, s: self.progress.emit(c, t, s),
                                     basename=self.basename)
            self.finished_ok.emit(doc)
        except Exception as e:
            self.failed.emit(f"{e}\n{traceback.format_exc()}")


class BatchWorker(QThread):
    progress = Signal(int, int, str)
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, source_dir, options, rules_dict, max_workers, resume, recursive):
        super().__init__()
        self.source_dir = source_dir
        self.options = options
        self.rules_dict = rules_dict
        self.max_workers = max_workers
        self.resume = resume
        self.recursive = recursive
        self.processor = None

    def run(self):
        try:
            tasks = scan_folder(self.source_dir, recursive=self.recursive)
            state_path = os.path.join(ROOT, "config", "batch_state.json")
            log_path = os.path.join(ROOT, "config", "batch.log")

            def proc(task):
                rules = RuleSet.from_dict(self.rules_dict)
                out_dir = self.options.get("output_dir") or os.path.join(
                    os.path.dirname(task.path), "净化输出")
                p = pipeline_mod.Pipeline(dict(self.options, output_dir=out_dir))
                p.set_rules(rules)
                doc = p.process_file(task.path, basename=os.path.splitext(task.rel_path)[0])
                return doc.report.output_path or ""

            bp = BatchProcessor(proc, max_workers=self.max_workers,
                                state_path=state_path, log_path=log_path,
                                source_dir=self.source_dir)
            self.processor = bp
            results = bp.run(tasks, resume=self.resume,
                             progress=lambda d, t, name: self.progress.emit(d, t, name))
            self.finished_ok.emit({k: (v.status, v.error) for k, v in results.items()})
        except Exception as e:
            self.failed.emit(f"{e}\n{traceback.format_exc()}")


# ------------------------------------------------------------------ 无边框窗口按钮

class WinBtn(QPushButton):
    def __init__(self, glyph, parent=None, kind="normal"):
        super().__init__(glyph, parent)
        self.setFont(glyph_font(12))
        self.setFixedSize(38, 34)
        self.setCursor(Qt.ArrowCursor)
        self._kind = kind
        self.setObjectName("winbtn")
        self._apply_style()

    def _apply_style(self, hover=False):
        p = THEME.p
        if hover:
            bg = rgba(p.danger, 0.85) if self._kind == "close" else rgba(p.text, 0.10)
            fg = "#FFFFFF" if self._kind == "close" else p.text
        else:
            bg, fg = "transparent", p.text
        # 关键：全局 QPushButton 规则含 font-size，会覆盖 setFont 的字体族，
        # 导致 Segoe 图标码点渲染为空。必须在控件自身样式里显式声明 font-family。
        self.setStyleSheet(
            f'QPushButton#winbtn {{ background: {bg}; color: {fg}; '
            f'font-family: "{icon_font_family()}"; font-size: 12px; }}')

    def enterEvent(self, e):
        self._apply_style(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._apply_style()
        super().leaveEvent(e)


# ------------------------------------------------------------------ 主窗口

class MainWindow(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.worker = None
        self.batch_worker = None
        self.current_doc = None
        self.processed_count = 0
        self._drag_pos = None

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        w = cfg.get("geometry", {}).get("width", 1180)
        h = cfg.get("geometry", {}).get("height", 780)
        self.resize(w, h)
        self.setMinimumSize(980, 640)
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")

        # 应用主题
        t = cfg.get("theme", {})
        THEME.set_preset(t.get("preset", "acrylic"))
        THEME.set_mode(t.get("mode", "auto"))
        THEME.set_blur(t.get("blur", True))
        self.setStyleSheet(build_qss(THEME.p))

        self._build_ui()
        self._apply_window_effect()

    # ---------- 窗口效果 ----------
    def _apply_window_effect(self):
        hwnd = int(self.winId())
        set_rounded_corners(hwnd)
        apply_acrylic(hwnd, THEME.blur_active, THEME.p.bg, 0xB4)

    def paintEvent(self, event):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 16, 16)
        painter.setClipPath(path)
        pm = BACKDROP.render(p, self.size(), self.pos(), THEME.blur_active)
        painter.drawPixmap(0, 0, pm)
        # 渐变蒙层
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, qc(p.accent, 0.06 if p.dark else 0.04))
        g.setColorAt(1, qc(p.accent, 0))
        painter.fillPath(path, g)
        painter.setPen(QPen(qc(p.border, p.border_alpha), 1))
        painter.drawPath(path)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 44:
            self._drag_pos = e.globalPosition().toPoint() - self.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag_pos is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None
        super().mouseReleaseEvent(e)

    # ---------- UI 构建 ----------
    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 侧栏
        sidebar = QWidget()
        sidebar.setFixedWidth(208)
        sidebar.setObjectName("sidebar")
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(12, 14, 12, 12)
        sl.setSpacing(4)

        # 品牌
        brand = QLabel(f"  {GLYPH.get('brush', '')}  {APP_NAME}")
        brand.setFont(QFont("Microsoft YaHei UI", 15, QFont.Bold))
        brand.setStyleSheet(f"color: {THEME.p.text}; padding: 8px 4px 16px 4px;")
        sl.addWidget(brand)

        self.nav_buttons = []
        navs = [
            ("home", "处理中心", 0),
            ("settings", "规则配置", 1),
            ("apps", "批量处理", 2),
            ("history", "报告中心", 3),
            ("palette", "设置", 4),
        ]
        for glyph, text, idx in navs:
            b = NavButton(GLYPH.get(glyph, ""), text)
            b.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            sl.addWidget(b)
            self.nav_buttons.append(b)
        sl.addStretch(1)

        ver = QLabel(f"v{APP_VERSION} · 本地离线")
        ver.setStyleSheet(f"color: {THEME.p.text_muted}; font-size: 11px; padding: 8px 10px;")
        sl.addWidget(ver)

        root.addWidget(sidebar)

        # 内容区
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        # 顶栏
        topbar = QWidget()
        topbar.setFixedHeight(44)
        tl = QHBoxLayout(topbar)
        tl.setContentsMargins(18, 0, 12, 0)
        self.title_label = QLabel("处理中心")
        self.title_label.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {THEME.p.text};")
        tl.addWidget(self.title_label)
        tl.addStretch(1)
        btn_min = WinBtn(GLYPH.get("min", ""))
        btn_max = WinBtn(GLYPH.get("max", ""))
        btn_close = WinBtn(GLYPH.get("close", ""), kind="close")
        btn_min.clicked.connect(self.showMinimized)
        btn_max.clicked.connect(self._toggle_max)
        btn_close.clicked.connect(self.close)
        tl.addWidget(btn_min); tl.addWidget(btn_max); tl.addWidget(btn_close)
        cl.addWidget(topbar)

        # 页面栈
        self.stack = QStackedWidget()
        self.page_process = self._build_process_page()
        self.page_rules = self._build_rules_page()
        self.page_batch = self._build_batch_page()
        self.page_report = self._build_report_page()
        self.page_settings = self._build_settings_page()
        for pg in (self.page_process, self.page_rules, self.page_batch,
                   self.page_report, self.page_settings):
            self.stack.addWidget(pg)
        cl.addWidget(self.stack)
        root.addWidget(content, 1)

        self.nav_buttons[0].set_active(True)

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def switch_page(self, idx):
        for i, b in enumerate(self.nav_buttons):
            b.set_active(i == idx)
        self.stack.setCurrentIndex(idx)
        titles = ["处理中心", "规则配置", "批量处理", "报告中心", "设置"]
        self.title_label.setText(titles[idx])
        if idx == 3:
            self._refresh_report_page()

    # ---------- 页面1：处理中心 ----------
    def _build_process_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 14, 20, 20)
        lay.setSpacing(14)

        # 文件选择卡片
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(12)
        h = QHBoxLayout()
        h.addWidget(SectionHeading("① 选择文件 / 粘贴文本"))
        h.addStretch(1)
        cl.addLayout(h)

        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择 txt / docx / pdf / epub / html / md / json 文件…")
        self.path_edit.setReadOnly(True)
        row.addWidget(self.path_edit, 1)
        btn_file = QPushButton("选择文件")
        btn_file.setObjectName("soft")
        btn_file.clicked.connect(self._pick_file)
        row.addWidget(btn_file)
        btn_dir = QPushButton("选择文件夹")
        btn_dir.setObjectName("soft")
        btn_dir.clicked.connect(lambda: self._pick_file(folder=True))
        row.addWidget(btn_dir)
        cl.addLayout(row)

        # 模式切换
        self.mode_seg = SegmentedControl(["文件处理", "文本粘贴"])
        self.mode_seg.currentChanged.connect(self._on_mode_changed)
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.mode_seg)
        mode_row.addStretch(1)
        cl.addLayout(mode_row)

        self.text_input = QPlainTextEdit()
        self.text_input.setPlaceholderText("在此粘贴要净化的文本……")
        self.text_input.setMinimumHeight(120)
        self.text_input.setVisible(False)
        cl.addWidget(self.text_input)

        lay.addWidget(card)

        # 配置卡片
        card2 = Card()
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(18, 16, 18, 16)
        c2.setSpacing(12)
        c2.addWidget(SectionHeading("② 处理配置"))
        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(18)

        # 模板
        tpl_col = QVBoxLayout()
        tpl_col.addWidget(QLabel("场景模板"))
        self.tpl_combo = QComboBox()
        for key, v in SCENE_TEMPLATES.items():
            self.tpl_combo.addItem(v["label"], key)
        proc = self.cfg.get("processing", {})
        tpl = proc.get("template", "webnovel")
        idx = self.tpl_combo.findData(tpl)
        if idx >= 0:
            self.tpl_combo.setCurrentIndex(idx)
        self.tpl_combo.currentIndexChanged.connect(self._on_template_changed)
        tpl_col.addWidget(self.tpl_combo)
        cfg_row.addLayout(tpl_col)

        # 输出格式（多选）
        fmt_col = QVBoxLayout()
        fmt_col.setSpacing(4)
        fmt_col.addWidget(QLabel("输出格式"))
        selected_fmts = set(proc.get("output_formats") or ["txt"])
        self.fmt_switches = {}
        for label, key in [("TXT", "txt"), ("Markdown", "md"), ("HTML", "html"),
                           ("JSON 章节结构", "json"), ("EPUB", "epub")]:
            sw = ToggleSwitch(key in selected_fmts)
            self.fmt_switches[key] = sw
            fmt_col.addWidget(self._toggle_row(label, sw))
        cfg_row.addLayout(fmt_col)

        # 选项开关
        opt_col = QVBoxLayout()
        opt_col.setSpacing(6)
        self.sw_toc = ToggleSwitch(proc.get("with_toc", False)); opt_col.addWidget(self._toggle_row("生成目录", self.sw_toc))
        self.sw_report = ToggleSwitch(proc.get("save_report", True)); opt_col.addWidget(self._toggle_row("处理报告", self.sw_report))
        self.sw_ocr = ToggleSwitch(proc.get("use_ocr", True)); opt_col.addWidget(self._toggle_row("OCR 扫描件", self.sw_ocr))
        self.sw_dry = ToggleSwitch(proc.get("dry_run", False)); opt_col.addWidget(self._toggle_row("干跑（只报告）", self.sw_dry))
        cfg_row.addLayout(opt_col)

        opt_col2 = QVBoxLayout()
        opt_col2.setSpacing(6)
        self.sw_original = ToggleSwitch(proc.get("save_original", False)); opt_col2.addWidget(self._toggle_row("原始版", self.sw_original))
        self.sw_diff = ToggleSwitch(proc.get("save_diff", False)); opt_col2.addWidget(self._toggle_row("差异版", self.sw_diff))
        self.sw_extracted = ToggleSwitch(proc.get("save_extracted", True)); opt_col2.addWidget(self._toggle_row("提取作者话/广告", self.sw_extracted))
        self.sw_reading = ToggleSwitch(proc.get("reading_layout", False)); opt_col2.addWidget(self._toggle_row("阅读版排版", self.sw_reading))
        cfg_row.addLayout(opt_col2)
        cfg_row.addStretch(1)
        c2.addLayout(cfg_row)
        lay.addWidget(card2)

        # 操作栏
        action_row = QHBoxLayout()
        self.btn_start = QPushButton("开始净化")
        self.btn_start.setObjectName("primary")
        self.btn_start.setFixedHeight(40)
        self.btn_start.clicked.connect(self._start_process)
        action_row.addWidget(self.btn_start)
        self.btn_preview = QPushButton("文本预览")
        self.btn_preview.setObjectName("tonal")
        self.btn_preview.setFixedHeight(40)
        self.btn_preview.clicked.connect(self._preview_text)
        action_row.addWidget(self.btn_preview)
        self.progress_label = QLabel("就绪")
        self.progress_label.setStyleSheet(f"color: {THEME.p.text_muted}; font-size: 12px;")
        action_row.addWidget(self.progress_label, 1)
        lay.addLayout(action_row)

        # 日志/预览区
        log_card = Card()
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(0, 0, 0, 0)
        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setPlaceholderText("处理结果、净化预览将显示在这里…")
        self.output_view.setStyleSheet("QPlainTextEdit { background: transparent; border: none; font-size: 13px; }")
        ll.addWidget(self.output_view)
        lay.addWidget(log_card, 1)

        return page

    def _toggle_row(self, label, switch):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {THEME.p.text_dim}; font-size: 12px;")
        h.addWidget(lbl)
        h.addStretch(1)
        h.addWidget(switch)
        return w

    # ---------- 页面2：规则配置 ----------
    def _build_rules_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 14, 20, 20)
        lay.setSpacing(14)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(SectionHeading("规则开关（按类别分组，可独立启用/禁用）"))
        top.addStretch(1)
        btn_reset = QPushButton("恢复模板默认")
        btn_reset.setObjectName("ghost")
        btn_reset.clicked.connect(self._reset_rules)
        top.addWidget(btn_reset)
        cl.addLayout(top)

        self.rule_scroll = QScrollArea()
        self.rule_scroll.setWidgetResizable(True)
        self.rule_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.rule_container = QWidget()
        self.rule_container.setStyleSheet("background: transparent;")
        self.rule_layout = QVBoxLayout(self.rule_container)
        self.rule_layout.setContentsMargins(4, 4, 4, 4)
        self.rule_layout.setSpacing(6)
        self.rule_scroll.setWidget(self.rule_container)
        cl.addWidget(self.rule_scroll, 1)

        # 白名单
        proc = self.cfg.get("processing", {})
        wl_row = QHBoxLayout()
        wl_row.addWidget(QLabel("专名白名单（逗号分隔，命中则跳过清洗与改写）"))
        wl_row.addStretch(1)
        cl.addLayout(wl_row)
        self.whitelist_edit = QLineEdit()
        self.whitelist_edit.setPlaceholderText("例如：林黛玉,贾宝玉,逍遥派,九阴真经")
        self.whitelist_edit.setText(",".join(proc.get("whitelist", [])))
        cl.addWidget(self.whitelist_edit)

        # 黑名单
        bl_row = QHBoxLayout()
        bl_row.addWidget(QLabel("黑名单词条（逗号分隔，直接从正文删除）"))
        bl_row.addStretch(1)
        cl.addLayout(bl_row)
        self.blacklist_edit = QLineEdit()
        self.blacklist_edit.setPlaceholderText("例如：本书首发,首发于,评论有奖")
        self.blacklist_edit.setText(",".join(proc.get("blacklist", [])))
        cl.addWidget(self.blacklist_edit)

        # 自定义正则规则
        cr_row = QHBoxLayout()
        cr_row.addWidget(QLabel("自定义正则规则（每行一条：正则 => 替换文本，替换可留空）"))
        cr_row.addStretch(1)
        cl.addLayout(cr_row)
        self.custom_rules_edit = QPlainTextEdit()
        self.custom_rules_edit.setPlaceholderText(
            "例如：\n本章首发于.*?\\n? => \nPS[:：].* => \n(\\d{4})年(\\d{1,2})月 => \\1-\\2月")
        self.custom_rules_edit.setFixedHeight(78)
        self.custom_rules_edit.setStyleSheet("QPlainTextEdit { background: transparent; }")
        cr_lines = []
        for r in proc.get("custom_rules", []):
            if r.get("pattern"):
                cr_lines.append(f"{r.get('pattern', '')} => {r.get('replacement', '')}")
        self.custom_rules_edit.setPlainText("\n".join(cr_lines))
        cl.addWidget(self.custom_rules_edit)

        lay.addWidget(card, 1)
        self._build_rule_toggles()
        return page

    def _build_rule_toggles(self):
        # 清空
        while self.rule_layout.count():
            item = self.rule_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        from core.rules import DEFAULT_RULES
        cats = [
            ("noise", "噪声剥离"), ("ocr", "OCR 修复"), ("structure", "结构处理"),
            ("format", "排版标点"), ("language", "语言规范"),
        ]
        self.rule_switches = {}
        proc = self.cfg.get("processing", {})
        rules = RuleSet(proc.get("template", "webnovel"))
        overrides = proc.get("rule_overrides", {})
        for cat, cat_name in cats:
            self.rule_layout.addWidget(SectionHeading(f"—— {cat_name} ——"))
            specs = [r for r in DEFAULT_RULES if r.category == cat]
            # 每行两个
            for i in range(0, len(specs), 2):
                row = QHBoxLayout()
                row.setSpacing(20)
                for spec in specs[i:i + 2]:
                    sw = ToggleSwitch(overrides.get(spec.id, rules.is_enabled(spec.id)))
                    self.rule_switches[spec.id] = sw
                    row.addWidget(self._toggle_row(spec.name, sw))
                row.addStretch(1)
                self.rule_layout.addLayout(row)

    def _reset_rules(self):
        self.cfg.setdefault("processing", {})["rule_overrides"] = {}
        save_config(self.cfg)
        self._build_rule_toggles()
        Toast(self, "已恢复模板默认规则", "success").pop(self)

    def _on_template_changed(self):
        key = self.tpl_combo.currentData()
        proc = self.cfg.setdefault("processing", {})
        proc["template"] = key
        proc["rule_overrides"] = {}
        save_config(self.cfg)
        self._build_rule_toggles()

    # ---------- 页面3：批量处理 ----------
    def _build_batch_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 14, 20, 20)
        lay.setSpacing(14)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(12)
        cl.addWidget(SectionHeading("选择书库 / 文件夹（自动扫描支持格式）"))
        row = QHBoxLayout()
        self.batch_dir_edit = QLineEdit()
        self.batch_dir_edit.setPlaceholderText("选择包含大量小说的文件夹…")
        self.batch_dir_edit.setReadOnly(True)
        row.addWidget(self.batch_dir_edit, 1)
        b = QPushButton("选择文件夹")
        b.setObjectName("soft")
        b.clicked.connect(self._pick_batch_dir)
        row.addWidget(b)
        cl.addLayout(row)

        opt_row = QHBoxLayout()
        self.sw_recursive = ToggleSwitch(True); opt_row.addWidget(self._toggle_row("递归子目录", self.sw_recursive))
        self.sw_resume = ToggleSwitch(True); opt_row.addWidget(self._toggle_row("断点续跑", self.sw_resume))
        opt_row.addWidget(QLabel("并发数"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 16)
        self.workers_spin.setValue(self.cfg.get("processing", {}).get("max_workers", 4))
        opt_row.addWidget(self.workers_spin)
        opt_row.addStretch(1)
        cl.addLayout(opt_row)

        action = QHBoxLayout()
        self.btn_batch_start = QPushButton("开始批量处理")
        self.btn_batch_start.setObjectName("primary")
        self.btn_batch_start.clicked.connect(self._start_batch)
        action.addWidget(self.btn_batch_start)
        self.btn_batch_cancel = QPushButton("取消")
        self.btn_batch_cancel.setObjectName("danger")
        self.btn_batch_cancel.clicked.connect(self._cancel_batch)
        self.btn_batch_cancel.setEnabled(False)
        action.addWidget(self.btn_batch_cancel)
        self.batch_progress = QLabel("就绪")
        self.batch_progress.setStyleSheet(f"color: {THEME.p.text_muted}; font-size: 12px;")
        action.addWidget(self.batch_progress, 1)
        cl.addLayout(action)
        lay.addWidget(card)

        log_card = Card()
        ll = QVBoxLayout(log_card)
        self.batch_log = QPlainTextEdit()
        self.batch_log.setReadOnly(True)
        self.batch_log.setStyleSheet("QPlainTextEdit { background: transparent; border: none; font-size: 12px; }")
        ll.addWidget(self.batch_log)
        lay.addWidget(log_card, 1)
        return page

    def _pick_batch_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择书库文件夹")
        if d:
            self.batch_dir_edit.setText(d)

    # ---------- 页面4：报告中心 ----------
    def _build_report_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 14, 20, 20)
        lay.setSpacing(14)

        stats_row = QHBoxLayout()
        self.stat_score = StatTile("质量评分", "--", THEME.p.accent)
        self.stat_chapters = StatTile("章节数", "--")
        self.stat_words = StatTile("总字数", "--")
        self.stat_hits = StatTile("命中规则", "--")
        for s in (self.stat_score, self.stat_chapters, self.stat_words, self.stat_hits):
            c = Card()
            c.setFixedHeight(84)
            cc = QVBoxLayout(c)
            cc.setContentsMargins(0, 0, 0, 0)
            cc.addWidget(s)
            stats_row.addWidget(c)
        lay.addLayout(stats_row)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.addWidget(SectionHeading("处理报告与问题列表"))
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setStyleSheet("QPlainTextEdit { background: transparent; border: none; font-size: 12px; }")
        cl.addWidget(self.report_view, 1)
        lay.addWidget(card, 1)

        btn_row = QHBoxLayout()
        b1 = QPushButton("打开输出文件夹")
        b1.setObjectName("soft")
        b1.clicked.connect(self._open_output)
        btn_row.addWidget(b1)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        return page

    def _refresh_report_page(self):
        if self.current_doc is None:
            self.report_view.setPlainText("尚未处理文件。请先在「处理中心」完成一次净化。")
            return
        doc = self.current_doc
        r = doc.report
        self.stat_score.set_value(f"{r.quality.score}")
        self.stat_chapters.set_value(str(len(doc.chapters)))
        self.stat_words.set_value(f"{sum(c.word_count for c in doc.chapters):,}")
        self.stat_hits.set_value(str(len(r.hits)))
        lines = [
            f"文件：{r.source_path}",
            f"格式：{r.source_format}  编码：{r.encoding}",
            f"模板：{r.template}  耗时：{r.duration_ms}ms",
            f"质量评分：{r.quality.score}/100",
            f"  可读性 {r.quality.readability:.1f} · 无噪声 {r.quality.noise_free:.1f} · 结构 {r.quality.structure_complete:.1f}",
            f"  重复率 {r.quality.duplicate_rate:.1%} · 广告密度 {r.quality.ad_density:.1%} · 乱码率 {r.quality.mojibake_rate:.1%}",
            f"文本指纹：{r.fingerprint[:32]}…",
            "",
            "【问题列表】",
        ]
        if r.quality.issues:
            for i in r.quality.issues[:60]:
                lines.append(f"  [{i.severity}] {i.kind}: {i.message} {i.location}")
        else:
            lines.append("  无问题")
        lines.append("")
        lines.append(f"【规则命中】共 {len(r.hits)} 处")
        for h in r.hits[:80]:
            lines.append(f"  {h.rule}: 「{h.original[:40]}」→「{h.replacement[:20]}」")
        self.report_view.setPlainText("\n".join(lines))

    # ---------- 页面5：设置 ----------
    def _build_settings_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 14, 20, 20)
        lay.setSpacing(14)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(14)
        cl.addWidget(SectionHeading("外观"))

        row = QHBoxLayout()
        row.addWidget(QLabel("皮肤"))
        self.preset_combo = QComboBox()
        for key in PRESET_ORDER:
            self.preset_combo.addItem(PRESET_LABELS[key], key)
        t = self.cfg.get("theme", {})
        pi = self.preset_combo.findData(t.get("preset", "acrylic"))
        if pi >= 0:
            self.preset_combo.setCurrentIndex(pi)
        self.preset_combo.currentIndexChanged.connect(self._on_theme_changed)
        row.addWidget(self.preset_combo)
        row.addWidget(QLabel("明暗"))
        self.mode_combo = QComboBox()
        for label, key in [("跟随系统", "auto"), ("浅色", "light"), ("深色", "dark")]:
            self.mode_combo.addItem(label, key)
        mi = self.mode_combo.findData(t.get("mode", "auto"))
        if mi >= 0:
            self.mode_combo.setCurrentIndex(mi)
        self.mode_combo.currentIndexChanged.connect(self._on_theme_changed)
        row.addWidget(self.mode_combo)
        self.sw_blur = ToggleSwitch(t.get("blur", True))
        self.sw_blur.toggled.connect(self._on_theme_changed)
        row.addWidget(self._toggle_row("毛玻璃", self.sw_blur))
        row.addStretch(1)
        cl.addLayout(row)

        cl.addWidget(SectionHeading("OCR"))
        info = QLabel("OCR 引擎（RapidOCR + ONNXRuntime）已内置，可离线识别扫描版 PDF 图片文字。首次使用会加载模型。")
        info.setWordWrap(True)
        info.setStyleSheet(f"color: {THEME.p.text_dim}; font-size: 12px;")
        cl.addWidget(info)

        ocr_row = QHBoxLayout()
        self.btn_ocr_check = QPushButton("检测 OCR 引擎")
        self.btn_ocr_check.setObjectName("soft")
        self.btn_ocr_check.clicked.connect(self._check_ocr)
        ocr_row.addWidget(self.btn_ocr_check)
        self.ocr_status = QLabel("未检测")
        self.ocr_status.setStyleSheet(f"color: {THEME.p.text_muted}; font-size: 12px;")
        ocr_row.addWidget(self.ocr_status)
        ocr_row.addStretch(1)
        cl.addLayout(ocr_row)

        cl.addWidget(SectionHeading("关于"))
        about = QLabel(f"{APP_NAME} v{APP_VERSION}\n"
                       "多格式文本净化 · 小说去广告去水印 · 章节整理 · 排版规范化\n"
                       "玻璃风格 UI 参考 DailyChecker，全部处理在本地离线完成。")
        about.setWordWrap(True)
        about.setStyleSheet(f"color: {THEME.p.text_dim}; font-size: 12px; line-height: 1.6;")
        cl.addWidget(about)
        lay.addWidget(card, 1)

        save_row = QHBoxLayout()
        b = QPushButton("保存设置")
        b.setObjectName("primary")
        b.clicked.connect(self._save_settings)
        save_row.addWidget(b)
        save_row.addStretch(1)
        lay.addLayout(save_row)
        return page

    def _on_theme_changed(self):
        t = self.cfg.setdefault("theme", {})
        t["preset"] = self.preset_combo.currentData()
        t["mode"] = self.mode_combo.currentData()
        t["blur"] = self.sw_blur.is_checked()
        THEME.set_preset(t["preset"])
        THEME.set_mode(t["mode"])
        THEME.set_blur(t["blur"])
        self.setStyleSheet(build_qss(THEME.p))
        self._apply_window_effect()
        self.update()
        for w in self.findChildren(QWidget):
            w.update()
        save_config(self.cfg)

    def _check_ocr(self):
        try:
            from core.ocr_engine import is_available
            ok = is_available()
            self.ocr_status.setText("可用 ✓" if ok else "不可用（缺少模型/依赖）")
            self.ocr_status.setStyleSheet(
                f"color: {THEME.p.success if ok else THEME.p.danger}; font-size: 12px;")
        except Exception as e:
            self.ocr_status.setText(f"错误: {e}")

    def _save_settings(self):
        save_config(self.cfg)
        Toast(self, "设置已保存", "success").pop(self)

    # ---------- 操作 ----------
    def _pick_file(self, folder=False):
        if folder:
            d = QFileDialog.getExistingDirectory(self, "选择文件夹")
            if d:
                self.path_edit.setText(d)
        else:
            exts = " ".join(f"*.{e}" for e in sorted(SUPPORTED))
            f, _ = QFileDialog.getOpenFileName(
                self, "选择文件", "", f"支持格式 ({exts});;所有文件 (*.*)")
            if f:
                self.path_edit.setText(f)

    def _on_mode_changed(self, idx):
        self.text_input.setVisible(idx == 1)
        self.path_edit.setVisible(idx == 0)

    def _collect_options(self):
        proc = self.cfg.get("processing", {})
        fmts = [k for k, sw in getattr(self, "fmt_switches", {}).items() if sw.is_checked()]
        if not fmts:
            fmts = ["txt"]
        return {
            "template": self.tpl_combo.currentData(),
            "output_formats": fmts,
            "save_original": self.sw_original.is_checked(),
            "save_diff": self.sw_diff.is_checked(),
            "save_report": self.sw_report.is_checked(),
            "save_extracted": self.sw_extracted.is_checked(),
            "with_toc": self.sw_toc.is_checked(),
            "reading_layout": self.sw_reading.is_checked(),
            "dry_run": self.sw_dry.is_checked(),
            "use_ocr": self.sw_ocr.is_checked(),
            "scene_style": proc.get("scene_style", "star"),
            "output_dir": OUTPUT_DIR,
            "whitelist": [w.strip() for w in self.whitelist_edit.text().split(",") if w.strip()],
            "blacklist": [w.strip() for w in self.blacklist_edit.text().split(",") if w.strip()],
            "custom_rules": self._parse_custom_rules(),
            "rule_overrides": self._collect_rule_overrides(),
        }

    def _collect_rule_overrides(self):
        """只保存与模板默认值不同的开关，作为 rule_overrides 持久化。"""
        proc = self.cfg.get("processing", {})
        try:
            defaults = {r.id: r.enabled for r in RuleSet(proc.get("template", "webnovel")).get_rules()}
        except Exception:
            defaults = {}
        out = {}
        for rid, sw in getattr(self, "rule_switches", {}).items():
            checked = sw.is_checked()
            if defaults.get(rid) != checked:
                out[rid] = checked
        return out

    def _parse_custom_rules(self):
        """解析自定义正则编辑框：每行 `正则 => 替换文本`。"""
        rules = []
        text = getattr(self, "custom_rules_edit", None)
        if text is None:
            return rules
        idx = 0
        for raw in text.toPlainText().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            if "=>" in line:
                pattern, repl = line.split("=>", 1)
            else:
                pattern, repl = line, ""
            pattern = pattern.strip()
            repl = repl.strip()
            if not pattern:
                continue
            try:
                re.compile(pattern)
            except re.error:
                continue
            idx += 1
            rules.append({"name": f"custom_{idx}", "pattern": pattern,
                          "replacement": repl, "enabled": True})
        return rules

    def _build_ruleset(self, options):
        rules = RuleSet(options["template"], options.get("rule_overrides"),
                        options.get("custom_rules"), options["whitelist"], options["blacklist"])
        # 应用规则页的开关（含未保存进 overrides 的当前状态）
        for rid, sw in getattr(self, "rule_switches", {}).items():
            spec = next((s for s in rules.get_rules() if s.id == rid), None)
            if spec:
                spec.enabled = sw.is_checked()
        return rules

    def _start_process(self):
        if self.worker and self.worker.isRunning():
            Toast(self, "正在处理中", "warning").pop(self)
            return
        mode = self.mode_seg.current
        options = self._collect_options()
        rules = self._build_ruleset(options)
        # 保存配置（含规则覆盖、黑名单、自定义规则与新增选项）
        self.cfg["processing"].update({
            "template": options["template"], "output_formats": options["output_formats"],
            "save_original": options["save_original"], "save_diff": options["save_diff"],
            "save_report": options["save_report"], "save_extracted": options["save_extracted"],
            "with_toc": options["with_toc"], "use_ocr": options["use_ocr"],
            "reading_layout": options["reading_layout"], "dry_run": options["dry_run"],
            "whitelist": options["whitelist"], "blacklist": options["blacklist"],
            "custom_rules": options["custom_rules"], "rule_overrides": options["rule_overrides"],
        })
        save_config(self.cfg)

        if mode == 1:
            text = self.text_input.toPlainText().strip()
            if not text:
                Toast(self, "请先粘贴文本", "warning").pop(self)
                return
            options["output_formats"] = []
            self.output_view.setPlainText("处理中…")
            self.worker = ProcessWorker("__text__", options, rules,
                                        text_content=text)
            self._text_mode = True
        else:
            path = self.path_edit.text().strip()
            if not path or not os.path.exists(path):
                Toast(self, "请先选择文件", "warning").pop(self)
                return
            self._text_mode = False
            self.worker = ProcessWorker(path, options, rules)

        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_process_done)
        self.worker.failed.connect(self._on_process_failed)
        self.btn_start.setEnabled(False)
        self.worker.start()

    def _on_progress(self, cur, total, stage):
        self.progress_label.setText(f"{stage} {cur}%")

    def _on_process_done(self, doc):
        self.btn_start.setEnabled(True)
        self.current_doc = doc
        self.processed_count += 1
        r = doc.report
        if self._text_mode:
            # 文本模式：在输出区显示净化结果
            from core.exporters import render_clean_text
            text = render_clean_text(doc)
            self.output_view.setPlainText(text)
            self.progress_label.setText(
                f"完成 · 命中 {len(r.hits)} 处 · 评分 {r.quality.score}")
        else:
            outputs = r.output_path
            head = "✓ 干跑完成（仅生成报告）：" if r.dry_run else "✓ 处理完成："
            lines = [f"{head}{os.path.basename(r.source_path)}",
                     f"  格式 {r.source_format} · 编码 {r.encoding} · 耗时 {r.duration_ms}ms",
                     f"  章节 {len(doc.chapters)} · 命中规则 {len(r.hits)} 处 · 质量评分 {r.quality.score}",
                     f"  输出到：{outputs}", ""]
            if r.hits:
                lines.append("命中规则预览：")
                for h in r.hits[:20]:
                    lines.append(f"  · {h.rule}: 「{h.original[:30]}」")
            self.output_view.setPlainText("\n".join(lines))
            self.progress_label.setText(f"完成 · {r.quality.score} 分")
        Toast(self, "净化完成", "success").pop(self)

    def _on_process_failed(self, msg):
        self.btn_start.setEnabled(True)
        self.output_view.setPlainText(f"处理失败：\n{msg}")
        self.progress_label.setText("失败")
        Toast(self, "处理失败", "danger").pop(self)

    def _preview_text(self):
        """文本即时预览（不落盘）。"""
        text = self.text_input.toPlainText().strip()
        if not text:
            Toast(self, "请在「文本粘贴」模式输入文本", "warning").pop(self)
            return
        options = self._collect_options()
        options["output_formats"] = []
        options["save_report"] = False
        rules = self._build_ruleset(options)
        try:
            from core.pipeline import Pipeline
            p = Pipeline(options)
            p.set_rules(rules)
            doc = p.process_text(text, "预览")
            from core.exporters import render_clean_text
            self.output_view.setPlainText(
                f"=== 净化预览（命中 {len(doc.report.hits)} 处）===\n\n" + render_clean_text(doc))
            self.progress_label.setText("预览完成")
        except Exception as e:
            Toast(self, f"预览失败: {e}", "danger").pop(self)

    def _start_batch(self):
        if self.batch_worker and self.batch_worker.isRunning():
            return
        d = self.batch_dir_edit.text().strip()
        if not d or not os.path.exists(d):
            Toast(self, "请先选择书库文件夹", "warning").pop(self)
            return
        options = self._collect_options()
        rules = self._build_ruleset(options)
        self.cfg["processing"].update({
            "template": options["template"], "output_formats": options["output_formats"],
            "save_original": options["save_original"], "save_diff": options["save_diff"],
            "save_report": options["save_report"], "save_extracted": options["save_extracted"],
            "with_toc": options["with_toc"], "use_ocr": options["use_ocr"],
            "reading_layout": options["reading_layout"], "dry_run": options["dry_run"],
            "whitelist": options["whitelist"], "blacklist": options["blacklist"],
            "custom_rules": options["custom_rules"], "rule_overrides": options["rule_overrides"],
            "max_workers": self.workers_spin.value(),
        })
        save_config(self.cfg)
        self.batch_worker = BatchWorker(
            d, options, rules.to_dict(), self.workers_spin.value(),
            self.sw_resume.is_checked(), self.sw_recursive.is_checked())
        self.batch_worker.progress.connect(self._on_batch_progress)
        self.batch_worker.finished_ok.connect(self._on_batch_done)
        self.batch_worker.failed.connect(self._on_batch_failed)
        self.btn_batch_start.setEnabled(False)
        self.btn_batch_cancel.setEnabled(True)
        self.batch_log.setPlainText("开始扫描…")
        self.batch_worker.start()

    def _on_batch_progress(self, done, total, name):
        self.batch_progress.setText(f"{done}/{total}")
        self.batch_log.appendPlainText(f"[{done}/{total}] {name}")

    def _on_batch_done(self, results):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_cancel.setEnabled(False)
        ok = sum(1 for v in results.values() if v[0] == "done")
        fail = sum(1 for v in results.values() if v[0] == "failed")
        self.batch_progress.setText(f"完成：成功 {ok}，失败 {fail}")
        self.batch_log.appendPlainText(f"\n=== 批量完成：成功 {ok}，失败 {fail} ===")
        Toast(self, f"批量完成：成功 {ok}", "success").pop(self)

    def _on_batch_failed(self, msg):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_cancel.setEnabled(False)
        self.batch_log.appendPlainText(f"失败：{msg}")

    def _cancel_batch(self):
        if self.batch_worker and self.batch_worker.processor:
            self.batch_worker.processor.cancel()
        self.batch_log.appendPlainText("已请求取消…")

    def _open_output(self):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        try:
            os.startfile(OUTPUT_DIR)
        except Exception:
            self.output_view.setPlainText(f"输出目录：{OUTPUT_DIR}")

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.terminate()
        if self.batch_worker and self.batch_worker.isRunning():
            self.batch_worker.terminate()
        self.cfg["geometry"] = {"width": self.width(), "height": self.height()}
        save_config(self.cfg)
        e.accept()


# ------------------------------------------------------------------ 入口

def run_selftest() -> int:
    """打包后自检：验证核心处理与 OCR 引擎在 exe 内可用，结果写入日志文件。"""
    log_path = os.path.join(ROOT, "config", os.environ.get("TP_SELFTEST_NAME", "selftest.log"))
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    lines = ["=== 文本净化器自检 ==="]
    code = 0
    try:
        from core.pipeline import Pipeline
        text = ("第一章 测试\n\n正文内容 WWW.盗版小说网.COM 求收藏！\n\n"
                "第二章 结束\n\n更多正文。\n")
        doc = Pipeline({"output_formats": [], "save_report": False,
                        "use_ocr": False, "template": "webnovel"}).process_text(text, "自检")
        lines.append(f"[核心处理] OK 章节={len(doc.chapters)} 命中={len(doc.report.hits)} "
                     f"评分={doc.report.quality.score}")
        # 新功能回归：自定义规则 / 黑名单 / 词组纠错 / 错别字
        doc2 = Pipeline({
            "output_formats": [], "save_report": False, "use_ocr": False,
            "template": "webnovel",
            "rule_overrides": {"ocr_char": True, "grammar": True},
            "custom_rules": [{"name": "c1", "pattern": "【.*?】", "replacement": "",
                              "enabled": True}],
            "blacklist": ["坏词"],
        }).process_text("【广告】他自已知道，时侯不早，坏词，再接再励。", "自检2")
        t2 = doc2.full_text()
        if ("【广告】" not in t2 and "坏词" not in t2 and "自己" in t2
                and "时候" in t2 and "再接再厉" in t2):
            lines.append("[功能回归] OK 自定义规则/黑名单/词组纠错")
        else:
            lines.append(f"[功能回归] FAIL 输出={t2!r}")
            code = 1
    except Exception as e:
        lines.append(f"[核心处理] FAIL {e!r}")
        code = 1
    try:
        from core.ocr_engine import is_available
        ok = is_available()
        lines.append(f"[OCR引擎] {'OK' if ok else 'FAIL (模型/依赖不可用)'}")
        if not ok:
            code = 1
    except Exception as e:
        lines.append(f"[OCR引擎] FAIL {e!r}")
        code = 1
    lines.append(f"=== 结果: {'通过' if code == 0 else '失败'} ===")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return code


def main():
    if "--selftest" in sys.argv:
        sys.exit(run_selftest())
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    cfg = load_config()
    # 系统明暗检测
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        THEME.set_system_dark(val == 0)
    except Exception:
        THEME.set_system_dark(True)

    window = MainWindow(cfg)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

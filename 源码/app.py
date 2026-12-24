# -*- coding: utf-8 -*-
"""文本净化器 · TextPurifier 主窗口与应用入口。

玻璃风格 UI（复用参考工具 theme/backdrop），功能：文件/文本处理、规则配置、
批量处理、报告中心、设置。核心处理由 core 包完成。
"""

from __future__ import annotations

import ctypes
import io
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
from theme import (THEME, build_qss, icon_font_family, qc, rgba,
                   btn_radius, PRESET_ORDER, PRESET_LABELS, PRESET_HINTS, UI_FONT_FAMILIES)
from backdrop import BACKDROP, paint_glass
from widgets import (Card, NavButton, ToggleSwitch, SegmentedControl, StatTile, Tag,
                     Toast, SectionHeading, Divider, StatusBadge, ProgressBar,
                     ScoreRing, HelpIcon, GlyphIcon, IconButton, ArrowSpinBox)

APP_VERSION = "1.4.8"

LOG_KEEP_DAYS = 7       # 日志保留天数：启动时清理更早的日志
LOG_ROTATE_SIZE = 1 << 20  # batch.log 超过 1MB 时轮转为 batch.log.old

APP_NAME = "文本净化器"
APP_USER_MODEL_ID = "TextPurifier.Desktop.1"
CONFIG_DIR = "config"
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
OUTPUT_DIR = "输出"

# 规则帮助文本：悬停问号图标时显示（按规则 id 索引）
RULE_HELP = {
    # 噪声剥离
    "url": "删除「http(s)://…」形式的网址链接。",
    "domain": "删除独立出现的裸域名（如 www.xxx.com），常用于盗版站页脚。",
    "qq_group": "删除 QQ 群号 / 群名称类广告（匹配「QQ群：xxxx」「加群xxxx」等）。",
    "wechat": "删除「微信号 / 微信公众号」类引流文字。",
    "email": "删除邮箱地址（如 xx@xx.com）。",
    "telephone": "删除手机号 / 座机号类广告信息。",
    "pirate_watermark": "删除「XX小说网 手打首发」等盗版站水印与页脚。",
    "request_support": "删除「求收藏、求月票、求推荐票」等作者求支持文字。",
    "author_words": "剥离「作者有话说」段落（单独提取，可配合「提取作者话/广告」保留）。",
    "anti_piracy_notice": "删除「本章为防盗章节…」等防盗提示。",
    "html_tag": "删除残留的 HTML 标签与脚本代码片段。",
    "zero_width": "清除零宽空格/零宽连接符等不可见字符，解决「字间莫名空隙」。",
    "duplicate_paragraph": "去除内容完全相同的重复段落（常见于盗版站翻页重复）。",
    "duplicate_line": "去除紧邻重复的整行文本。",
    "duplicate_chapter": "检测并移除重复章节（同一章被复制多份的情况）。",
    # OCR 修复
    "ocr_char": "修复 OCR 常见的形近字错误（如「亘古→恒古」类型，按上下文纠错）。",
    "punct_ocr": "修复 OCR 造成的标点误识别（如逗号被识别成句号、引号错乱）。",
    "fullwidth": "统一全角/半角：中文标点全角化、字母数字半角化。",
    "merge_lines": "合并被 OCR 分断的短行（识别换行过密时使用，风险较高，建议先预览）。",
    "garble": "检测乱码字符（□、、乱码码位），可选的删除/替换处理。",
    "traditional": "将繁体中文转换为简体中文（出版小说模板默认开启）。",
    # 结构处理
    "auto_chapter": "自动识别「第X章/回/节」等标题，把全文切分为章节结构。",
    "normalize_title": "把「第1章」「第 一 章」等变体统一为「第001章」风格。",
    "chapter_number": "统一章节编号格式（阿拉伯/中文数字风格按模板配置）。",
    "toc": "生成章节目录数据（配合「生成目录」输出到文档开头）。",
    "missing_chapter": "章节号跳号时在报告中标记「缺章」提醒。",
    "chapter_words": "章节字数异常（过短/过长）时在报告中发出质量提醒。",
    # 排版标点
    "newline": "统一换行符（\r\n / \r / \n → \n），避免跨平台乱行。",
    "blank_lines": "整理空行数量（按模板：正文间保留一行 / 无空行等）。",
    "spaces": "清理行首行尾多余空格与行内连续空白。",
    "indent": "段落首行自动缩进（默认两个全角空格）。",
    "punct": "中文标点统一（半角标点转全角、规范常用标点）。",
    "quotes": "引号统一与配对：修正 OCR/输入法造成的双引号错用与未配对。",
    "ellipsis": "省略号统一为「……」标准形式（「。。。」「...」等变体修正）。",
    "dash": "破折号统一为「——」标准形式（「--」「――」等修正）。",
    "book_title": "书名号统一：去掉被当成尖括号的《》、修正配对。",
    "compress_punct": "压缩连续重复标点（如「！！！！」→「！」），默认关闭。",
    "space_cn_en": "中文与英文/数字之间自动插入半角空格，默认关闭。",
    "split_paragraph": "把超长段落按句号拆分为多个段落（手机阅读更舒服），默认关闭。",
    "merge_paragraph": "合并过短的碎段（如被换行拆散的对话），默认关闭。",
    "scene": "统一场景分隔符（「-----------」「***」等 → 标准分隔线）。",
    # 语言规范
    "unicode_nfkc": "Unicode NFKC 规范化：合并兼容字符（如全角变体、连字），默认关闭。",
    "case": "英文大小写规范（句首大写等），适合英文小说，默认关闭。",
    "number": "数字格式统一（千分位、小数风格等），默认关闭。",
    "grammar": "常见中文错别字 / 词组纠错（如「自已→自己、时侯→时候」），默认关闭。",
}


def resource_path(rel: str) -> str:
    """兼容 PyInstaller 单文件模式的资源路径。"""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, rel)
    return os.path.abspath(rel)


def make_vdivider() -> QFrame:
    """纵向分隔线：用于横向排列的配置分组之间（1px 竖线，随行高拉伸）。"""
    f = QFrame()
    f.setObjectName("vdivider")
    f.setFixedWidth(1)
    f.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
    return f


def app_icon() -> QIcon:
    """应用图标：优先多尺寸 ICO（任务栏/Alt-Tab 各尺寸都清晰），退回 PNG。"""
    icon = QIcon()
    for rel in ("assets/icon.ico", "assets/icon.png"):
        path = resource_path(rel)
        if os.path.exists(path):
            icon.addFile(path)
    return icon


def icon_pixmap(px_size: int) -> QPixmap:
    """按屏幕 DPR 生成图标位图，避免 QLabel 直接缩放导致发虚。"""
    pm = QPixmap(resource_path("assets/icon.png"))
    if pm.isNull():
        return pm
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen is not None else 1.0
    target = max(1, int(round(px_size * dpr)))
    scaled = pm.scaled(target, target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    return scaled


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


def prune_old_logs():
    """启动时清理 config/ 下超过保留期（默认 7 天）的日志文件。

    batch.log 追加写入会持续增长，仅按时间清理无法约束常写文件，
    因此这里同时把体积超限（>=1MB）的 batch.log 轮转为 batch.log.old
    （只保留一份旧档，启动时同步清理更早的 .old）。
    """
    log_dir = os.path.join(ROOT, "config")
    if not os.path.isdir(log_dir):
        return
    cutoff = time.time() - LOG_KEEP_DAYS * 86400
    for fn in os.listdir(log_dir):
        if not (fn.endswith(".log") or fn.endswith(".log.old")):
            continue
        path = os.path.join(log_dir, fn)
        try:
            st = os.stat(path)
        except OSError:
            continue
        # 过期日志直接删除（含 .old）
        if st.st_mtime < cutoff:
            try:
                os.remove(path)
            except OSError:
                pass
        # batch.log 过大时轮转；若已存在 .old 则先覆盖轮换
        elif fn == "batch.log" and st.st_size >= LOG_ROTATE_SIZE:
            old = path + ".old"
            try:
                if os.path.exists(old):
                    os.remove(old)
                os.replace(path, old)
            except OSError:
                pass
CONFIG_PATH = os.path.join(ROOT, CONFIG_PATH)
OUTPUT_DIR = os.path.join(ROOT, OUTPUT_DIR)


# ------------------------------------------------------------------ 窗口圆角

def set_rounded_corners(hwnd, enabled: bool = True):
    """Win11 原生圆角（DWM）：窗口必须是不透明的，文字才能走 ClearType 亚像素渲染。

    旧实现用 WA_TranslucentBackground + WS_EX_LAYERED + SWCA 亚克力，透明表面上
    Qt 只能做灰度抗锯齿，125% 缩放下文字发虚。现在背景由 backdrop 自绘为不透明
    图层，圆角交给 DWM，清晰度与玻璃观感兼得。Win10 无此属性时静默忽略。
    """
    try:
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        val = ctypes.c_int(2 if enabled else 1)  # DWMWCP_ROUND / DWMWCP_DONOTROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            int(hwnd), DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(val), ctypes.sizeof(val))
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
    "geometry": {"width": 1180, "height": 780, "x": None, "y": None},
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
                # 批量输出统一到程序目录 输出\（options 未显式指定时用 ROOT/输出），
                # 不再回落「每文件所在目录/净化输出」，避免净化产物侵入真实书库。
                # 子目录结构由 batch 侧镜像维护：rel 目录映射到 out_dir 下；
                # basename 只传纯文件名（不含目录），避免与 out_dir 叠加导致双层嵌套。
                base_out = self.options.get("output_dir") or os.path.join(ROOT, OUTPUT_DIR)
                rel_dir = os.path.dirname(task.rel_path)
                out_dir = os.path.join(base_out, rel_dir) if rel_dir else base_out
                name = os.path.splitext(os.path.basename(task.rel_path))[0]
                p = pipeline_mod.Pipeline(dict(self.options, output_dir=out_dir))
                p.set_rules(rules)
                doc = p.process_file(task.path, basename=name)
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
    """无边框窗口按钮：最小化 / 最大化（还原）/ 关闭。

    v1.4.0：放弃字体码点方案（最小化 E921 在该图标字体中只有 12×2px 的极细横线，
    与最大化矩形、关闭 X 粗细风格割裂），改为 QPainter 自绘，三枚图形粗细一致、
    任意主题可读、高 DPI 下锐利。
    """

    def __init__(self, kind: str, parent=None):
        super().__init__("", parent)
        self._kind = kind            # min / max / close
        self._hover = False
        self._pressed = False
        self.setFixedSize(40, 32)
        self.setCursor(Qt.ArrowCursor)
        self.setObjectName("winbtn")
        self.setAttribute(Qt.WA_StyledBackground, True)

    def refresh_theme(self):
        self.update()

    def _colors(self):
        p = THEME.p
        if self._kind == "close":
            if self._hover and not self._pressed:
                return "#FFFFFF", qc(p.danger, 0.88)
            if self._pressed:
                return "#FFFFFF", qc(p.danger, 0.96)
            return p.text_dim, None
        if self._hover and not self._pressed:
            return p.text, qc(p.text, 0.12)
        if self._pressed:
            return p.text, qc(p.text, 0.18)
        return p.text_dim, None

    def _paint_glyph(self, painter: QPainter, fg, rect: QRectF):
        """按类型绘制图形；四枚图形统一收在 16×16 包围盒内、1.3px 线宽，
        视觉尺寸均为 ~10-11px，保证三按钮大小一致。"""
        cx, cy = rect.center().x(), rect.center().y()
        pen = QPen(qc(fg), 1.3)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        if self._kind == "min":
            # 最小化：10px 水平短线
            hw = 5.0
            painter.drawLine(QPointF(cx - hw, cy), QPointF(cx + hw, cy))
        elif self._kind == "max":
            # 最大化：10×10 描边圆角矩形
            s = 5.0
            painter.drawRoundedRect(QRectF(cx - s, cy - s, s * 2, s * 2), 1.5, 1.5)
        elif self._kind == "restore":
            # 还原：10×10 双矩形错位（后层右上露顶边+右边，前层完整压在左下）
            s = 5.0
            off = 2.2
            bxl = cx + off - s
            byl = cy - off - s
            bl = bxl + 2 * s - 0.8
            bt = byl + 2 * s - 0.8
            painter.drawLine(QPointF(bxl + 0.8, byl + 0.6), QPointF(bl - 0.8, byl + 0.6))
            painter.drawLine(QPointF(bl - 0.8, byl + 0.8), QPointF(bl - 0.8, bt - 0.8))
            painter.drawRoundedRect(QRectF(bxl - off, byl + off, 2 * s, 2 * s), 1.5, 1.5)
        elif self._kind == "close":
            # 关闭：X，跨度 ±4.2，与 10×10 矩形视觉相当
            d = 4.2
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))

    def paintEvent(self, e):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        fg, bg = self._colors()
        w, h = self.width(), self.height()
        if bg is not None:
            painter.setPen(Qt.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)
        # 三枚图形统一在 16×16 区域居中，尺寸一致、视觉对齐
        glyph = QRectF((w - 16) / 2, (h - 16) / 2, 16, 16)
        self._paint_glyph(painter, fg, glyph)

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self._pressed = False
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(e)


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
        # 关键：不使用 WA_TranslucentBackground。不透明表面才能启用 ClearType 亚像素
        # 渲染（透明分层窗口下 Qt 只能灰度抗锯齿，文字在 125% 缩放时明显发虚）。
        # 玻璃背景由 backdrop 自绘成不透明图层，圆角由 DWM 原生提供。
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        w = cfg.get("geometry", {}).get("width", 1180)
        h = cfg.get("geometry", {}).get("height", 780)
        # v1.4.1：无历史位置记录时默认居中于主屏；用户移动过窗口则记住位置
        self.resize(w, h)
        geo = cfg.get("geometry", {})
        gx, gy = geo.get("x"), geo.get("y")
        if gx is not None and gy is not None:
            self.move(int(gx), int(gy))
        else:
            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                sg = screen.availableGeometry()
                self.move(sg.center().x() - w // 2, sg.center().y() - h // 2)
        self.setMinimumSize(980, 640)
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setWindowIcon(app_icon())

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
        set_rounded_corners(int(self.winId()), True)

    def paintEvent(self, event):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), qc(p.bg))
        pm = BACKDROP.render(p, self.size(), self.pos(), THEME.blur_active)
        painter.drawPixmap(0, 0, pm)
        # 渐变蒙层
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, qc(p.accent, 0.06 if p.dark else 0.04))
        g.setColorAt(1, qc(p.accent, 0))
        painter.fillRect(self.rect(), g)
        # 外侧细描边：DWM 圆角半径约 8 设备像素，这里用略小的圆角让描边完整落在裁剪区内
        if not self.isMaximized():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(qc(p.border, min(0.36, p.border_alpha * 1.7)), 1))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)

    def mousePressEvent(self, e):
        # 顶栏整条可拖拽（高度 66）
        if e.button() == Qt.LeftButton and e.position().y() < 66:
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

        p = THEME.p

        # 侧栏
        sidebar = QWidget()
        sidebar.setFixedWidth(216)
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WA_StyledBackground, True)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(12, 16, 12, 14)
        sl.setSpacing(4)

        # 品牌区：应用图标 + 名称 + 副标题
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 6, 0)
        brand_row.setSpacing(11)
        logo = QLabel()
        logo.setFixedSize(38, 38)
        logo.setAlignment(Qt.AlignCenter)
        logo.setObjectName("tp-logo")
        logo.setStyleSheet("QLabel#tp-logo { background: transparent; border: none; }")
        logo.setPixmap(icon_pixmap(36))
        brand_row.addWidget(logo)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        brand_name = QLabel(APP_NAME)
        brand_name.setObjectName("tp-brand")
        brand_sub = QLabel("TEXT PURIFIER")
        brand_sub.setObjectName("tp-brandsub")
        brand_col.addWidget(brand_name)
        brand_col.addWidget(brand_sub)
        brand_row.addLayout(brand_col, 1)
        sl.addLayout(brand_row)
        sl.addSpacing(18)

        # 分组小标题
        nav_cap = QLabel("工作台")
        nav_cap.setObjectName("tp-navcap")
        sl.addWidget(nav_cap)

        self.nav_buttons = []
        navs = [
            ("home", "处理中心", 0),
            ("settings", "规则配置", 1),
            ("apps", "批量处理", 2),
            ("history", "报告中心", 3),
        ]
        for glyph, text, idx in navs:
            b = NavButton(glyph, text)   # v1.4.1：传键名，由 NavButton 自绘图标
            b.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            sl.addWidget(b)
            self.nav_buttons.append(b)
        sl.addSpacing(10)
        sys_cap = QLabel("系统")
        sys_cap.setObjectName("tp-navcap")
        sl.addWidget(sys_cap)
        b = NavButton("settings", "设置")
        b.clicked.connect(lambda _=False: self.switch_page(4))
        sl.addWidget(b)
        self.nav_buttons.append(b)
        sl.addStretch(1)

        # 底部状态卡
        status_card = QFrame()
        status_card.setObjectName("sidestatus")
        status_card.setStyleSheet(
            f"QFrame#sidestatus {{ background: {rgba(p.accent, 0.08)}; "
            f"border: 1px solid {rgba(p.accent, 0.14)}; border-radius: 10px; }}")
        sc = QVBoxLayout(status_card)
        sc.setContentsMargins(11, 9, 11, 9)
        sc.setSpacing(3)
        dot_row = QHBoxLayout()
        dot = QLabel("●")
        dot.setObjectName("tp-success-dot")
        dot_row.addWidget(dot)
        online = QLabel("本地离线 · 隐私安全")
        online.setObjectName("tp-online")
        dot_row.addWidget(online)
        dot_row.addStretch(1)
        sc.addLayout(dot_row)
        ver = QLabel(f"版本 v{APP_VERSION}")
        ver.setObjectName("tp-ver")
        sc.addWidget(ver)
        sl.addWidget(status_card)

        root.addWidget(sidebar)

        # 内容区
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        # 顶栏
        topbar = QWidget()
        topbar.setFixedHeight(66)
        tl = QHBoxLayout(topbar)
        tl.setContentsMargins(26, 4, 10, 0)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        # 标题组垂直居中：顶部加等量弹性，视觉上不再贴顶
        title_col.addStretch(1)
        self.title_label = QLabel("处理中心")
        self.title_label.setObjectName("tp-pagetitle")
        self.subtitle_label = QLabel("选择文件并配置规则，一键完成文本净化")
        self.subtitle_label.setObjectName("tp-pagesub")
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.subtitle_label)
        title_col.addStretch(1)
        tl.addLayout(title_col)
        tl.addStretch(1)
        btn_min = WinBtn("min")
        btn_max = WinBtn("max")
        btn_close = WinBtn("close")
        btn_min.clicked.connect(self.showMinimized)
        btn_max.clicked.connect(self._toggle_max)
        btn_close.clicked.connect(self.close)
        tl.addWidget(btn_min); tl.addWidget(btn_max); tl.addWidget(btn_close)
        self.winbtn_max = btn_max
        # 任务栏恢复窗口时同步"最大化"图标为"还原"
        self._qapp_state = None
        self._check_max_timer = QTimer(self)
        self._check_max_timer.setInterval(400)
        self._check_max_timer.timeout.connect(self._sync_max_icon)
        self._check_max_timer.start()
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

    def _sync_max_icon(self):
        """最大化/还原图标随窗口状态切换（任务栏点击还原时也能同步）。"""
        b = getattr(self, "winbtn_max", None)
        if b is None:
            return
        want = "restore" if self.isMaximized() else "max"
        if b._kind != want:
            b._kind = want
            b.update()

    def switch_page(self, idx):
        for i, b in enumerate(self.nav_buttons):
            b.set_active(i == idx)
        self.stack.setCurrentIndex(idx)
        titles = ["处理中心", "规则配置", "批量处理", "报告中心", "设置"]
        subtitles = [
            "选择文件并配置规则，一键完成文本净化",
            "按需启用清洗规则，保护你的专有名词",
            "批量扫描书库文件夹，自动逐个处理",
            "查看质量评分、问题列表与规则命中详情",
            "切换皮肤、明暗模式与 OCR 引擎设置",
        ]
        self.title_label.setText(titles[idx])
        self.subtitle_label.setText(subtitles[idx])
        if idx == 3:
            self._refresh_report_page()

    # ---------- 页面1：处理中心 ----------
    def _build_process_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        p = THEME.p

        # ===== 卡片①：输入 =====
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(12)

        h = QHBoxLayout()
        h.addWidget(SectionHeading("① 输入内容", accent=True))
        h.addStretch(1)
        h.addWidget(HelpIcon(
            "两种输入方式：\n"
            "· 文件处理 —— 选择本地 txt/docx/pdf/epub 等文件或整个文件夹进行净化\n"
            "· 文本粘贴 —— 直接把要净化的文字粘贴到输入框（适合片段、章节、网页复制）"))
        self.mode_seg = SegmentedControl(["文件处理", "文本粘贴"])
        self.mode_seg.currentChanged.connect(self._on_mode_changed)
        h.addWidget(self.mode_seg)
        cl.addLayout(h)

        row = QHBoxLayout()
        row.setSpacing(8)
        ico = GlyphIcon("folder", 20, "")
        row.addWidget(ico, 0, Qt.AlignVCenter)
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

        self.text_input = QPlainTextEdit()
        self.text_input.setPlaceholderText("在此粘贴要净化的文本……")
        self.text_input.setMinimumHeight(96)
        self.text_input.setVisible(False)
        cl.addWidget(self.text_input)
        lay.addWidget(card)

        # ===== 卡片②：配置 =====
        card2 = Card()
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(20, 16, 20, 18)
        c2.setSpacing(14)
        c2.addWidget(SectionHeading("② 处理配置", accent=True))

        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(16)

        # 第一组：场景模板
        tpl_box = QVBoxLayout()
        tpl_box.setSpacing(7)
        tpl_head = QHBoxLayout()
        tpl_head.setSpacing(6)
        tpl_lbl = QLabel("场景模板")
        tpl_lbl.setObjectName("tp-field")
        tpl_head.addWidget(tpl_lbl)
        tpl_head.addWidget(HelpIcon(
            "按文本来源选择预设规则组合，一键套用最合适的清洗策略：\n"
            "· 网文 —— 去盗版水印、求票、防盗章（最激进）\n"
            "· 出版小说 —— 温和清洗，保留排版与专名\n"
            "· OCR 扫描书 —— 形近字、断行、标点修复\n"
            "· 英文小说 —— 保留英文大小写与半角标点\n"
            "· LLM 语料 —— 深度去噪去重，输出干净纯文本\n"
            "切换后可在「规则配置」页微调每一条规则。"))
        tpl_head.addStretch(1)
        tpl_box.addLayout(tpl_head)
        self.tpl_combo = QComboBox()
        for key, v in SCENE_TEMPLATES.items():
            self.tpl_combo.addItem(v["label"], key)
        proc = self.cfg.get("processing", {})
        tpl = proc.get("template", "webnovel")
        idx = self.tpl_combo.findData(tpl)
        if idx >= 0:
            self.tpl_combo.setCurrentIndex(idx)
        self.tpl_combo.currentIndexChanged.connect(self._on_template_changed)
        self.tpl_combo.setMinimumWidth(150)
        tpl_box.addWidget(self.tpl_combo)
        self.tpl_hint = QLabel("针对网文场景优化：去广告、去水印、章节整理")
        self.tpl_hint.setWordWrap(True)
        self.tpl_hint.setObjectName("tp-hint")
        tpl_box.addWidget(self.tpl_hint)
        tpl_box.addStretch(1)
        cfg_row.addLayout(tpl_box, 1)

        # 分隔线
        cfg_row.addWidget(make_vdivider())

        # 第二组：输出格式
        fmt_box = QVBoxLayout()
        fmt_box.setSpacing(6)
        fmt_lbl = QLabel("输出格式")
        fmt_lbl.setObjectName("tp-field")
        fmt_head = QHBoxLayout()
        fmt_head.setSpacing(6)
        fmt_head.addWidget(fmt_lbl)
        fmt_head.addWidget(HelpIcon(
            "勾选需要生成的输出文件格式。可多选：\n"
            "· TXT —— 纯文本，通用性最好\n"
            "· Markdown —— 保留章节标题语法\n"
            "· HTML —— 带样式的网页格式\n"
            "· JSON 章节结构 —— 机器可读的章节数据\n"
            "· EPUB —— 电子书格式，适合导入阅读器"))
        fmt_head.addStretch(1)
        fmt_box.addLayout(fmt_head)
        selected_fmts = set(proc.get("output_formats") or ["txt"])
        self.fmt_switches = {}
        for label, key in [("TXT", "txt"), ("Markdown", "md"), ("HTML", "html"),
                           ("JSON 章节结构", "json"), ("EPUB", "epub")]:
            sw = ToggleSwitch(key in selected_fmts)
            self.fmt_switches[key] = sw
            fmt_box.addWidget(self._toggle_row(label, sw))
        fmt_box.addStretch(1)
        cfg_row.addLayout(fmt_box, 1)

        cfg_row.addWidget(make_vdivider())

        # 第三组：处理选项
        opt_box = QVBoxLayout()
        opt_box.setSpacing(6)
        opt_lbl = QLabel("处理选项")
        opt_lbl.setObjectName("tp-field")
        opt_box.addWidget(opt_lbl)
        self.sw_toc = ToggleSwitch(proc.get("with_toc", False)); opt_box.addWidget(self._toggle_row(
            "生成目录", self.sw_toc,
            "在净化后的文档开头自动生成章节目录（需要已开启「自动分章」），方便快速跳转阅读。"))
        self.sw_report = ToggleSwitch(proc.get("save_report", True)); opt_box.addWidget(self._toggle_row(
            "处理报告", self.sw_report,
            "处理完成后在「报告中心」生成详细报告：质量评分、问题列表、规则命中明细，并写入输出目录。"))
        self.sw_ocr = ToggleSwitch(proc.get("use_ocr", True)); opt_box.addWidget(self._toggle_row(
            "OCR 扫描件", self.sw_ocr,
            "对扫描版 PDF 等无文字层的文档启用离线 OCR 识别（内置 RapidOCR），首次使用会加载模型。"))
        self.sw_dry = ToggleSwitch(proc.get("dry_run", False)); opt_box.addWidget(self._toggle_row(
            "干跑（只报告）", self.sw_dry,
            "只预览清洗结果与评分，不写任何输出文件，用于先验证规则效果再正式处理。"))
        opt_box.addStretch(1)
        cfg_row.addLayout(opt_box, 1)

        # 第四组：输出选项
        opt2_box = QVBoxLayout()
        opt2_box.setSpacing(6)
        opt2_lbl = QLabel("附加输出")
        opt2_lbl.setObjectName("tp-field")
        opt2_box.addWidget(opt2_lbl)
        self.sw_original = ToggleSwitch(proc.get("save_original", False)); opt2_box.addWidget(self._toggle_row(
            "原始版", self.sw_original,
            "保留一份未清洗的原始文本备份，便于随时对照或回滚。"))
        self.sw_diff = ToggleSwitch(proc.get("save_diff", False)); opt2_box.addWidget(self._toggle_row(
            "差异版", self.sw_diff,
            "额外输出清洗前后对照文件，逐处标注被删除/替换的内容，方便审查规则是否误伤。"))
        self.sw_extracted = ToggleSwitch(proc.get("save_extracted", True)); opt2_box.addWidget(self._toggle_row(
            "提取作者话/广告", self.sw_extracted,
            "把剥离出的「作者有话说、广告、求票」等单独保存成一个文件，不直接丢弃。"))
        self.sw_reading = ToggleSwitch(proc.get("reading_layout", False)); opt2_box.addWidget(self._toggle_row(
            "阅读版排版", self.sw_reading,
            "输出适合手机/阅读器浏览的排版：段首缩进、段间距、章节分页，不等同于源格式。"))
        opt2_box.addStretch(1)
        cfg_row.addLayout(opt2_box, 1)
        c2.addLayout(cfg_row)
        lay.addWidget(card2)

        # ===== 操作栏 =====
        action_card = QFrame()
        action_card.setObjectName("actioncard")
        action_card.setStyleSheet("QFrame#actioncard { background: transparent; }")
        action_row = QHBoxLayout(action_card)
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(10)
        self.btn_start = IconButton("play", "开始净化", "primary")
        self.btn_start.setFixedHeight(40)
        self.btn_start.setMinimumWidth(128)
        self.btn_start.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_start.clicked.connect(self._start_process)
        action_row.addWidget(self.btn_start)
        self.btn_preview = IconButton("view", "文本预览", "tonal")
        self.btn_preview.setFixedHeight(40)
        self.btn_preview.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_preview.clicked.connect(self._preview_text)
        action_row.addWidget(self.btn_preview)
        self.progress_label = QLabel("就绪")
        self.progress_label.setObjectName("tp-progress")
        action_row.addWidget(self.progress_label, 1)
        self.process_progress = ProgressBar()
        self.process_progress.setFixedWidth(120)
        action_row.addWidget(self.process_progress)
        lay.addWidget(action_card)

        # ===== 结果区 =====
        log_card = Card()
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(0, 0, 0, 0)
        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setPlaceholderText("处理结果、净化预览将显示在这里…")
        self.output_view.setObjectName("tp-readonly")
        ll.addWidget(self.output_view)
        lay.addWidget(log_card, 1)

        return page

    def _toggle_row(self, label, switch, help: str = "", compact: bool = False):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        lbl = QLabel(label)
        lbl.setObjectName("tp-field")
        h.addWidget(lbl)
        if help:
            h.addWidget(HelpIcon(help))
        if compact:
            # 紧凑模式：标签定宽不拉伸，问号+开关紧跟标签左对齐，
            # 多余空间留在行尾形成列间均衡留白（不再被 QLabel 可拉伸性推到列尾）
            lbl.setMinimumWidth(86)
            lbl.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            h.setSpacing(4)
            h.addWidget(switch)
        else:
            h.addStretch(1)
            h.addWidget(switch)
        return w

    # ---------- 页面2：规则配置 ----------
    def _build_rules_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        p = THEME.p

        # 顶部：规则开关卡片
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(SectionHeading("规则开关 · 按类别分组", accent=True))
        top.addWidget(HelpIcon(
            "每条规则都可独立开关，按「噪声剥离 / OCR 修复 / 结构处理 / "
            "排版标点 / 语言规范」五类分组。\n"
            "· 优先执行开关已按清洗顺序排好，一般无需调整顺序\n"
            "· 关闭规则会即时生效；切换场景模板后规则会回到该模板的默认组合\n"
            "· 建议先用「干跑（只报告）」预览效果再正式处理"))
        hint = QLabel("独立启用 / 禁用每一条规则")
        hint.setObjectName("tp-hint")
        top.addWidget(hint)
        top.addStretch(1)
        btn_reset = IconButton("refresh", "恢复默认", "ghost")
        btn_reset.clicked.connect(self._reset_rules)
        top.addWidget(btn_reset)
        cl.addLayout(top)

        self.rule_scroll = QScrollArea()
        self.rule_scroll.setWidgetResizable(True)
        self.rule_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.rule_container = QWidget()
        self.rule_container.setObjectName("rulecontainer")
        self.rule_container.setStyleSheet("QWidget#rulecontainer { background: transparent; }")
        self.rule_layout = QVBoxLayout(self.rule_container)
        self.rule_layout.setContentsMargins(4, 4, 4, 4)
        self.rule_layout.setSpacing(8)
        self.rule_scroll.setWidget(self.rule_container)
        cl.addWidget(self.rule_scroll, 1)
        lay.addWidget(card, 1)

        # 底部：专名与自定义规则卡片
        card2 = Card()
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(20, 16, 20, 18)
        c2.setSpacing(10)
        c2.addWidget(SectionHeading("专名保护与自定义规则", accent=True))

        proc = self.cfg.get("processing", {})
        grid = QHBoxLayout()
        grid.setSpacing(14)

        wl_col = QVBoxLayout()
        wl_col.setSpacing(5)
        wl_head = QHBoxLayout()
        wl_head.setSpacing(6)
        wl_lbl = QLabel("专名白名单")
        wl_lbl.setObjectName("tp-field")
        wl_head.addWidget(wl_lbl)
        wl_head.addWidget(HelpIcon(
            "列入白名单的词条在清洗时受保护，不会被删除、改写或纠错。\n"
            "例如人名「林黛玉」、门派「逍遥派」、独创招式「九阴真经」。\n"
            "多个词条用英文逗号分隔。"))
        wl_head.addStretch(1)
        wl_col.addLayout(wl_head)
        wl_desc = QLabel("逗号分隔，命中则跳过清洗与改写")
        wl_desc.setObjectName("tp-hintsm")
        wl_col.addWidget(wl_desc)
        self.whitelist_edit = QLineEdit()
        self.whitelist_edit.setPlaceholderText("例如：林黛玉,贾宝玉,逍遥派,九阴真经")
        self.whitelist_edit.setText(",".join(proc.get("whitelist", [])))
        wl_col.addWidget(self.whitelist_edit)
        grid.addLayout(wl_col, 1)

        bl_col = QVBoxLayout()
        bl_col.setSpacing(5)
        bl_head = QHBoxLayout()
        bl_head.setSpacing(6)
        bl_lbl = QLabel("黑名单词条")
        bl_lbl.setObjectName("tp-field")
        bl_head.addWidget(bl_lbl)
        bl_head.addWidget(HelpIcon(
            "黑名单中的词条在清洗时会被整体删除。\n"
            "适合处理固定出现的广告语、口误、重复开场白。\n"
            "多个词条用英文逗号分隔；注意黑名单优先级高于白名单。"))
        bl_head.addStretch(1)
        bl_col.addLayout(bl_head)
        bl_desc = QLabel("逗号分隔，直接从正文删除")
        bl_desc.setObjectName("tp-hintsm")
        bl_col.addWidget(bl_desc)
        self.blacklist_edit = QLineEdit()
        self.blacklist_edit.setPlaceholderText("例如：本书首发,首发于,评论有奖")
        self.blacklist_edit.setText(",".join(proc.get("blacklist", [])))
        bl_col.addWidget(self.blacklist_edit)
        grid.addLayout(bl_col, 1)
        c2.addLayout(grid)

        cr_head = QHBoxLayout()
        cr_head.setSpacing(6)
        cr_lbl = QLabel("自定义正则规则（每行一条：正则 => 替换文本，替换可留空）")
        cr_lbl.setObjectName("tp-field")
        cr_head.addWidget(cr_lbl)
        cr_head.addWidget(HelpIcon(
            "用正则表达式处理规则列表覆盖不到的清洗需求。\n"
            "格式：每行一条「正则 => 替换文本」，替换文本可留空（表示删除匹配内容）。\n"
            "· 正则使用 Python 语法，可用 \\\\1 引用捕获组\n"
            "· 以 # 或 // 开头的行是注释，会被忽略\n"
            "示例：\n"
            "  本章首发于.*?\\n? =>\n"
            "  (\\\\d{4})年(\\\\d{1,2})月 => \\\\1-\\\\2月"))
        cr_head.addStretch(1)
        c2.addLayout(cr_head)
        self.custom_rules_edit = QPlainTextEdit()
        self.custom_rules_edit.setPlaceholderText(
            "例如：\n本章首发于.*?\\n? => \nPS[:：].* => \n(\\d{4})年(\\d{1,2})月 => \\1-\\2月")
        self.custom_rules_edit.setFixedHeight(70)
        cr_lines = []
        for r in proc.get("custom_rules", []):
            if r.get("pattern"):
                cr_lines.append(f"{r.get('pattern', '')} => {r.get('replacement', '')}")
        self.custom_rules_edit.setPlainText("\n".join(cr_lines))
        c2.addWidget(self.custom_rules_edit)

        lay.addWidget(card2)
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
            ("noise", "噪声剥离", "funnel"),
            ("ocr", "OCR 修复", "sparkle"),
            ("structure", "结构处理", "document"),
            ("format", "排版标点", "edit"),
            ("language", "语言规范", "check"),
        ]
        self.rule_switches = {}
        proc = self.cfg.get("processing", {})
        rules = RuleSet(proc.get("template", "webnovel"))
        overrides = proc.get("rule_overrides", {})
        for cat, cat_name, glyph in cats:
            specs = [r for r in DEFAULT_RULES if r.category == cat]
            # 分类标题行：图标 + 名称 + 数量徽章
            head = QHBoxLayout()
            head.setSpacing(8)
            ic = GlyphIcon(glyph, 18, "accent")
            ic.setStyleSheet("background: transparent;")
            head.addWidget(ic, 0, Qt.AlignVCenter)
            cat_lbl = QLabel(cat_name)
            cat_lbl.setObjectName("tp-cat")
            head.addWidget(cat_lbl)
            badge = QLabel(str(len(specs)))
            badge.setObjectName("tp-count-badge")
            head.addWidget(badge)
            head.addStretch(1)
            self.rule_layout.addLayout(head)
            # 规则项：QGridLayout 三列，均分宽度、开关紧凑左对齐（缩小行内留白）
            from PySide6.QtWidgets import QGridLayout
            grid = QGridLayout()
            grid.setSpacing(8)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(2, 1)
            for i, spec in enumerate(specs):
                sw = ToggleSwitch(overrides.get(spec.id, rules.is_enabled(spec.id)))
                self.rule_switches[spec.id] = sw
                grid.addWidget(self._toggle_row(
                    spec.name, sw,
                    RULE_HELP.get(spec.id, "当前模板对该规则的默认说明。"), compact=True),
                    i // 3, i % 3)
            self.rule_layout.addLayout(grid)
            self.rule_layout.addSpacing(8)

    def _reset_rules(self):
        self.cfg.setdefault("processing", {})["rule_overrides"] = {}
        save_config(self.cfg)
        self._build_rule_toggles()
        Toast(self, "已恢复模板默认规则", "success").pop(self)

    def _on_template_changed(self):
        key = self.tpl_combo.currentData()
        proc = self.cfg.setdefault("processing", {})
        proc["template"] = key
        # I12（v1.4.8 / H-20）：切模板不覆盖用户手动开关，rule_overrides 原样保留；
        # 仅「恢复模板默认」按钮（_reset_rules）会清空 overrides。
        save_config(self.cfg)
        # 同步模板说明
        try:
            hint = SCENE_TEMPLATES.get(key, {}).get("description") or \
                   SCENE_TEMPLATES.get(key, {}).get("desc") or \
                   "针对当前场景优化的去噪、结构与排版规则"
            self.tpl_hint.setText(hint)
        except Exception:
            pass
        self._build_rule_toggles()

    # ---------- 页面3：批量处理 ----------
    def _build_batch_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        p = THEME.p

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(13)
        cl.addWidget(SectionHeading("选择书库 / 文件夹", accent=True))
        hint = QLabel("自动扫描支持格式的文件并逐个处理")
        hint.setObjectName("tp-hint")
        cl.addWidget(hint)

        row = QHBoxLayout()
        row.setSpacing(8)
        ico = GlyphIcon("folder", 20, "")
        row.addWidget(ico, 0, Qt.AlignVCenter)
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
        opt_row.setSpacing(24)
        self.sw_recursive = ToggleSwitch(True); opt_row.addWidget(self._toggle_row(
            "递归子目录", self.sw_recursive,
            "扫描所选文件夹时是否包含其下所有子文件夹。关闭则只处理当前层。"))
        self.sw_resume = ToggleSwitch(True); opt_row.addWidget(self._toggle_row(
            "断点续跑", self.sw_resume,
            "批量中断后再次开始时，跳过已处理成功的文件，从上次未完成的位置继续。"))
        opt_row.addWidget(QLabel("并发数"))
        self.workers_spin = ArrowSpinBox()
        self.workers_spin.setRange(1, 16)
        self.workers_spin.setValue(self.cfg.get("processing", {}).get("max_workers", 4))
        self.workers_spin.setFixedWidth(70)
        opt_row.addWidget(self.workers_spin)
        opt_row.addWidget(HelpIcon(
            "同时处理几个文件。数值越大越快，但 CPU/内存占用更高；"
            "小内存机器建议 1~2，普通电脑 4 即可。"))
        opt_row.addStretch(1)
        cl.addLayout(opt_row)

        action = QHBoxLayout()
        action.setSpacing(10)
        self.btn_batch_start = IconButton("rocket", "开始批量处理", "primary")
        self.btn_batch_start.setFixedHeight(40)
        self.btn_batch_start.clicked.connect(self._start_batch)
        action.addWidget(self.btn_batch_start)
        self.btn_batch_cancel = QPushButton("取消")
        self.btn_batch_cancel.setObjectName("danger")
        self.btn_batch_cancel.setFixedHeight(40)
        self.btn_batch_cancel.clicked.connect(self._cancel_batch)
        self.btn_batch_cancel.setEnabled(False)
        action.addWidget(self.btn_batch_cancel)
        self.batch_progress = QLabel("就绪")
        self.batch_progress.setObjectName("tp-progress")
        action.addWidget(self.batch_progress, 1)
        self.batch_progress_bar = ProgressBar()
        self.batch_progress_bar.setFixedWidth(140)
        action.addWidget(self.batch_progress_bar)
        cl.addLayout(action)
        lay.addWidget(card)

        log_card = Card()
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(0, 0, 0, 0)
        self.batch_log = QPlainTextEdit()
        self.batch_log.setReadOnly(True)
        self.batch_log.setObjectName("tp-readonly")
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
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        p = THEME.p

        # 顶部概览：评分环 + 指标卡
        overview = QHBoxLayout()
        overview.setSpacing(14)

        score_card = Card()
        score_card.setFixedWidth(180)
        sc = QHBoxLayout(score_card)
        sc.setContentsMargins(16, 10, 14, 10)
        sc.setSpacing(12)
        self.score_ring = ScoreRing(0, 84)
        sc.addWidget(self.score_ring)
        score_col = QVBoxLayout()
        score_col.setSpacing(3)
        sc_title = QLabel("质量评分")
        sc_title.setObjectName("tp-field")
        self.score_badge = StatusBadge("待处理", "info")
        score_col.addWidget(sc_title)
        score_col.addWidget(self.score_badge)
        score_col.addStretch(1)
        sc.addLayout(score_col)
        overview.addWidget(score_card)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self.stat_chapters = StatTile("章节数", "--", p.accent, "document")
        self.stat_words = StatTile("总字数", "--", p.success, "chart")
        self.stat_hits = StatTile("命中规则", "--", p.warning, "sparkle")
        self.stat_dup = StatTile("重复率", "--", p.danger, "refresh")
        for s in (self.stat_chapters, self.stat_words, self.stat_hits, self.stat_dup):
            c = Card()
            c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            c.setMinimumHeight(92)
            cc = QVBoxLayout(c)
            cc.setContentsMargins(0, 0, 0, 0)
            cc.addWidget(s)
            metrics.addWidget(c)
        overview.addLayout(metrics, 1)
        lay.addLayout(overview)

        # 报告详情
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(SectionHeading("处理报告与问题列表", accent=True))
        head.addStretch(1)
        self.report_status = StatusBadge("暂无数据", "info")
        head.addWidget(self.report_status)
        cl.addLayout(head)
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setObjectName("tp-readonly")
        cl.addWidget(self.report_view, 1)
        lay.addWidget(card, 1)

        btn_row = QHBoxLayout()
        b1 = IconButton("folder", "打开输出文件夹", "soft")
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
        score = int(r.quality.score)
        self.score_ring.set_value(score)
        kind = "success" if score >= 80 else ("warning" if score >= 55 else "danger")
        label = "优秀" if score >= 80 else ("良好" if score >= 55 else "待改进")
        self.score_badge.set_kind(kind)
        self.score_badge.setText(label)
        self.report_status.set_kind(kind)
        self.report_status.setText(f"{len(r.quality.issues)} 个问题")
        self.stat_chapters.set_value(str(len(doc.chapters)))
        self.stat_words.set_value(f"{sum(c.word_count for c in doc.chapters):,}")
        self.stat_hits.set_value(str(len(r.hits)))
        self.stat_dup.set_value(f"{r.quality.duplicate_rate:.1%}")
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
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        p = THEME.p
        t = self.cfg.get("theme", {})
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        host.setObjectName("settinghost")
        host.setStyleSheet("QWidget#settinghost { background: transparent; }")
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 4, 0)
        hl.setSpacing(14)

        # 外观卡片
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(12)
        cl.addWidget(SectionHeading("外观主题", accent=True))

        # 皮肤预览卡（三张）
        preset_row = QHBoxLayout()
        preset_row.setSpacing(12)
        self.preset_cards = {}
        preset_colors = {
            "acrylic": ("#6C9BFF", "#1B2740"),
            "monet": ("#D0BCFF", "#3A2E58"),
            "miuix": ("#3D8BFF", "#1C3054"),
        }
        for key in PRESET_ORDER:
            accent_c, bg_c = preset_colors.get(key, (p.accent, p.bg))
            pc = QFrame()
            pc.setObjectName("preset_card")
            pc.setCursor(Qt.PointingHandCursor)
            pc.setFixedHeight(92)
            pc.setStyleSheet(
                f"QFrame#preset_card {{ background: {bg_c}; border: 2px solid transparent; "
                f"border-radius: 12px; }}")
            pcl = QVBoxLayout(pc)
            pcl.setContentsMargins(12, 10, 12, 10)
            pcl.setSpacing(6)
            # 迷你预览条
            preview = QFrame()
            preview.setFixedHeight(26)
            preview.setStyleSheet(
                f"background: {rgba(accent_c, 0.22)}; border-radius: 6px;")
            pv_l = QHBoxLayout(preview)
            pv_l.setContentsMargins(6, 0, 6, 0)
            pv_l.setSpacing(4)
            dot = QLabel(); dot.setFixedSize(6, 6)
            dot.setStyleSheet(f"background: {accent_c}; border-radius: 3px;")
            pv_l.addWidget(dot)
            bar = QLabel(); bar.setFixedSize(38, 5)
            bar.setStyleSheet(f"background: {rgba(accent_c, 0.65)}; border-radius: 2px;")
            pv_l.addWidget(bar)
            pv_l.addStretch(1)
            pcl.addWidget(preview)
            name = QLabel(PRESET_LABELS[key])
            name.setStyleSheet(f"color: #FFFFFF; font-size: 12px; font-weight: 600;")
            pcl.addWidget(name)
            preset_row.addWidget(pc)
            self.preset_cards[key] = pc
            pc.mousePressEvent = lambda e, k=key: self._select_preset(k)
        cl.addLayout(preset_row)

        # 皮肤说明
        self.preset_hint = QLabel(PRESET_HINTS.get(t.get("preset", "acrylic"), ""))
        self.preset_hint.setObjectName("tp-hint")
        cl.addWidget(self.preset_hint)

        cl.addWidget(Divider())

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(QLabel("明暗模式"))
        self.mode_combo = QComboBox()
        for label, key in [("跟随系统", "auto"), ("浅色", "light"), ("深色", "dark")]:
            self.mode_combo.addItem(label, key)
        mi = self.mode_combo.findData(t.get("mode", "auto"))
        if mi >= 0:
            self.mode_combo.setCurrentIndex(mi)
        self.mode_combo.currentIndexChanged.connect(self._on_theme_changed)
        row.addWidget(self.mode_combo)
        row.addSpacing(10)
        self.sw_blur = ToggleSwitch(t.get("blur", True))
        self.sw_blur.toggled.connect(self._on_theme_changed)
        row.addWidget(self._toggle_row(
            "毛玻璃模糊", self.sw_blur,
            "窗口背景的毛玻璃透光效果（亚克力皮肤可用）。关闭后为略实心的底色，"
            "视觉更稳重，低配置电脑上也能减少渲染开销。"))
        row.addStretch(1)
        cl.addLayout(row)
        hl.addWidget(card)

        # 隐藏的 combo（保留 API 兼容：其他地方引用 preset_combo）
        self.preset_combo = QComboBox()
        for key in PRESET_ORDER:
            self.preset_combo.addItem(PRESET_LABELS[key], key)
        pi = self.preset_combo.findData(t.get("preset", "acrylic"))
        if pi >= 0:
            self.preset_combo.setCurrentIndex(pi)
        self.preset_combo.setCurrentIndex(pi if pi >= 0 else 0)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_combo_changed)
        self.preset_combo.setVisible(False)

        # OCR 卡片
        card2 = Card()
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(20, 16, 20, 18)
        c2.setSpacing(10)
        c2.addWidget(SectionHeading("OCR 引擎", accent=True))
        info = QLabel("OCR 引擎（RapidOCR + ONNXRuntime）已内置，可离线识别扫描版 PDF 图片文字。首次使用会加载模型。")
        info.setWordWrap(True)
        info.setObjectName("tp-about")
        c2.addWidget(info)
        ocr_row = QHBoxLayout()
        ocr_row.setSpacing(10)
        self.btn_ocr_check = IconButton("search", "检测 OCR 引擎", "soft")
        self.btn_ocr_check.clicked.connect(self._check_ocr)
        ocr_row.addWidget(self.btn_ocr_check)
        self.ocr_status = QLabel("未检测")
        self.ocr_status.setObjectName("tp-progress")
        ocr_row.addWidget(self.ocr_status)
        ocr_row.addStretch(1)
        c2.addLayout(ocr_row)
        hl.addWidget(card2)

        # 关于卡片
        card3 = Card()
        c3 = QVBoxLayout(card3)
        c3.setContentsMargins(20, 16, 20, 18)
        c3.setSpacing(8)
        c3.addWidget(SectionHeading("关于", accent=True))
        about_row = QHBoxLayout()
        about_row.setSpacing(14)
        about_ico = QLabel()
        about_ico.setFixedSize(56, 56)
        about_ico.setPixmap(icon_pixmap(56))
        about_ico.setStyleSheet("background: transparent;")
        about_row.addWidget(about_ico, 0, Qt.AlignTop)
        about = QLabel(f"{APP_NAME}  v{APP_VERSION}\n"
                       "多格式文本净化 · 小说去广告去水印 · 章节整理 · 排版规范化\n"
                       "玻璃风格 UI 参考 DailyChecker，全部处理在本地离线完成。")
        about.setWordWrap(True)
        about.setObjectName("tp-about")
        about_row.addWidget(about, 1)
        c3.addLayout(about_row)
        hl.addWidget(card3)
        hl.addStretch(1)

        scroll.setWidget(host)
        lay.addWidget(scroll, 1)

        # 保存按钮
        save_row = QHBoxLayout()
        b = QPushButton("保存设置")
        b.setObjectName("primary")
        b.setFixedWidth(120)
        b.clicked.connect(self._save_settings)
        save_row.addWidget(b)
        save_row.addStretch(1)
        lay.addLayout(save_row)

        self._update_preset_cards()
        return page

    def _select_preset(self, key):
        """点击皮肤预览卡切换皮肤。"""
        idx = self.preset_combo.findData(key)
        if idx >= 0 and idx != self.preset_combo.currentIndex():
            self.preset_combo.setCurrentIndex(idx)
        else:
            self._apply_preset_visual()

    def _on_preset_combo_changed(self):
        self._apply_preset_visual()
        self._on_theme_changed()

    def _apply_preset_visual(self):
        """同步皮肤卡的选中边框与说明文字。"""
        p = THEME.p
        current = self.preset_combo.currentData()
        preset_bg = {"acrylic": "#1B2740", "monet": "#3A2E58", "miuix": "#1C3054"}
        for key, card in getattr(self, "preset_cards", {}).items():
            bg = preset_bg.get(key, "#1B2740")
            if key == current:
                card.setStyleSheet(
                    f"QFrame#preset_card {{ background: {bg}; "
                    f"border: 2px solid {p.accent}; border-radius: 12px; }}")
            else:
                card.setStyleSheet(
                    f"QFrame#preset_card {{ background: {bg}; "
                    f"border: 2px solid transparent; border-radius: 12px; }}")
        try:
            self.preset_hint.setText(PRESET_HINTS.get(current, ""))
        except Exception:
            pass

    def _update_preset_cards(self):
        self._apply_preset_visual()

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
        self._apply_preset_visual()
        # 让自带内联样式的控件重刷主题色
        for w in self.findChildren(QWidget):
            refresh = getattr(w, "refresh_theme", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:
                    pass
            w.update()
        # 侧栏状态卡与皮肤预览卡含写死的主题色，重建
        self._refresh_theme_cards()
        save_config(self.cfg)

    def _refresh_theme_cards(self):
        p = THEME.p
        # 侧栏状态卡
        sc = self.findChild(QFrame, "sidestatus")
        if sc is not None:
            sc.setStyleSheet(
                f"QFrame#sidestatus {{ background: {rgba(p.accent, 0.08)}; "
                f"border: 1px solid {rgba(p.accent, 0.14)}; border-radius: 10px; }}")
        # 皮肤预览卡：选中态用主题强调色
        self._apply_preset_visual()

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
        self.progress_label.setText(f"{stage} · {cur}%")
        self.process_progress.set_value(cur)

    def _on_process_done(self, doc):
        self.btn_start.setEnabled(True)
        self.process_progress.set_value(100)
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
        self.process_progress.set_value(0)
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
        if total:
            self.batch_progress_bar.set_value(int(done * 100 / total))
        self.batch_log.appendPlainText(f"[{done}/{total}] {name}")

    def _on_batch_done(self, results):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_cancel.setEnabled(False)
        self.batch_progress_bar.set_value(100)
        ok = sum(1 for v in results.values() if v[0] == "done")
        fail = sum(1 for v in results.values() if v[0] == "failed")
        self.batch_progress.setText(f"完成：成功 {ok}，失败 {fail}")
        self.batch_log.appendPlainText(f"\n=== 批量完成：成功 {ok}，失败 {fail} ===")
        Toast(self, f"批量完成：成功 {ok}", "success").pop(self)

    def _on_batch_failed(self, msg):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_cancel.setEnabled(False)
        self.batch_progress_bar.set_value(0)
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
        self.cfg["geometry"] = {"width": self.width(), "height": self.height(),
                                "x": self.x(), "y": self.y()}
        save_config(self.cfg)
        e.accept()


# ------------------------------------------------------------------ 入口

def _make_scanned_pdf_sample(path: str) -> None:
    """生成真实扫描 PDF（仅含图片、无文本层），供 --selftest 端到端验证 OCR。"""
    from core.ocr_engine import _get_pymupdf
    from PIL import Image, ImageDraw, ImageFont

    fitz = _get_pymupdf()
    if fitz is None:
        raise RuntimeError("PyMuPDF 不可用")

    img = Image.new("RGB", (1000, 300), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 48)
    except Exception:
        font = ImageFont.load_default()
    draw.text((40, 50), "SCAN PDF OCR 2026", fill="black", font=font)
    draw.text((40, 150), "第一章 扫描件测试", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = fitz.open()
    page = doc.new_page(width=500, height=150)
    page.insert_image(fitz.Rect(0, 0, 500, 150), stream=buf.getvalue())
    doc.save(path)
    doc.close()


def run_selftest() -> int:
    """打包后自检：验证核心处理、OCR 引擎与扫描 PDF OCR 在 exe 内可用，结果写入日志文件。"""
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
    # v1.4.8：真实扫描 PDF（无文本层）端到端检查，覆盖 fitz 渲染 → pypdf 分派 → RapidOCR
    sample = os.path.join(ROOT, "config", "_selftest_scan.pdf")
    try:
        from core.ocr_engine import pdf_render_available
        if not pdf_render_available():
            lines.append("[扫描PDF OCR] FAIL (PyMuPDF/fitz 不可用)")
            code = 1
        else:
            _make_scanned_pdf_sample(sample)
            doc3 = pipeline_mod.Pipeline({
                "output_formats": [], "save_report": False,
                "use_ocr": True, "template": "webnovel",
            }).process_file(sample)
            scan_text = doc3.full_text()
            hit = doc3.is_scanned and ("SCAN" in scan_text.upper() or "扫描" in scan_text)
            lines.append(f"[扫描PDF OCR] {'OK' if hit else 'FAIL'} "
                         f"扫描件={doc3.is_scanned} 识别={scan_text[:60]!r}")
            if not hit:
                code = 1
    except Exception as e:
        lines.append(f"[扫描PDF OCR] FAIL {e!r}")
        code = 1
    finally:
        try:
            if os.path.exists(sample):
                os.remove(sample)
        except OSError:
            pass
    lines.append(f"=== 结果: {'通过' if code == 0 else '失败'} ===")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return code


def _setup_default_font(app):
    """全局基准字体：拉丁优先 Segoe UI、中文回退微软雅黑 UI。

    显式开启 Full Hinting，让 125% / 150% 缩放下的小字号中文笔画对齐像素，
    与 ClearType 亚像素渲染配合得到锐利的字形。
    """
    f = QFont()
    f.setFamilies(UI_FONT_FAMILIES)
    f.setPixelSize(13)
    f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(f)


def main():
    prune_old_logs()
    if "--selftest" in sys.argv:
        sys.exit(run_selftest())
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    _setup_default_font(app)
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

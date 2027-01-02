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
import time
import traceback

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QGuiApplication, QIcon, QLinearGradient,
                           QPainter, QPen, QPixmap, QTextCursor)
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDoubleSpinBox,
                               QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QTextEdit, QVBoxLayout, QWidget)

import diag
import core.pipeline as pipeline_mod
from core.batch import (BatchProcessor, BatchState, BatchTask, aggregate_stats,
                        collect_doc_stats, format_stats_text, scan_folder)
from core.parsers import SUPPORTED
from core.rules import SCENE_TEMPLATES, RuleSet
from theme import (THEME, build_qss, qc, rgba, UI_FONT_FAMILIES)
from backdrop import BACKDROP
from widgets import (Card, NavButton, ToggleSwitch, SegmentedControl,
                     Toast, SectionHeading, StatusBadge, ProgressBar,
                     ScoreRing, HelpIcon, GlyphIcon, IconButton, ArrowSpinBox,
                     ChoiceButton, MetricCell)

APP_VERSION = "1.8.11"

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
    "price_info": "删除「价格：/售价：/定价：/充值：」等站点价签行。",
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
    "traditional": "繁简转换总开关（方向在「处理中心」互斥选择：转简体 / 转繁体；对书名与章节标题同样生效）。",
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
    """资源路径（兼容 PyInstaller 单文件 / onedir 目录模式：_MEIPASS 即 _internal）。"""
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


# ---------------------------------------------------------------- 单实例（v1.8.11）
# 两个窗口同时跑会并发写 config、争抢同一输出目录，批量线程还会互抢 OCR/模型
# 资源拖慢两边。用 Windows 命名互斥体限制为单实例：二次启动把已有窗口切回前台
# 后退出。实现与 maa 发布器同款（句柄持有到进程结束，无残留）。
_single_instance_handle = None


def _instance_mutex_name():
    """按程序目录生成互斥体名：同一份程序只允许一个实例，
    不同目录下的两份副本互不影响（各自写自己的 config）。"""
    import hashlib
    h = hashlib.sha1(str(ROOT).lower().encode("utf-8")).hexdigest()[:10]
    return f"Local\\TextPurifier_{h}"


def acquire_single_instance():
    """'primary'=本进程唯一实例；'activated'=已切回旧窗口；'blocked'=有实例但没找到窗口。"""
    global _single_instance_handle
    if os.name != "nt":
        return "primary"          # 非 Windows 不做限制
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        # Win32 成功调用不保证清除 last error：若此前某 API 恰好残留 183，
        # 首次启动会被误判成「已有实例」而错误退出。调用前先清零。
        ctypes.set_last_error(0)
        _single_instance_handle = k32.CreateMutexW(None, False, _instance_mutex_name())
        # 句柄一直持有到进程结束，互斥体随之释放（不会像 QLocalServer 那样留残留）
        if ctypes.get_last_error() != 183:      # ERROR_ALREADY_EXISTS
            return "primary"
    except Exception:
        return "primary"          # 检测失败时不要阻塞正常使用

    # 已有实例：把它的窗口切到前台。首个实例可能还在初始化，稍等重试。
    try:
        import ctypes
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        title = f"{APP_NAME} v{APP_VERSION}"
        for _ in range(50):
            hwnd = u32.FindWindowW(None, title)
            if hwnd:
                if u32.IsIconic(hwnd):
                    u32.ShowWindow(hwnd, 9)       # SW_RESTORE
                u32.BringWindowToTop(hwnd)
                u32.SetForegroundWindow(hwnd)
                return "activated"
            time.sleep(0.16)
    except Exception:
        pass
    return "blocked"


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
        "dry_run": False,
        "optimize_title": False, "zh_convert": "auto",
        "overwrite_original": False, "add_suffix": False, "keep_original": False,
        "filename_template": "{书名}-{作者}",
        "batch_recursive": True, "batch_resume": True,
        "whitelist": [], "blacklist": [], "custom_rules": [],
        "rule_overrides": {},
    },
    "geometry": {"width": 1180, "height": 780, "x": None, "y": None},
    # v1.8.8：我的处理方案（名称 → 选项子集；切换即套用到设置页）
    "schemes": {},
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


def parse_custom_rules_text(text):
    """解析自定义替换规则文本（每行 ``正则 => 替换``）（v1.8.8）。

    返回 ``(rules, errors)``：rules 为可直接给 pipeline 的规则 dict 列表；
    errors 为 ``[(行号, 说明), ...]``，非法正则不再静默丢弃而是回报给界面。
    替换文本里的 ``\\n`` / ``\\t`` 会被还原为换行 / 制表符。
    """
    rules, errors = [], []
    idx = 0
    for lineno, raw in enumerate(str(text or "").splitlines(), 1):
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
        except re.error as e:
            errors.append((lineno, "正则语法错误：%s" % e))
            continue
        repl = repl.replace("\\n", "\n").replace("\\t", "\t")
        idx += 1
        rules.append({"name": f"custom_{idx}", "pattern": pattern,
                      "replacement": repl, "enabled": True})
    return rules, errors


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
                doc = p.process_text(self.text_content, self.basename or "文本")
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

    def __init__(self, source_dir, options, rules_dict, max_workers, resume, recursive,
                 only_failed=False, limit=0):
        super().__init__()
        self.source_dir = source_dir
        self.options = options
        self.rules_dict = rules_dict
        self.max_workers = max_workers
        self.resume = resume
        self.recursive = recursive
        self.only_failed = bool(only_failed)
        # 试跑（v1.8.7）：limit > 0 时只处理扫描结果的前 N 个文件，
        # 且状态 / 日志写到独立的 batch_trial_* 文件，不污染断点续跑记录
        self.limit = max(0, int(limit or 0))
        self.processor = None

    def run(self):
        try:
            state_path = os.path.join(ROOT, "config", "batch_state.json")
            log_path = os.path.join(ROOT, "config", "batch.log")
            if self.limit and not self.only_failed:
                state_path = os.path.join(ROOT, "config", "batch_trial_state.json")
                log_path = os.path.join(ROOT, "config", "batch_trial.log")
            if self.only_failed:
                # 只重试上次批量里 status == failed 的文件（v1.8.6）
                st = BatchState.load(state_path)
                tasks = []
                for pth, rec in (st.tasks or {}).items():
                    if not isinstance(rec, dict) or rec.get("status") != "failed":
                        continue
                    if not os.path.isfile(pth):
                        continue
                    rel = rec.get("rel_path") or os.path.relpath(pth, self.source_dir)
                    tasks.append(BatchTask(pth, rel))
                tasks.sort(key=lambda t: t.rel_path)
            else:
                tasks = scan_folder(self.source_dir, recursive=self.recursive)
                if self.limit:
                    tasks = tasks[:self.limit]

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
                return (doc.report.output_path or "", collect_doc_stats(doc))

            bp = BatchProcessor(proc, max_workers=self.max_workers,
                                state_path=state_path, log_path=log_path,
                                source_dir=self.source_dir)
            self.processor = bp
            # 日志头部记录版本与时间，便于追溯每次批量使用的程序版本
            trial_mark = (f"（试跑前 {self.limit} 个）"
                          if self.limit and not self.only_failed else "")
            bp._log(f"=== 文本净化器 v{APP_VERSION} · 批量开始"
                    f"{'（仅重试失败项）' if self.only_failed else ''}{trial_mark} · "
                    f"{time.strftime('%Y-%m-%d %H:%M:%S')} · 源目录: {self.source_dir} ===")
            results = bp.run(tasks, resume=(self.resume and not self.only_failed),
                             progress=lambda d, t, name: self.progress.emit(d, t, name))
            self.finished_ok.emit({k: (v.status, v.error, v.stats) for k, v in results.items()})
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

class DiffPreviewDialog(QDialog):
    """净化前后对比预览：原文/净化文并排，命中处高亮（v1.8.8 支持逐处跳转）。"""

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.setWindowTitle("净化前后对比预览")
        self.resize(1080, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        from PySide6.QtGui import QTextCharFormat
        r = doc.report
        hits = len(r.hits)
        head = QLabel(
            f"{os.path.basename(r.source_path) or '文本粘贴'} · "
            f"命中 {hits} 处 · 评分 {r.quality.score:.0f} 分 · "
            f"左侧原文 / 右侧净化后，高亮处为命中修改")
        head.setObjectName("tp-hint")
        head.setWordWrap(True)
        lay.addWidget(head)

        from PySide6.QtWidgets import QSplitter
        split = QSplitter(Qt.Horizontal)
        self.left_view = QTextEdit()
        self.right_view = QTextEdit()
        for v in (self.left_view, self.right_view):
            v.setReadOnly(True)
            v.setLineWrapMode(QTextEdit.NoWrap)
            v.setObjectName("tp-readonly")
        split.addWidget(self.left_view)
        split.addWidget(self.right_view)
        split.setSizes([540, 540])
        lay.addWidget(split, 1)

        row = QHBoxLayout()
        self.jump_lbl = QLabel("")
        self.jump_lbl.setObjectName("tp-hint")
        row.addWidget(self.jump_lbl)
        self.btn_prev_hit = QPushButton("◀ 上一处")
        self.btn_prev_hit.setObjectName("soft")
        self.btn_prev_hit.clicked.connect(lambda: self._jump(-1))
        row.addWidget(self.btn_prev_hit)
        self.btn_next_hit = QPushButton("下一处 ▶")
        self.btn_next_hit.setObjectName("soft")
        self.btn_next_hit.clicked.connect(lambda: self._jump(1))
        row.addWidget(self.btn_next_hit)
        row.addStretch(1)
        btn = QPushButton("关闭")
        btn.setObjectName("soft")
        btn.clicked.connect(self.accept)
        row.addWidget(btn)
        lay.addLayout(row)

        # —— 填充内容：difflib 对齐原文/净化后，变更行与命中块高亮 ——
        originals = doc.original_blocks or [b.text for b in doc.blocks]
        cleaned = [b.text for b in doc.blocks]
        import difflib
        left_changed, right_changed = set(), set()
        sm = difflib.SequenceMatcher(a=originals, b=cleaned, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag != "equal":
                left_changed.update(range(i1, i2))
                right_changed.update(range(j1, j2))
        for h in r.hits:
            if 0 <= h.block_index < len(cleaned):
                right_changed.add(h.block_index)
        hl = QTextCharFormat()
        hl.setBackground(QBrush(QColor(255, 180, 0, 70)))

        def _fill(view, texts, mark_changed):
            cursor = view.textCursor()
            first = True
            positions = []
            for i, t in enumerate(texts):
                if not first:
                    cursor.insertText("\n\n")
                first = False
                start = cursor.position()
                if i in mark_changed:
                    cursor.insertText(t)
                    c2 = view.textCursor()
                    c2.setPosition(start)
                    c2.setPosition(cursor.position(), QTextCursor.KeepAnchor)
                    c2.setCharFormat(QTextCharFormat(hl))
                else:
                    cursor.insertText(t)
                positions.append((start, view.textCursor().position()))
            # 光标放回文首（填充过程会把视图光标留在末尾）
            cur = view.textCursor()
            cur.setPosition(0)
            view.setTextCursor(cur)
            return positions

        self._left_pos = _fill(self.left_view, originals, left_changed)
        self._right_pos = _fill(self.right_view, cleaned, right_changed)
        # v1.8.8：命中处逐处跳转（顺序 = 净化后块的顺序）
        self._targets = sorted({h.block_index for h in r.hits
                                if 0 <= h.block_index < len(cleaned)})
        if not self._targets:
            self._targets = sorted(i for i in right_changed if i < len(cleaned))
        self._target_idx = -1
        self._sync_jump()

        # 两侧滚动同步
        self.left_view.verticalScrollBar().valueChanged.connect(
            self.right_view.verticalScrollBar().setValue)
        self.right_view.verticalScrollBar().valueChanged.connect(
            self.left_view.verticalScrollBar().setValue)

    def _sync_jump(self):
        n = len(getattr(self, "_targets", []) or [])
        if hasattr(self, "jump_lbl"):
            self.jump_lbl.setText(("第 %d / %d 处" % (self._target_idx + 1, n))
                                  if n else "没有命中处")
        if hasattr(self, "btn_prev_hit"):
            self.btn_prev_hit.setEnabled(n > 0)
            self.btn_next_hit.setEnabled(n > 0)

    def _jump(self, delta: int):
        """跳到上一处 / 下一处命中（左右视图一起定位）。"""
        targets = getattr(self, "_targets", None) or []
        if not targets:
            return
        self._target_idx = (self._target_idx + delta) % len(targets)
        i = targets[self._target_idx]
        rp = getattr(self, "_right_pos", None) or []
        lp = getattr(self, "_left_pos", None) or []
        if i < len(rp):
            cur = self.right_view.textCursor()
            cur.setPosition(min(rp[i][0], len(self.right_view.toPlainText())))
            self.right_view.setTextCursor(cur)
            self.right_view.ensureCursorVisible()
        if i < len(lp):
            cur = self.left_view.textCursor()
            cur.setPosition(min(lp[i][0], len(self.left_view.toPlainText())))
            self.left_view.setTextCursor(cur)
            self.left_view.ensureCursorVisible()
        self._sync_jump()


class MainWindow(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.worker = None
        self.batch_worker = None
        # 选项自动持久化：连续变更防抖 400ms 后统一写回 config.json
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(lambda: save_config(self.cfg))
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
            ("history", "报告中心", 2),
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
        b.clicked.connect(lambda _=False: self.switch_page(3))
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
        tl.addWidget(btn_min)
        tl.addWidget(btn_max)
        tl.addWidget(btn_close)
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
        self.page_report = self._build_report_page()
        self.page_settings = self._build_settings_page()
        for pg in (self.page_process, self.page_rules,
                   self.page_report, self.page_settings):
            self.stack.addWidget(pg)
        cl.addWidget(self.stack)
        root.addWidget(content, 1)

        self.nav_buttons[0].set_active(True)

        # 选项变更自动持久化（v1.7.2）：任何开关/输入变更都防抖写回 config.json
        for sw in (*self.fmt_switches.values(), self.sw_toc, self.sw_report,
                   self.sw_reading, self.sw_original, self.sw_diff,
                   self.sw_extracted, self.sw_overwrite, self.sw_suffix,
                   self.sw_keep_original, self.sw_dry, self.sw_ocr,
                   self.sw_title_opt, self.sw_recursive, self.sw_resume):
            sw.toggled.connect(self._on_ui_changed)
        self.zh_choice.changed.connect(self._on_ui_changed)
        self.filename_tpl_edit.textChanged.connect(self._on_ui_changed)
        self.workers_spin.valueChanged.connect(self._on_ui_changed)
        self.whitelist_edit.textChanged.connect(self._on_ui_changed)
        self.blacklist_edit.textChanged.connect(self._on_ui_changed)
        self.custom_rules_edit.textChanged.connect(self._on_ui_changed)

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
        titles = ["处理中心", "规则配置", "报告中心", "设置"]
        subtitles = [
            "选择文件或文件夹，配置规则后一键完成文本净化",
            "按需启用清洗规则，保护你的专有名词",
            "查看质量评分、问题列表与规则命中详情",
            "切换皮肤、明暗模式与 OCR 引擎设置",
        ]
        self.title_label.setText(titles[idx])
        self.subtitle_label.setText(subtitles[idx])
        if idx == 2:
            self._refresh_report_page()

    # ---------- 页面1：处理中心 ----------
    def _build_process_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        proc = self.cfg.get("processing", {})

        # ===== 卡片①：输入 =====
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(12)

        h = QHBoxLayout()
        h.addWidget(SectionHeading("① 输入内容", accent=True))
        h.addStretch(1)
        h.addWidget(HelpIcon(
            "三种输入方式：\n"
            "· 文件处理 —— 选择本地 txt/docx/pdf/epub 等单个文件进行净化\n"
            "· 文件夹批量 —— 选择整个文件夹，自动逐个处理并保留目录结构\n"
            "· 文本粘贴 —— 直接把要净化的文字粘贴到输入框（适合片段、章节、网页复制）"))
        self.mode_seg = SegmentedControl(["文件处理", "文件夹批量", "文本粘贴"])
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
        self._path_widgets = [ico, self.path_edit, btn_file, btn_dir]
        cl.addLayout(row)

        # 文件夹批量选项（仅「文件夹批量」模式显示）
        self.batch_opts_box = QWidget()
        batch_row = QHBoxLayout(self.batch_opts_box)
        batch_row.setContentsMargins(28, 0, 0, 0)
        batch_row.setSpacing(14)
        self.sw_recursive = ToggleSwitch(proc.get("batch_recursive", True))
        batch_row.addWidget(self._toggle_row(
            "包含子文件夹", self.sw_recursive,
            "递归扫描所选文件夹下的所有子目录。", compact=True))
        self.sw_resume = ToggleSwitch(proc.get("batch_resume", True))
        batch_row.addWidget(self._toggle_row(
            "断点续跑", self.sw_resume,
            "跳过已完成的任务，可从中断处继续批量处理。", compact=True))
        batch_row.addWidget(QLabel("并发线程"))
        self.workers_spin = ArrowSpinBox()
        self.workers_spin.setRange(1, 16)
        self.workers_spin.setValue(int(proc.get("max_workers", 4) or 4))
        self.workers_spin.setFixedWidth(70)
        batch_row.addWidget(self.workers_spin)
        # 试跑（v1.8.7）：只处理前 N 个文件验证模板效果，不占用断点续跑记录
        batch_row.addWidget(QLabel("试跑前"))
        self.trial_spin = ArrowSpinBox()
        self.trial_spin.setRange(1, 50)
        self.trial_spin.setValue(int(proc.get("batch_trial", 3) or 3))
        self.trial_spin.setFixedWidth(64)
        self.trial_spin.setToolTip("试跑只处理扫描到的前 N 个文件；结果不写入断点续跑记录")
        batch_row.addWidget(self.trial_spin)
        batch_row.addWidget(QLabel("个"))
        self.btn_batch_trial = QPushButton("试跑")
        self.btn_batch_trial.setObjectName("soft")
        self.btn_batch_trial.setFixedHeight(26)
        self.btn_batch_trial.setCursor(Qt.PointingHandCursor)
        self.btn_batch_trial.setToolTip(
            "只处理扫描到的前 N 个文件（见左侧数字），先看效果再整库跑；"
            "试跑结果不占用断点续跑记录")
        self.btn_batch_trial.clicked.connect(lambda: self._start_batch(trial=True))
        batch_row.addWidget(self.btn_batch_trial)
        batch_row.addStretch(1)
        self.batch_opts_box.setVisible(False)
        cl.addWidget(self.batch_opts_box)

        self.text_input = QPlainTextEdit()
        self.text_input.setPlaceholderText("在此粘贴要净化的文本……")
        self.text_input.setMinimumHeight(96)
        self.text_input.setVisible(False)
        cl.addWidget(self.text_input)
        lay.addWidget(card)

        # ===== 卡片②：处理配置（重构 v1.6.1：两行网格，每列等宽、开关对齐）
        # 第一行：场景模板 | 输出格式 | 输出方式
        # 第二行：文件名模板（整行）+ 附加输出（四项并排）
        # 迁往「规则配置」页：OCR 扫描件、干跑、优化文件标题、繁简转换
        card2 = Card()
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(20, 16, 20, 18)
        c2.setSpacing(12)
        c2.addWidget(SectionHeading("② 处理配置", accent=True))

        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(18)

        # 第一列：场景模板（定宽，说明文字固定几行高度，不再被挤压变形）
        tpl_box = QVBoxLayout()
        tpl_box.setSpacing(7)
        tpl_head = QHBoxLayout()
        tpl_head.setSpacing(6)
        tpl_lbl = QLabel("场景模板")
        tpl_lbl.setObjectName("tp-colhead")
        tpl_head.addWidget(tpl_lbl)
        tpl_head.addWidget(HelpIcon(
            "按文本来源选择预设规则组合，一键套用最合适的清洗策略：\n"
            "· 网文 —— 去盗版水印、求票、防盗章（最激进）\n"
            "· 出版小说 —— 温和清洗，保留排版与专名\n"
            "· OCR 扫描书 —— 形近字、断行、标点修复\n"
            "· 英文小说 —— 保留英文大小写与半角标点\n"
            "· LLM 语料 —— 深度去噪去重，输出干净纯文本\n"
            "· 通用文本 —— 文章/网页/公众号归档，温和清洗不改章节\n"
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
        # 初始说明跟着配置里的模板走，不能写死成网文（切过模板后重启会显示错的）
        self.tpl_hint = QLabel(
            str((SCENE_TEMPLATES.get(tpl) or {}).get("desc") or "去水印、求票、防盗章"))
        self.tpl_hint.setWordWrap(True)
        self.tpl_hint.setObjectName("tp-hint")
        self.tpl_hint.setFixedHeight(36)
        tpl_box.addWidget(self.tpl_hint)
        tpl_box.addStretch(1)
        cfg_row.addLayout(tpl_box, 0)

        cfg_row.addWidget(make_vdivider())

        # 第二列：输出格式（五项单列纵排）
        fmt_box = QVBoxLayout()
        fmt_box.setSpacing(6)
        fmt_lbl = QLabel("输出格式")
        fmt_lbl.setObjectName("tp-colhead")
        fmt_head = QHBoxLayout()
        fmt_head.setSpacing(6)
        fmt_head.addWidget(fmt_lbl)
        fmt_head.addWidget(HelpIcon(
            "勾选需要生成的输出文件格式。可多选：\n"
            "· TXT —— 纯文本，通用性最好\n"
            "· Markdown —— 保留章节标题语法\n"
            "· HTML —— 带样式的网页格式\n"
            "· JSON 章节结构 —— 机器可读的章节数据\n"
            "· EPUB —— 电子书格式，适合导入阅读器\n"
            "· Word 文档（.docx）—— 可直接用 Word / WPS 编辑，保留标题与表格"))
        fmt_head.addStretch(1)
        fmt_box.addLayout(fmt_head)
        selected_fmts = set(proc.get("output_formats") or ["txt"])
        self.fmt_switches = {}
        for label, key in [("TXT", "txt"), ("Markdown", "md"), ("HTML", "html"),
                           ("JSON 章节结构", "json"), ("EPUB", "epub"),
                           ("Word 文档", "docx")]:
            sw = ToggleSwitch(key in selected_fmts)
            self.fmt_switches[key] = sw
            fmt_box.addWidget(self._toggle_row(label, sw, label_width=112))
        fmt_box.addStretch(1)
        cfg_row.addLayout(fmt_box, 0)

        cfg_row.addWidget(make_vdivider())

        # 第三列：输出方式（文件去向：覆盖/后缀/保留原件/生成目录/处理报告）
        save_box = QVBoxLayout()
        save_box.setSpacing(6)
        save_lbl = QLabel("输出方式")
        save_lbl.setObjectName("tp-colhead")
        save_box.addWidget(save_lbl)
        self.sw_overwrite = ToggleSwitch(proc.get("overwrite_original", False))
        save_box.addWidget(self._toggle_row(
            "直接覆盖原文件", self.sw_overwrite,
            "输出到源文件所在目录；同格式输出且不加后缀时直接覆盖源文件，建议同时开启「保留转换前原件」。", label_width=112))
        self.sw_suffix = ToggleSwitch(proc.get("add_suffix", False))
        save_box.addWidget(self._toggle_row(
            "添加处理后缀", self.sw_suffix,
            "输出文件名追加「.净化版」后缀；默认关闭，关闭时沿用模板/原文件名命名。", label_width=112))
        self.sw_keep_original = ToggleSwitch(proc.get("keep_original", False))
        save_box.addWidget(self._toggle_row(
            "保留转换前原件", self.sw_keep_original,
            "把转换前的原始文件（如 PDF）复制到输出目录的「原件备份」子目录中。", label_width=112))
        self.sw_toc = ToggleSwitch(proc.get("with_toc", False))
        save_box.addWidget(self._toggle_row(
            "生成目录", self.sw_toc,
            "在净化后的文档开头自动生成章节目录（需要已开启「自动分章」），方便快速跳转阅读。", label_width=112))
        self.sw_report = ToggleSwitch(proc.get("save_report", True))
        save_box.addWidget(self._toggle_row(
            "处理报告", self.sw_report,
            "处理完成后生成详细报告：质量评分、问题列表、规则命中明细，并写入输出目录。", label_width=112))
        save_box.addStretch(1)
        cfg_row.addLayout(save_box, 0)

        cfg_row.addWidget(make_vdivider())

        # 第四列：附加输出（额外产物，可多选）
        opt2_box = QVBoxLayout()
        opt2_box.setSpacing(6)
        opt2_lbl = QLabel("附加输出")
        opt2_lbl.setObjectName("tp-colhead")
        opt2_box.addWidget(opt2_lbl)
        self.sw_original = ToggleSwitch(proc.get("save_original", False))
        opt2_box.addWidget(self._toggle_row(
            "原始版", self.sw_original,
            "保留一份未清洗的原始文本备份，便于随时对照或回滚。", label_width=112))
        self.sw_diff = ToggleSwitch(proc.get("save_diff", False))
        opt2_box.addWidget(self._toggle_row(
            "差异版", self.sw_diff,
            "额外输出清洗前后对照文件，逐处标注被删除/替换的内容，方便审查规则是否误伤。", label_width=112))
        self.sw_extracted = ToggleSwitch(proc.get("save_extracted", True))
        opt2_box.addWidget(self._toggle_row(
            "提取作者话/广告", self.sw_extracted,
            "把剥离出的「作者有话说、广告、求票」等单独保存成一个文件，不直接丢弃。", label_width=112))
        self.sw_reading = ToggleSwitch(proc.get("reading_layout", False))
        opt2_box.addWidget(self._toggle_row(
            "阅读版排版", self.sw_reading,
            "输出适合手机/阅读器浏览的排版：段首缩进、段间距、章节分页，不等同于源格式。", label_width=112))
        opt2_box.addStretch(1)
        cfg_row.addLayout(opt2_box, 0)
        c2.addLayout(cfg_row)

        # 第二行：输出文件名模板（预设样式选择 + 手动编辑）
        tpl_row = QHBoxLayout()
        tpl_row.setSpacing(8)
        tpl_lbl = QLabel("输出文件名模板")
        tpl_lbl.setObjectName("tp-colhead")
        tpl_row.addWidget(tpl_lbl)
        self.filename_tpl_edit = QLineEdit()
        self.filename_tpl_edit.setPlaceholderText("选择预设样式，或手动输入：{书名} {作者} {章节} {日期} 等")
        tpl_val = proc.get("filename_template", "") or "{书名}-{作者}"
        self.filename_tpl_edit.setText(tpl_val)
        tpl_row.addWidget(self.filename_tpl_edit, 1)
        self._tpl_presets = [
            ("{书名}-{作者}", "书名-作者"),
            ("{作者}/{书名}", "作者 / 书名"),
            ("{书名}-{日期}", "书名 - 日期"),
            ("{作者}/{书名}/{章节}", "作者/书名/章节（按章拆分）"),
            ("{书名}/{章节}", "书名/章节（按章拆分）"),
        ]
        self.tpl_preset = ChoiceButton(
            [(t, d) for t, d in self._tpl_presets] + [("__custom__", "自定义…")],
            tpl_val if any(t == tpl_val for t, _ in self._tpl_presets) else "__custom__")
        self.tpl_preset.setToolTip(
            "选择预设样式（默认 书名-作者），也可直接在左侧输入框手动编辑。")
        self.tpl_preset.changed.connect(self._on_tpl_preset)
        self.filename_tpl_edit.textChanged.connect(self._on_tpl_text)
        tpl_row.addWidget(self.tpl_preset)
        tpl_row.addWidget(HelpIcon(
            "按模板生成输出路径，支持变量：\n"
            "  {书名} 书名  {作者} 作者  {原文件名} 源文件名\n"
            "  {章节} 章节标题  {章节数} 共多少章  {日期} YYYYMMDD\n"
            "用 / 创建子目录；模板含 {章节} 时按章拆分输出（epub/json 合并为「全本」）。\n"
            "默认样式：书名-作者；点右侧样式按钮可选预设，也可手动编辑。\n"
            "批量处理同样按此模板批量重命名；清空输入框则使用程序默认命名。"))
        c2.addLayout(tpl_row)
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
        self.btn_preview = IconButton("view", "对比预览", "tonal")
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
        self.btn_batch_pause = QPushButton("暂停批量")
        self.btn_batch_pause.setObjectName("soft")
        self.btn_batch_pause.setFixedHeight(40)
        self.btn_batch_pause.clicked.connect(self._toggle_batch_pause)
        self.btn_batch_pause.setVisible(False)
        action_row.addWidget(self.btn_batch_pause)
        self.btn_batch_cancel = QPushButton("取消批量")
        self.btn_batch_cancel.setObjectName("danger")
        self.btn_batch_cancel.setFixedHeight(40)
        self.btn_batch_cancel.clicked.connect(self._cancel_batch)
        self.btn_batch_cancel.setVisible(False)
        action_row.addWidget(self.btn_batch_cancel)
        self.btn_batch_retry = QPushButton("只重试失败项")
        self.btn_batch_retry.setObjectName("soft")
        self.btn_batch_retry.setFixedHeight(40)
        self.btn_batch_retry.setToolTip("只重新处理上次批量失败的文件，已成功的文件不再重复处理")
        self.btn_batch_retry.clicked.connect(lambda: self._start_batch(only_failed=True))
        self.btn_batch_retry.setVisible(False)
        action_row.addWidget(self.btn_batch_retry)
        self._refresh_batch_retry_btn()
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

        # 批量处理复用处理中心的进度/日志控件（批量界面已并入处理中心）
        self.batch_progress = self.progress_label
        self.batch_progress_bar = self.process_progress
        self.batch_log = self.output_view
        self.btn_batch_start = self.btn_start
        self._batch_mode = False

        return page

    def _toggle_row(self, label, switch, help: str = "", compact: bool = False,
                    label_width: int = 0, inline: bool = False):
        """开关行（v1.7.1）：帮助文案转为悬浮提示，不再放问号图标。

        compact/inline=True —— 开关紧跟标签（用于全局选项条、批量选项行）；
        否则 —— 标签定宽(label_width)后拉伸、开关靠列右缘对齐。
        """
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        lbl = QLabel(label)
        lbl.setObjectName("tp-opt")
        if help:
            lbl.setToolTip(help)
            w.setToolTip(help)
        h.addWidget(lbl)
        if label_width:
            lbl.setFixedWidth(label_width)
            lbl.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if compact or inline:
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
            "· 建议先用干跑模式预览效果再正式处理"))
        hint = QLabel("独立启用 / 禁用每一条规则")
        hint.setObjectName("tp-hint")
        top.addWidget(hint)
        top.addStretch(1)
        btn_reset = IconButton("refresh", "恢复默认", "ghost")
        btn_reset.clicked.connect(self._reset_rules)
        top.addWidget(btn_reset)
        cl.addLayout(top)

        # 全局选项条：把散在各分类头部的运行级选项合并为一行
        proc0 = self.cfg.get("processing", {})
        glob_row = QHBoxLayout()
        glob_row.setSpacing(26)
        self.sw_dry = ToggleSwitch(proc0.get("dry_run", False))
        glob_row.addWidget(self._toggle_row(
            "干跑（只报告）", self.sw_dry,
            "只预览清洗结果与评分，不写任何输出文件，用于先验证规则效果再正式处理。", inline=True))
        self.sw_ocr = ToggleSwitch(proc0.get("use_ocr", True))
        glob_row.addWidget(self._toggle_row(
            "OCR 扫描件引擎", self.sw_ocr,
            "对扫描版 PDF 等无文字层的文档启用离线 OCR 识别（内置 RapidOCR），首次使用会加载模型。", inline=True))
        self.sw_title_opt = ToggleSwitch(proc0.get("optimize_title", False))
        glob_row.addWidget(self._toggle_row(
            "优化文件标题", self.sw_title_opt,
            "清理书名/标题中的站点名与广告尾巴，并用优化后的标题作为输出文件名。", inline=True))
        zh_state = proc0.get("zh_convert", "auto")
        if zh_state == "auto":
            try:
                _rs = RuleSet(proc0.get("template", "webnovel"))
                _trad = _rs.is_enabled("traditional")
                zh_state = _rs.ocrfix_opts().get("convert", "t2s") if _trad else "none"
            except Exception:
                zh_state = "none"
        self.zh_choice = ChoiceButton(
            [("none", "不转换"), ("t2s", "转简体"), ("s2t", "转繁体")], zh_state)
        self.zh_choice.setToolTip(
            "三选一：转简体 / 转繁体 / 不转换，点击按钮在菜单里选择。\n"
            "转换对正文、书名与章节标题同时生效。")
        glob_row.addWidget(self.zh_choice)
        glob_row.addStretch(1)
        cl.addLayout(glob_row)
        cl.addSpacing(2)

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
        grid.setSpacing(32)

        wl_col = QVBoxLayout()
        wl_col.setSpacing(8)
        wl_head = QHBoxLayout()
        wl_head.setSpacing(6)
        wl_lbl = QLabel("专名白名单")
        wl_lbl.setObjectName("tp-colhead")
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
        bl_col.setSpacing(8)
        bl_head = QHBoxLayout()
        bl_head.setSpacing(6)
        bl_lbl = QLabel("黑名单词条")
        bl_lbl.setObjectName("tp-colhead")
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
        cr_lbl.setObjectName("tp-colhead")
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
        # v1.8.8：非法正则行提示（不再静默丢弃）
        self.custom_rules_err = QLabel("")
        self.custom_rules_err.setObjectName("tp-hint")
        self.custom_rules_err.setWordWrap(True)
        self.custom_rules_err.setVisible(False)
        c2.addWidget(self.custom_rules_err)
        self.custom_rules_edit.textChanged.connect(self._refresh_custom_rule_hint)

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
            specs = [r for r in DEFAULT_RULES
                     if r.category == cat and r.id != "traditional"]
            # 分类标题行：图标 + 名称 + 数量徽章；OCR 类附引擎开关，语言规范类附繁简/标题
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
                sw.toggled.connect(self._on_ui_changed)
                grid.addWidget(self._toggle_row(
                    spec.name, sw,
                    RULE_HELP.get(spec.id, "当前模板对该规则的默认说明。"), label_width=128),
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

    # ---------- 页面4：报告中心 ----------
    def _build_report_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

        p = THEME.p

        # 顶部概览：单卡整合评分环与四项指标（v1.7.1 重做）
        overview_card = Card()
        oc = QHBoxLayout(overview_card)
        oc.setContentsMargins(20, 14, 20, 14)
        oc.setSpacing(24)
        self.score_ring = ScoreRing(0, 84)
        oc.addWidget(self.score_ring)
        score_col = QVBoxLayout()
        score_col.setSpacing(4)
        sc_title = QLabel("质量评分")
        sc_title.setObjectName("tp-colhead")
        self.score_badge = StatusBadge("待处理", "info")
        score_col.addWidget(sc_title)
        score_col.addWidget(self.score_badge)
        score_col.addStretch(1)
        oc.addLayout(score_col)
        oc.addWidget(make_vdivider())
        self.stat_chapters = MetricCell("章节数", color=p.accent, glyph="document")
        self.stat_words = MetricCell("总字数", color=p.success, glyph="chart")
        self.stat_hits = MetricCell("命中规则", color=p.warning, glyph="sparkle")
        self.stat_dup = MetricCell("重复率", color=p.danger, glyph="refresh")
        for cell in (self.stat_chapters, self.stat_words, self.stat_hits, self.stat_dup):
            oc.addWidget(cell, 1)
        lay.addWidget(overview_card)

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

        # 批量统计（v1.8.9）：最近一次批量处理写入 config/batch_stats.json 的汇总
        bcard = Card()
        bl = QVBoxLayout(bcard)
        bl.setContentsMargins(20, 14, 20, 16)
        bl.setSpacing(8)
        bhead = QHBoxLayout()
        bhead.addWidget(SectionHeading("批量统计（最近一次）", accent=True))
        bhead.addStretch(1)
        self.batch_stats_status = StatusBadge("暂无数据", "info")
        bhead.addWidget(self.batch_stats_status)
        bl.addLayout(bhead)
        self.batch_stats_view = QPlainTextEdit()
        self.batch_stats_view.setReadOnly(True)
        self.batch_stats_view.setObjectName("tp-readonly")
        self.batch_stats_view.setFixedHeight(118)
        bl.addWidget(self.batch_stats_view)
        lay.addWidget(bcard)

        btn_row = QHBoxLayout()
        b1 = IconButton("folder", "打开输出文件夹", "soft")
        b1.clicked.connect(self._open_output)
        btn_row.addWidget(b1)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        return page

    def _refresh_report_page(self):
        self._refresh_batch_stats()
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
        self._refresh_batch_stats()

    def _refresh_batch_stats(self) -> None:
        """批量统计卡（v1.8.9）：显示最近一次批量处理落盘的统计摘要。"""
        try:
            txt = self._batch_stats_text()
            self.batch_stats_view.setPlainText(txt)
            has = not txt.startswith("暂无批量统计")
            self.batch_stats_status.set_kind("success" if has else "info")
            self.batch_stats_status.setText("已生成" if has else "暂无数据")
        except Exception:
            pass

    def _batch_stats_text(self) -> str:
        """读取最近一次批量统计（优先正式批量，其次批量试跑）。v1.8.9"""
        for name, label in (("batch_stats.json", "正式批量"),
                            ("batch_trial_stats.json", "批量试跑")):
            path = os.path.join(ROOT, "config", name)
            try:
                if not os.path.exists(path):
                    continue
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or not data.get("files"):
                    continue
                txt = format_stats_text(data, top_n=8)
                meta = []
                if data.get("generated_at"):
                    meta.append("生成于 %s" % data["generated_at"])
                src = str(data.get("source_dir") or "").strip()
                if src:
                    meta.append("目录：%s" % src)
                if meta:
                    txt += "\n（%s · %s）" % (label, " · ".join(meta))
                return txt
            except Exception:
                continue
        return ("暂无批量统计：完成一次批量处理后，这里会显示最近一次的汇总"
                "（文件数 / 规则命中 / 字符减少 / 耗时）。")

    # ---------- 页面5：设置 ----------
    def _build_settings_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(14)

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

        # 外观卡片（v1.7.0：仅保留一套精修玻璃主题，深/浅色可选）
        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 18)
        cl.setSpacing(12)
        cl.addWidget(SectionHeading("外观", accent=True))
        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        self.mode_choice = ChoiceButton(
            [("auto", "跟随系统"), ("light", "浅色"), ("dark", "深色")],
            t.get("mode", "auto"), label="明暗模式")
        self.mode_choice.changed.connect(self._on_theme_changed)
        theme_row.addWidget(self.mode_choice)
        theme_row.addSpacing(8)
        desc = QLabel("仅保留一套精修玻璃主题；明暗可跟随系统或手动固定。")
        desc.setObjectName("tp-hint")
        theme_row.addWidget(desc)
        theme_row.addStretch(1)
        cl.addLayout(theme_row)
        hl.addWidget(card)

        # 我的方案（v1.8.8）：保存 / 套用 / 删除常用的设置组合
        card_sch = Card()
        cs_l = QVBoxLayout(card_sch)
        cs_l.setContentsMargins(20, 16, 20, 18)
        cs_l.setSpacing(10)
        cs_l.addWidget(SectionHeading("我的方案", accent=True))
        sch_row = QHBoxLayout()
        sch_row.setSpacing(8)
        self.scheme_combo = QComboBox()
        self.scheme_combo.setMinimumWidth(180)
        sch_row.addWidget(self.scheme_combo)
        b_apply = QPushButton("套用")
        b_apply.setObjectName("soft")
        b_apply.clicked.connect(self._apply_selected_scheme)
        sch_row.addWidget(b_apply)
        b_save = QPushButton("保存当前…")
        b_save.setObjectName("soft")
        b_save.clicked.connect(self._save_current_scheme)
        sch_row.addWidget(b_save)
        b_del = QPushButton("删除")
        b_del.setObjectName("soft")
        b_del.clicked.connect(self._delete_selected_scheme)
        sch_row.addWidget(b_del)
        # v1.8.9：方案与自定义正则规则导出 / 导入（换设备、备份、分享用）
        b_exp = QPushButton("导出…")
        b_exp.setObjectName("soft")
        b_exp.setToolTip("把全部「我的方案」与规则配置页的「自定义正则规则」导出为 JSON 文件")
        b_exp.clicked.connect(self._export_preset_bundle)
        sch_row.addWidget(b_exp)
        b_imp = QPushButton("导入…")
        b_imp.setObjectName("soft")
        b_imp.setToolTip("从 JSON 文件导入方案（同名覆盖）与自定义正则规则（自动去重）")
        b_imp.clicked.connect(self._import_preset_bundle)
        sch_row.addWidget(b_imp)
        sch_row.addStretch(1)
        cs_l.addLayout(sch_row)
        hint_sch = QLabel(
            "把当前的模板、开关、繁简转换与 Word 排版存成方案；"
            "换设备或换场景时一键套用（不影响批量列表与输出目录）。"
            "「导出… / 导入…」会连同规则配置页的自定义正则规则一起带走。")
        hint_sch.setObjectName("tp-hint")
        hint_sch.setWordWrap(True)
        cs_l.addWidget(hint_sch)
        hl.addWidget(card_sch)
        self._reload_schemes()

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

        # Word 排版卡片（v1.8.7）：导出 .docx 的字体 / 字号 / 行距 / 缩进 / 代码字体
        card_docx = Card()
        cd = QVBoxLayout(card_docx)
        cd.setContentsMargins(20, 16, 20, 18)
        cd.setSpacing(10)
        cd.addWidget(SectionHeading("Word 排版", accent=True))
        hint = QLabel("导出 Word（.docx）时使用的排版参数；修改后点下方「保存设置」生效。")
        hint.setWordWrap(True)
        hint.setObjectName("tp-hint")
        cd.addWidget(hint)
        dl1 = QHBoxLayout()
        dl1.setSpacing(10)
        dl1.addWidget(QLabel("正文字体"))
        dl_docx = (self.cfg.get("docx_layout") or {}) if isinstance(
            self.cfg.get("docx_layout"), dict) else {}
        from core.exporters import DOCX_DEFAULT_LAYOUT
        self.docx_font_edit = QLineEdit(str(dl_docx.get("font") or DOCX_DEFAULT_LAYOUT["font"]))
        self.docx_font_edit.setMaximumWidth(160)
        dl1.addWidget(self.docx_font_edit)
        dl1.addSpacing(8)
        dl1.addWidget(QLabel("字号"))
        self.docx_size_spin = QDoubleSpinBox()
        self.docx_size_spin.setRange(8.0, 22.0)
        self.docx_size_spin.setSingleStep(0.5)
        self.docx_size_spin.setDecimals(1)
        self.docx_size_spin.setSuffix(" pt")
        self.docx_size_spin.setValue(float(dl_docx.get("size") or DOCX_DEFAULT_LAYOUT["size"]))
        self.docx_size_spin.setFixedWidth(110)
        dl1.addWidget(self.docx_size_spin)
        dl1.addSpacing(8)
        dl1.addWidget(QLabel("行距"))
        self.docx_ls_spin = QDoubleSpinBox()
        self.docx_ls_spin.setRange(1.0, 3.0)
        self.docx_ls_spin.setSingleStep(0.1)
        self.docx_ls_spin.setDecimals(2)
        self.docx_ls_spin.setSuffix(" 倍")
        self.docx_ls_spin.setValue(float(dl_docx.get("line_spacing")
                                         or DOCX_DEFAULT_LAYOUT["line_spacing"]))
        self.docx_ls_spin.setFixedWidth(104)
        dl1.addWidget(self.docx_ls_spin)
        dl1.addStretch(1)
        cd.addLayout(dl1)
        dl2 = QHBoxLayout()
        dl2.setSpacing(10)
        dl2.addWidget(QLabel("首行缩进"))
        self.docx_indent_spin = QDoubleSpinBox()
        self.docx_indent_spin.setRange(0.0, 2.0)
        self.docx_indent_spin.setSingleStep(0.05)
        self.docx_indent_spin.setDecimals(2)
        self.docx_indent_spin.setSuffix(" cm")
        self.docx_indent_spin.setValue(float(dl_docx.get("indent")
                                             if dl_docx.get("indent") is not None
                                             else DOCX_DEFAULT_LAYOUT["indent"]))
        self.docx_indent_spin.setFixedWidth(110)
        dl2.addWidget(self.docx_indent_spin)
        dl2.addSpacing(8)
        dl2.addWidget(QLabel("代码块字体"))
        self.docx_code_edit = QLineEdit(
            str(dl_docx.get("code_font") or DOCX_DEFAULT_LAYOUT["code_font"]))
        self.docx_code_edit.setMaximumWidth(160)
        dl2.addWidget(self.docx_code_edit)
        dl2.addStretch(1)
        cd.addLayout(dl2)
        hl.addWidget(card_docx)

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
        # 日志与诊断（v1.8.8）：统一日志目录入口 + 一键导出脱敏诊断包
        diag_row = QHBoxLayout()
        diag_row.setSpacing(8)
        diag_lbl = QLabel("日志目录：%s" % diag.log_dir())
        diag_lbl.setObjectName("tp-hint")
        diag_lbl.setWordWrap(True)
        diag_row.addWidget(diag_lbl, 1)
        b_logdir = QPushButton("打开日志目录")
        b_logdir.setObjectName("soft")
        b_logdir.clicked.connect(self._open_log_dir)
        diag_row.addWidget(b_logdir)
        b_diag = QPushButton("导出诊断包…")
        b_diag.setObjectName("soft")
        b_diag.setToolTip("最近 7 天日志 + 脱敏后的配置摘要打成 zip，便于反馈问题")
        b_diag.clicked.connect(self._export_diag)
        diag_row.addWidget(b_diag)
        c3.addLayout(diag_row)
        diag_hint = QLabel(
            "崩溃日志（crash.log）与批量日志都在该目录；导出时 token / 密钥等字段自动替换为 ***。")
        diag_hint.setObjectName("tp-hint")
        diag_hint.setWordWrap(True)
        c3.addWidget(diag_hint)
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

        return page

    def _on_theme_changed(self):
        t = self.cfg.setdefault("theme", {})
        t["mode"] = self.mode_choice.value()
        THEME.set_mode(t["mode"])
        self.setStyleSheet(build_qss(THEME.p))
        self._apply_window_effect()
        # 让自带内联样式的控件重刷主题色
        for w in self.findChildren(QWidget):
            refresh = getattr(w, "refresh_theme", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:
                    pass
            w.update()
        # 侧栏状态卡含写死的主题色，重刷
        p = THEME.p
        sc = self.findChild(QFrame, "sidestatus")
        if sc is not None:
            sc.setStyleSheet(
                f"QFrame#sidestatus {{ background: {rgba(p.accent, 0.08)}; "
                f"border: 1px solid {rgba(p.accent, 0.14)}; border-radius: 10px; }}")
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

    def _docx_layout_collect(self) -> dict:
        """从设置页控件收集 Word 排版参数（控件不存在时回读 cfg / 默认值）。"""
        from core.exporters import norm_docx_layout
        raw = {}
        try:
            raw = {"font": self.docx_font_edit.text().strip(),
                   "size": self.docx_size_spin.value(),
                   "line_spacing": self.docx_ls_spin.value(),
                   "indent": self.docx_indent_spin.value(),
                   "code_font": self.docx_code_edit.text().strip()}
        except AttributeError:
            raw = dict(self.cfg.get("docx_layout") or {})
        return norm_docx_layout(raw)

    # ---------- 日志与诊断（v1.8.8）----------
    def _open_log_dir(self):
        if not diag.open_log_dir():
            Toast(self, "打不开日志目录：%s" % diag.log_dir(), "danger").pop(self)

    def _export_diag(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出诊断包", diag.default_export_path(), "ZIP 压缩包 (*.zip)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        try:
            out = diag.collect(path)
        except Exception as e:
            Toast(self, "导出诊断包失败：%s" % e, "danger").pop(self)
            return
        Toast(self, "已导出诊断包：%s" % os.path.basename(out), "success").pop(self)

    # ---------- 我的方案（v1.8.8）----------
    def _collect_scheme(self) -> dict:
        from core.exporters import norm_docx_layout
        return {
            "template": self.tpl_combo.currentData(),
            "use_ocr": self.sw_ocr.is_checked(),
            "optimize_title": self.sw_title_opt.is_checked(),
            "zh_convert": self.zh_choice.value(),
            "with_toc": self.sw_toc.is_checked(),
            "reading_layout": self.sw_reading.is_checked(),
            "save_diff": self.sw_diff.is_checked(),
            "save_report": self.sw_report.is_checked(),
            "docx_layout": norm_docx_layout(self._docx_layout_collect()),
        }

    def _apply_scheme(self, d):
        if not isinstance(d, dict):
            return
        tpl = d.get("template")
        if isinstance(tpl, str):
            i = self.tpl_combo.findData(tpl)
            if i >= 0:
                self.tpl_combo.setCurrentIndex(i)
        for key, attr in (("use_ocr", "sw_ocr"), ("optimize_title", "sw_title_opt"),
                          ("with_toc", "sw_toc"), ("reading_layout", "sw_reading"),
                          ("save_diff", "sw_diff"), ("save_report", "sw_report")):
            w = getattr(self, attr, None)
            if w is not None and key in d:
                try:
                    w.set_checked(bool(d.get(key)))
                except Exception:
                    pass
        if isinstance(d.get("zh_convert"), str):
            try:
                self.zh_choice.set_value(d["zh_convert"])
            except Exception:
                pass
        lay = d.get("docx_layout")
        if isinstance(lay, dict):
            from core.exporters import norm_docx_layout
            nl = norm_docx_layout(lay)
            try:
                self.docx_font_edit.setText(nl["font"])
                self.docx_size_spin.setValue(float(nl["size"]))
                self.docx_ls_spin.setValue(float(nl["line_spacing"]))
                self.docx_indent_spin.setValue(float(nl["indent"]))
                self.docx_code_edit.setText(nl["code_font"])
            except Exception:
                pass
        self._on_ui_changed()

    def _reload_schemes(self, select=""):
        cb = getattr(self, "scheme_combo", None)
        if cb is None:
            return
        sch = self.cfg.get("schemes")
        if not isinstance(sch, dict):
            sch = {}
        cb.blockSignals(True)
        cb.clear()
        for name in sch:
            cb.addItem(str(name))
        if select:
            i = cb.findText(select)
            if i >= 0:
                cb.setCurrentIndex(i)
        cb.blockSignals(False)

    def _save_current_scheme(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "保存方案", "方案名称：")
        if not ok:
            return
        name = (name or "").strip()
        if not name:
            return
        sch = self.cfg.get("schemes")
        if not isinstance(sch, dict):
            sch = {}
            self.cfg["schemes"] = sch
        sch[name] = self._collect_scheme()
        save_config(self.cfg)
        self._reload_schemes(select=name)
        Toast(self, "方案「%s」已保存" % name, "success").pop(self)

    def _apply_selected_scheme(self):
        cb = getattr(self, "scheme_combo", None)
        name = cb.currentText() if cb is not None else ""
        sch = self.cfg.get("schemes") or {}
        if name not in sch:
            Toast(self, "请先选择一个方案", "info").pop(self)
            return
        self._apply_scheme(sch[name])
        Toast(self, "已套用方案「%s」" % name, "success").pop(self)

    def _delete_selected_scheme(self):
        cb = getattr(self, "scheme_combo", None)
        name = cb.currentText() if cb is not None else ""
        sch = self.cfg.get("schemes") or {}
        if name not in sch:
            return
        sch.pop(name, None)
        save_config(self.cfg)
        self._reload_schemes()
        Toast(self, "已删除方案「%s」" % name, "info").pop(self)

    # ---------- 方案 / 自定义规则导出与导入（v1.8.9）----------
    def _preset_bundle(self) -> dict:
        """打包当前「我的方案」与自定义正则规则（以界面输入为准）。"""
        schemes = self.cfg.get("schemes")
        if not isinstance(schemes, dict):
            schemes = {}
        ed = getattr(self, "custom_rules_edit", None)
        if ed is not None:
            parsed, _errs = parse_custom_rules_text(ed.toPlainText())
        else:
            parsed = (self.cfg.get("processing") or {}).get("custom_rules") or []
        rules = []
        for r in parsed or []:
            if isinstance(r, dict) and r.get("pattern"):
                rules.append({"pattern": str(r.get("pattern")),
                              "replacement": str(r.get("replacement") or "")})
        return {"schema": 1, "app": APP_NAME,
                "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "schemes": schemes, "custom_rules": rules}

    def _export_preset_bundle(self):
        data = self._preset_bundle()
        if not data["schemes"] and not data["custom_rules"]:
            Toast(self, "没有可导出的内容：先保存一个方案，或填写自定义正则规则", "info").pop(self)
            return
        default_name = "文本净化-方案与规则-%s.json" % time.strftime("%Y%m%d")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出方案与自定义规则", default_name, "JSON 文件 (*.json)")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            Toast(self, "导出失败：%s" % e, "danger").pop(self)
            return
        Toast(self, "已导出 %d 个方案、%d 条自定义规则"
              % (len(data["schemes"]), len(data["custom_rules"])), "success").pop(self)

    def _import_preset_bundle(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "导入方案与自定义规则", "", "JSON 文件 (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            Toast(self, "读取失败：不是有效的 JSON 文件（%s）" % e, "danger").pop(self)
            return
        if not isinstance(data, dict):
            Toast(self, "导入失败：文件内容应为 JSON 对象", "danger").pop(self)
            return
        try:
            if not self._apply_preset_bundle(data):
                Toast(self, "导入失败：文件里没有可用的方案或自定义规则", "danger").pop(self)
                return
        except Exception as e:
            Toast(self, "导入失败：%s" % e, "danger").pop(self)
            return
        Toast(self, "已导入 %d 个方案、%d 条自定义规则" % self._bundle_counts,
              "success").pop(self)

    def _apply_preset_bundle(self, data: dict) -> bool:
        """合并方案（同名覆盖）与自定义规则（去重、跳过非法正则）；返回是否有改动。"""
        schemes = self.cfg.get("schemes")
        if not isinstance(schemes, dict):
            schemes = {}
            self.cfg["schemes"] = schemes
        n_sch = 0
        raw_sch = data.get("schemes")
        if isinstance(raw_sch, dict):
            for name, scheme in raw_sch.items():
                nm = str(name or "").strip()
                if not nm or not isinstance(scheme, dict):
                    continue
                schemes[nm] = scheme
                n_sch += 1
        self._reload_schemes()

        ed = getattr(self, "custom_rules_edit", None)
        if ed is not None:
            lines = [ln for ln in ed.toPlainText().splitlines() if ln.strip()]
        else:
            lines = []
            for r in (self.cfg.get("processing") or {}).get("custom_rules") or []:
                if isinstance(r, dict) and r.get("pattern"):
                    lines.append("%s => %s" % (r.get("pattern"), r.get("replacement") or ""))
        seen = set()
        for ln in lines:
            parsed, _errs = parse_custom_rules_text(ln)
            for p in parsed:
                seen.add((str(p.get("pattern") or ""), str(p.get("replacement") or "")))
        n_rule = 0
        raw_rules = data.get("custom_rules")
        if isinstance(raw_rules, list):
            for r in raw_rules:
                if not isinstance(r, dict):
                    continue
                pat = str(r.get("pattern") or "").strip()
                repl = str(r.get("replacement") or "")
                if not pat:
                    continue
                try:
                    re.compile(pat)
                except re.error:
                    continue
                key = (pat, repl)
                if key in seen:
                    continue
                seen.add(key)
                lines.append("%s => %s" % (
                    pat, repl.replace("\n", "\\n").replace("\t", "\\t")))
                n_rule += 1
        if n_rule and ed is not None:
            ed.setPlainText("\n".join(lines))
        self._bundle_counts = (n_sch, n_rule)
        if not n_sch and not n_rule:
            return False
        proc = self.cfg.setdefault("processing", {})
        if n_rule:
            proc["custom_rules"] = self._parse_custom_rules()
        save_config(self.cfg)
        return True

    def _save_settings(self):
        # Word 排版随「保存设置」一并落盘（v1.8.7）
        self.cfg["docx_layout"] = self._docx_layout_collect()
        proc = self.cfg.setdefault("processing", {})
        try:
            proc["batch_trial"] = int(self.trial_spin.value())
        except AttributeError:
            pass
        save_config(self.cfg)
        Toast(self, "设置已保存", "success").pop(self)

    # ---------- 操作 ----------
    def _pick_file(self, folder=False):
        if folder:
            d = QFileDialog.getExistingDirectory(self, "选择要批量处理的文件夹")
            if d:
                self.path_edit.setText(d)
                self.mode_seg.set_current(1)
        else:
            exts = " ".join(f"*.{e}" for e in sorted(SUPPORTED))
            f, _ = QFileDialog.getOpenFileName(
                self, "选择文件", "", f"支持格式 ({exts});;所有文件 (*.*)")
            if f:
                self.path_edit.setText(f)
                self.mode_seg.set_current(1 if os.path.isdir(f) else 0)

    def _on_mode_changed(self, idx):
        self.text_input.setVisible(idx == 2)
        for w in getattr(self, "_path_widgets", []):
            w.setVisible(idx != 2)
        self.batch_opts_box.setVisible(idx == 1)
        if idx == 1:
            self.path_edit.setPlaceholderText("选择要批量处理的文件夹…")
        else:
            self.path_edit.setPlaceholderText("选择 txt / docx / pdf / epub / html / md / json 文件…")

    def _on_tpl_preset(self, t):
        """选择预设样式 → 填入输入框（自定义项不改动文本）。"""
        if t != "__custom__":
            self.filename_tpl_edit.setText(t)

    def _on_tpl_text(self, text):
        """手动编辑输入框 → 同步样式按钮显示（不匹配任何预设时显示自定义…）。"""
        t = (text or "").strip()
        self.tpl_preset.set_value(
            t if any(tt == t for tt, _ in self._tpl_presets) else "__custom__")

    def _sync_processing_to_cfg(self):
        """把当前界面全部选项写回 cfg["processing"]（自动持久化与开始处理共用）。"""
        o = self._collect_options()
        self.cfg["processing"].update({
            "template": o["template"], "output_formats": o["output_formats"],
            "save_original": o["save_original"], "save_diff": o["save_diff"],
            "save_report": o["save_report"], "save_extracted": o["save_extracted"],
            "with_toc": o["with_toc"], "use_ocr": o["use_ocr"],
            "reading_layout": o["reading_layout"], "dry_run": o["dry_run"],
            "whitelist": o["whitelist"], "blacklist": o["blacklist"],
            "custom_rules": o["custom_rules"], "rule_overrides": o["rule_overrides"],
            "optimize_title": o["optimize_title"], "zh_convert": o["zh_convert"],
            "overwrite_original": o["overwrite_original"],
            "add_suffix": o["add_suffix"], "keep_original": o["keep_original"],
            "filename_template": o["filename_template"],
            "max_workers": self.workers_spin.value(),
            "batch_recursive": self.sw_recursive.is_checked(),
            "batch_resume": self.sw_resume.is_checked(),
        })

    def _on_ui_changed(self, *_):
        # 任何选项变更：先同步内存 cfg，再防抖落盘
        try:
            self._sync_processing_to_cfg()
        except Exception:
            return
        self._save_timer.start()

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
            "optimize_title": self.sw_title_opt.is_checked(),
            "zh_convert": self.zh_choice.value(),
            "overwrite_original": self.sw_overwrite.is_checked(),
            "add_suffix": self.sw_suffix.is_checked(),
            "keep_original": self.sw_keep_original.is_checked(),
            "filename_template": self.filename_tpl_edit.text().strip(),
            "scene_style": proc.get("scene_style", "star"),
            "output_dir": OUTPUT_DIR,
            "whitelist": [w.strip() for w in self.whitelist_edit.text().split(",") if w.strip()],
            "blacklist": [w.strip() for w in self.blacklist_edit.text().split(",") if w.strip()],
            "custom_rules": self._parse_custom_rules(),
            "rule_overrides": self._collect_rule_overrides(),
            "docx_layout": self._docx_layout_collect(),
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
        """解析自定义正则编辑框：每行 `正则 => 替换文本`。

        v1.8.8：逐行校验并回报非法正则（以前静默跳过）；替换文本支持
        ``\\n`` / ``\\t`` 转义（常需要换行/制表符）。
        """
        rules, errors = parse_custom_rules_text(self.custom_rules_edit.toPlainText()
                                                if getattr(self, "custom_rules_edit", None)
                                                else "")
        self._custom_rule_errors = errors
        self._refresh_custom_rule_hint()
        return rules

    def _refresh_custom_rule_hint(self, *_):
        lbl = getattr(self, "custom_rules_err", None)
        if lbl is None:
            return
        ed = getattr(self, "custom_rules_edit", None)
        if ed is not None:
            _r, errs = parse_custom_rules_text(ed.toPlainText())
            self._custom_rule_errors = errs
        else:
            errs = getattr(self, "_custom_rule_errors", None) or []
        if not errs:
            lbl.setText("")
            lbl.setVisible(False)
            return
        txt = "；".join("第 %d 行：%s" % (ln, msg) for ln, msg in errs[:3])
        if len(errs) > 3:
            txt += " 等 %d 处" % len(errs)
        lbl.setText("有 %d 行规则被忽略（%s）" % (len(errs), txt))
        lbl.setVisible(True)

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
        if mode == 1:
            self._start_batch()
            return
        options = self._collect_options()
        rules = self._build_ruleset(options)
        # 选项已随变更自动持久化，开始前再同步一次确保落盘
        self._sync_processing_to_cfg()
        save_config(self.cfg)

        if mode == 2:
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
                Toast(self, "请先选择文件或文件夹", "warning").pop(self)
                return
            if os.path.isdir(path):
                self.mode_seg.set_current(1)
                self._start_batch()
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
            rl = bool((self.cfg.get("processing") or {}).get("reading_layout"))
            text = render_clean_text(doc, reading_layout=rl)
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
        """文本/文件即时预览（不落盘）。"""
        mode = self.mode_seg.current
        text = self.text_input.toPlainText().strip() if mode == 2 else ""
        path = self.path_edit.text().strip() if mode != 2 else ""
        if mode == 2 and not text:
            Toast(self, "请在「文本粘贴」模式输入文本", "warning").pop(self)
            return
        if mode != 2 and (not path or not os.path.exists(path)):
            Toast(self, "请先选择文件或文件夹", "warning").pop(self)
            return
        if mode != 2 and os.path.isdir(path):
            from core.batch import scan_folder as _scan
            tasks = _scan(path, recursive=True)
            if not tasks:
                Toast(self, "文件夹中没有可预览的文件", "warning").pop(self)
                return
            path = tasks[0].path
        options = self._collect_options()
        options["output_formats"] = []
        options["save_report"] = False
        options["save_extracted"] = False
        options["overwrite_original"] = False
        options["keep_original"] = False
        rules = self._build_ruleset(options)
        try:
            from core.pipeline import Pipeline
            p = Pipeline(options)
            p.set_rules(rules)
            if mode == 2:
                doc = p.process_text(text, "预览")
            else:
                doc = p.process_file(path, dry_run=True)
            self.progress_label.setText("预览完成")
            DiffPreviewDialog(doc, self).exec()
        except Exception as e:
            Toast(self, f"预览失败: {e}", "danger").pop(self)

    def _start_batch(self, only_failed: bool = False, trial: bool = False):
        if self.batch_worker and self.batch_worker.isRunning():
            return
        d = self.path_edit.text().strip()
        if not d or not os.path.exists(d):
            Toast(self, "请先选择要批量处理的文件夹", "warning").pop(self)
            return
        options = self._collect_options()
        rules = self._build_ruleset(options)
        self._sync_processing_to_cfg()
        save_config(self.cfg)
        limit = int(self.trial_spin.value()) if trial else 0
        self.batch_worker = BatchWorker(
            d, options, rules.to_dict(), self.workers_spin.value(),
            # 试跑不占断点续跑记录：忽略 resume，状态写独立文件
            self.sw_resume.is_checked() and not trial, self.sw_recursive.is_checked(),
            only_failed=only_failed, limit=limit)
        self.batch_worker.progress.connect(self._on_batch_progress)
        self.batch_worker.finished_ok.connect(self._on_batch_done)
        self.batch_worker.failed.connect(self._on_batch_failed)
        self.btn_batch_start.setEnabled(False)
        self.btn_batch_trial.setEnabled(False)
        self.btn_batch_cancel.setVisible(True)
        self.btn_batch_cancel.setEnabled(True)
        self.btn_batch_pause.setVisible(True)
        self.btn_batch_pause.setEnabled(True)
        self.btn_batch_pause.setText("暂停批量")
        self.btn_batch_retry.setEnabled(False)
        if only_failed:
            self.batch_log.setPlainText("开始重试上次失败的项…")
        elif trial:
            self.batch_log.setPlainText(
                "开始试跑（前 %d 个文件，结果不占用断点续跑记录）…" % limit)
        else:
            self.batch_log.setPlainText("开始扫描…")
        self.batch_worker.start()

    def _refresh_batch_retry_btn(self):
        """「只重试失败项」按钮：仅在批量状态文件里存在失败记录时出现。"""
        btn = getattr(self, "btn_batch_retry", None)
        if btn is None:
            return
        n = 0
        try:
            st = BatchState.load(os.path.join(ROOT, "config", "batch_state.json"))
            n = sum(1 for rec in (st.tasks or {}).values()
                    if isinstance(rec, dict) and rec.get("status") == "failed")
        except Exception:
            n = 0
        running = bool(getattr(self, "batch_worker", None)
                       and self.batch_worker.isRunning())
        btn.setText("只重试失败项 (%d)" % n if n else "只重试失败项")
        btn.setVisible(n > 0)
        btn.setEnabled(n > 0 and not running)

    def _toggle_batch_pause(self):
        """暂停/继续批量队列：暂停后正在执行的任务会完成，其余等待。"""
        if not (self.batch_worker and self.batch_worker.processor):
            return
        bp = self.batch_worker.processor
        if bp.is_paused():
            bp.resume()
            self.btn_batch_pause.setText("暂停批量")
            self.batch_log.appendPlainText("已继续批量处理")
            self.progress_label.setText("批量处理中")
        else:
            bp.pause()
            self.btn_batch_pause.setText("继续批量")
            self.batch_log.appendPlainText("已暂停（正在执行的任务完成后停止取新任务）")
            self.progress_label.setText("已暂停 · 点击「继续批量」恢复")

    def _on_batch_progress(self, done, total, name):
        self.batch_progress.setText(f"{done}/{total}")
        if total:
            self.batch_progress_bar.set_value(int(done * 100 / total))
        self.batch_log.appendPlainText(f"[{done}/{total}] {name}")

    def _on_batch_done(self, results):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_trial.setEnabled(True)
        self.btn_batch_cancel.setEnabled(False)
        self.btn_batch_cancel.setVisible(False)
        self.btn_batch_pause.setVisible(False)
        self.batch_progress_bar.set_value(100)
        only_failed = bool(getattr(self.batch_worker, "only_failed", False))
        trial = bool(getattr(self.batch_worker, "limit", 0))
        if not results and only_failed:
            self.batch_progress.setText("没有需要重试的失败项")
            self.batch_log.appendPlainText("\n=== 没有需要重试的失败项 ===")
            self._refresh_batch_retry_btn()
            return
        ok = sum(1 for v in results.values() if v[0] == "done")
        fail = sum(1 for v in results.values() if v[0] == "failed")
        self.batch_progress.setText(f"完成：成功 {ok}，失败 {fail}")
        head = "试跑完成" if trial else "批量完成"
        self.batch_log.appendPlainText(
            f"\n=== {head}：成功 {ok}，失败 {fail} ==="
            + ("\n（试跑结果不占用断点续跑记录；确认效果后可直接整库跑）" if trial else ""))
        try:
            agg = aggregate_stats(results)
            if agg.get("ok"):
                self.batch_log.appendPlainText(format_stats_text(agg))
        except Exception:
            pass
        msg = f"{head}：成功 {ok}" + (f"，失败 {fail}" if fail else "")
        Toast(self, msg, "success").pop(self)
        if not trial:
            self._refresh_batch_retry_btn()

    def _on_batch_failed(self, msg):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_trial.setEnabled(True)
        self.btn_batch_cancel.setEnabled(False)
        self.btn_batch_cancel.setVisible(False)
        self.btn_batch_pause.setVisible(False)
        self.batch_progress_bar.set_value(0)
        self.batch_log.appendPlainText(f"失败：{msg}")
        self._refresh_batch_retry_btn()

    def _cancel_batch(self):
        if self.batch_worker and self.batch_worker.processor:
            self.batch_worker.processor.cancel()
        self.btn_batch_pause.setVisible(False)
        self.batch_log.appendPlainText("已请求取消…")

    def _open_output(self):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        try:
            os.startfile(OUTPUT_DIR)
        except Exception:
            self.output_view.setPlainText(f"输出目录：{OUTPUT_DIR}")

    def closeEvent(self, e):
        # terminate() 后必须 wait：否则 QThread 对象随窗口析构时线程仍在跑，
        # Qt 会直接 abort（且后台可能正在写输出文件）。
        for w in (getattr(self, "worker", None), getattr(self, "batch_worker", None)):
            if w and w.isRunning():
                w.terminate()
                w.wait(2000)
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
    lines = [f"=== 文本净化器自检 v{APP_VERSION} · {time.strftime('%Y-%m-%d %H:%M:%S')} ==="]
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


ELEVATE_RETRY_ARG = "--elevated-retry"   # v1.8.10：提权重启后带回的防循环标记（不对外公开）


def _show_error_box(text: str, title: str = "") -> None:
    """无主窗口时的系统错误弹框（测试可替换为 no-op）。"""
    try:
        ctypes.windll.user32.MessageBoxW(0, str(text), title or APP_NAME, 0x10)
    except Exception:
        pass


def _ensure_admin():
    """v1.8.10：程序必须管理员运行——未提权时自动请求以管理员身份重启自己。

    打包版由 exe 清单（spec 的 uac_admin=True）强制 UAC 提权，这里直接返回 None；
    源码方式用 ShellExecuteW("runas") 拉起管理员实例并让当前进程退出（返回 0）；
    用户拒绝 UAC 或提权失败返回 5。返回 None 表示已是管理员、继续启动。"""
    if os.name != "nt":
        return None
    argv = list(sys.argv[1:])
    if ELEVATE_RETRY_ARG in argv:
        sys.argv = [sys.argv[0]] + [a for a in argv if a != ELEVATE_RETRY_ARG]
    try:
        if diag.is_admin():
            return None
    except Exception:
        return None
    if ELEVATE_RETRY_ARG in argv:
        msg = ("本程序必须以管理员身份运行，但当前仍未取得管理员权限（UAC 被拒绝，"
               "或当前账户不是管理员）。请右键程序选择「以管理员身份运行」。")
        print(msg, file=sys.stderr)
        _show_error_box(msg)
        return 5
    try:
        ok, err = diag.relaunch_as_admin(argv + [ELEVATE_RETRY_ARG])
    except Exception as e:
        ok, err = False, str(e)
    if ok:
        return 0
    msg = ("本程序必须以管理员身份运行，自动请求管理员权限失败：%s。"
           "请右键程序选择「以管理员身份运行」。" % (err or "未知原因"))
    print(msg, file=sys.stderr)
    _show_error_box(msg)
    return 5


def main():
    # v1.8.10：必须管理员运行——未提权自动以管理员身份重启，当前进程退出
    admin_rc = _ensure_admin()
    if admin_rc is not None:
        return admin_rc
    diag.install_crash_hook()
    try:
        diag.install_thread_hooks("ui")
    except Exception:
        pass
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

    # v1.8.11：单实例——已有实例就把它的窗口切回前台，本进程退出
    inst_state = acquire_single_instance()
    if inst_state == "activated":
        return 0                # 已把旧窗口切到前台，本进程静默退出
    if inst_state == "blocked":
        QMessageBox.information(
            None, "已在运行",
            "文本净化器已经在运行。\n"
            "没有找到它的窗口，可能被最小化到了其他桌面，请从任务栏切回。")
        return 0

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

    # v1.8.11：启动后延迟检测 crash.log 近期是否新增异常，有才弹提示
    def _startup_crash_hint():
        try:
            hint = diag.crash_recent()
            if hint:
                Toast(window, "检测到异常记录 · %s" % hint, "warning").pop(window)
        except Exception:
            pass
    QTimer.singleShot(2500, _startup_crash_hint)
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        try:
            diag.write_crash_text("启动或运行失败", traceback.format_exc(), "ui")
        except Exception:
            pass
        try:
            _show_error_box("文本净化器启动或运行失败：%s\n\n详细信息见配置目录 crash.log" % e)
        except Exception:
            pass
        sys.exit(1)

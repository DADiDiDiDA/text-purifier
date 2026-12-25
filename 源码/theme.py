# -*- coding: utf-8 -*-
"""三套皮肤：亚克力玻璃 / 莫奈(Material You) / Miuix(澎湃OS)，各含浅色与深色。

v1.2.0 视觉重构：
- 调色板增加层次（柔和底、分隔线、阴影基准、强调色着色），保持旧字段兼容
- 全局 QSS 重写：按钮/输入框/组合框/滚动条/菜单/ToolTip 的细腻状态反馈
- 刻意避免纯白 / 纯黑：深色带蓝紫倾向，浅色带冷灰底色
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QFontDatabase


def rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha:.3f})"


def qc(hex_color: str, alpha: float = 1.0) -> QColor:
    c = QColor(hex_color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


@dataclass(frozen=True)
class Palette:
    id: str
    label: str
    dark: bool
    bg: str
    card: str
    card_alt: str
    sidebar: str
    border: str
    text: str
    text_dim: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_on: str
    accent_soft: str
    success: str
    warning: str
    danger: str
    radius_card: int
    radius_btn: int
    radius_chip: int
    card_alpha: float
    border_alpha: float
    window_alpha: float
    support_blur: bool
    # --- v1.2 新增：层次相关（放在末尾，保持旧字段位置兼容） ---
    accent_tint: str = ""     # 强调色柔和底（tag / 选中态底色）
    shadow: str = ""          # 阴影基准色
    divider: str = ""         # 分隔线

    # --- 便捷访问 ---
    def color(self, key: str, alpha: float = 1.0) -> QColor:
        return qc(getattr(self, key), alpha)

    def soft(self, key: str, alpha: float = 0.16) -> QColor:
        return qc(getattr(self, key), alpha)

    def surface(self) -> QColor:
        """不透明表面色（菜单、弹层、关注列表格子用，不能是半透明的 card）。

        浅色主题不返回纯白：卡片本身已经微微偏冷，弹层再来一层 #FFFFFF 会显得
        发灰、和背景对比过硬；统一用卡片色，层次靠边框与阴影区分。
        """
        if self.dark:
            return QColor(self.bg).lighter(122)
        return QColor(self.card)


# ------------------------------------------------------------------ 调色板

ACRYLIC_DARK = Palette(
    id="acrylic", label="亚克力", dark=True,
    bg="#171A22", card="#FFFFFF", card_alt="#F2F5FF", sidebar="#12151C",
    border="#AEB9D4", text="#EFF2F9", text_dim="#C2CADD", text_muted="#939DB4",
    accent="#6C9BFF", accent_hover="#8FB4FF", accent_on="#0A1224",
    accent_soft="#6C9BFF", success="#4AD3A0", warning="#F4BC5C", danger="#FF746B",
    radius_card=14, radius_btn=8, radius_chip=8,
    card_alpha=0.085, border_alpha=0.14, window_alpha=0.74, support_blur=True,
    accent_tint="#27375C", shadow="#05070C", divider="#2A3040",
)

ACRYLIC_LIGHT = Palette(
    id="acrylic", label="亚克力", dark=False,
    bg="#EDF1F7", card="#F8FAFD", card_alt="#FFFFFF", sidebar="#E6EBF3",
    border="#334158", text="#161B26", text_dim="#3E4860", text_muted="#4C566A",
    accent="#1E56D9", accent_hover="#1746BC", accent_on="#FFFFFF",
    accent_soft="#1E56D9", success="#0C6B4C", warning="#855607", danger="#B0332B",
    radius_card=14, radius_btn=8, radius_chip=8,
    card_alpha=0.82, border_alpha=0.10, window_alpha=0.86, support_blur=True,
    accent_tint="#DCE7FF", shadow="#9AA6BD", divider="#D6DEEA",
)

MONET_DARK = Palette(
    id="monet", label="莫奈", dark=True,
    bg="#17141C", card="#24212A", card_alt="#2E2A34", sidebar="#1C1922",
    border="#D0C8DA", text="#ECE6EF", text_dim="#D4CDDD", text_muted="#A9A2B5",
    accent="#D0BCFF", accent_hover="#E4D6FF", accent_on="#2A1B4E",
    accent_soft="#D0BCFF", success="#8DD6A3", warning="#F2C86B", danger="#FFB4A9",
    radius_card=28, radius_btn=22, radius_chip=18,
    card_alpha=0.92, border_alpha=0.18, window_alpha=0.88, support_blur=True,
    accent_tint="#3A2E58", shadow="#0A0710", divider="#37313F",
)

MONET_LIGHT = Palette(
    id="monet", label="莫奈", dark=False,
    bg="#FBF6FD", card="#FFFCFF", card_alt="#F4EDF8", sidebar="#F4EDF9",
    border="#7C7585", text="#1D1B20", text_dim="#383244", text_muted="#524D5C",
    accent="#6750A4", accent_hover="#7B62BD", accent_on="#FFFFFF",
    accent_soft="#E8DEF8", success="#2E7D46", warning="#8A6100", danger="#B3261E",
    radius_card=28, radius_btn=22, radius_chip=18,
    card_alpha=0.94, border_alpha=0.14, window_alpha=0.92, support_blur=True,
    accent_tint="#E8DEF8", shadow="#A79BB0", divider="#E5DDEB",
)

MIUIX_DARK = Palette(
    id="miuix", label="Miuix", dark=True,
    bg="#131316", card="#1E1E22", card_alt="#28282D", sidebar="#18181B",
    border="#FFFFFF", text="#F1F1F4", text_dim="#C0C0C8", text_muted="#9A9AA3",
    accent="#3D8BFF", accent_hover="#5A9DFF", accent_on="#08101F",
    accent_soft="#3D8BFF", success="#37C46B", warning="#FFB020", danger="#FF5B4E",
    radius_card=20, radius_btn=16, radius_chip=14,
    card_alpha=0.96, border_alpha=0.07, window_alpha=0.97, support_blur=False,
    accent_tint="#1C3054", shadow="#000000", divider="#2A2A30",
)

MIUIX_LIGHT = Palette(
    id="miuix", label="Miuix", dark=False,
    bg="#EFF0F4", card="#FBFCFD", card_alt="#F3F4F8", sidebar="#E8E9EF",
    border="#1A1A1F", text="#0D0D0F", text_dim="#41454E", text_muted="#4C515B",
    accent="#0E4FD8", accent_hover="#0B41B5", accent_on="#FFFFFF",
    accent_soft="#0E4FD8", success="#0D6E36", warning="#8F5700", danger="#B0332B",
    radius_card=20, radius_btn=16, radius_chip=14,
    card_alpha=0.98, border_alpha=0.06, window_alpha=0.99, support_blur=False,
    accent_tint="#DDE9FF", shadow="#8E93A5", divider="#DCDDE4",
)

PALETTES = {
    ("acrylic", True): ACRYLIC_DARK, ("acrylic", False): ACRYLIC_LIGHT,
    ("monet", True): MONET_DARK, ("monet", False): MONET_LIGHT,
    ("miuix", True): MIUIX_DARK, ("miuix", False): MIUIX_LIGHT,
}

PRESET_ORDER = ["acrylic", "monet", "miuix"]
PRESET_LABELS = {"acrylic": "亚克力", "monet": "莫奈", "miuix": "Miuix"}
PRESET_HINTS = {
    "acrylic": "半透明玻璃，毛玻璃模糊",
    "monet": "Material You 取色，大圆角柔和",
    "miuix": "澎湃 OS 风格，分组卡片与胶囊按钮",
}

# 正文字体栈：拉丁字符走 Segoe UI（字重与 hinting 更规整），中文自动回退到
# 微软雅黑 UI。顺序不能反：雅黑 UI 自带的拉丁字形在小字号下不如 Segoe UI 清晰。
UI_FONT_FAMILIES = ["Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI Emoji"]
UI_FONT_CSS = ", ".join(f'"{x}"' for x in UI_FONT_FAMILIES) + ", sans-serif"


# ------------------------------------------------------------------ 当前主题

class ThemeState:
    """全局主题状态：皮肤 / 明暗 / 模糊开关。"""

    def __init__(self) -> None:
        self.preset = "acrylic"
        self.mode = "auto"          # auto | light | dark
        self.blur = True
        self.system_dark = True
        self._p = PALETTES[("acrylic", True)]

    # --- 解析 ---
    @property
    def is_dark(self) -> bool:
        if self.mode == "auto":
            return self.system_dark
        return self.mode == "dark"

    @property
    def p(self) -> Palette:
        return self._p

    def refresh(self) -> None:
        self._p = PALETTES[(self.preset, self.is_dark)]

    # --- 设置 ---
    def set_preset(self, preset: str) -> None:
        self.preset = preset if preset in PRESET_ORDER else "acrylic"
        self.refresh()

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in ("auto", "light", "dark") else "auto"
        self.refresh()

    def set_system_dark(self, dark: bool) -> None:
        self.system_dark = dark
        if self.mode == "auto":
            self.refresh()

    def set_blur(self, on: bool) -> None:
        self.blur = on

    @property
    def blur_active(self) -> bool:
        return self.blur and self.p.support_blur


THEME = ThemeState()


def _px_radius(n: int) -> str:
    return f"{n}px"


def btn_radius(p) -> int:
    """按钮圆角上限：超过控件高度一半时 Qt 会退化成直角，统一夹到 14。"""
    return max(6, min(p.radius_btn, 14))


def field_radius(p) -> int:
    return max(7, min(p.radius_btn - 2, 12))


# ------------------------------------------------------------------ 内联样式工具
# 为什么不用裸 setStyleSheet("color: …; background: transparent;")：
# Qt 里的 tooltip 窗口（QTipLabel）是「触发它的那个控件」的子窗口，没有选择器的
# 样式会级联下去，把 QToolTip 的白底一起抹成透明（露出系统底色 = 纯黑），文字也被
# 染成控件自己的颜色 —— 表现就是「黑底灰字，几乎看不清」。
# 所以内联样式统一套一层 #objectName，只作用于控件自己。

def scoped(w, decls: str) -> None:
    """把一段样式限定在这个控件自己身上（自动补 #objectName 外层）。"""
    name = w.objectName()
    if not name:
        name = "scoped"
        w.setObjectName(name)
    w.setStyleSheet(f"#{name} {{ {decls} }}")


def tint(w, color: str) -> None:
    """只改文字颜色，不波及子控件（含 tooltip）。"""
    scoped(w, f"color: {color};")


def flat(w) -> None:
    """只把这个控件刷成透明底，不波及子控件（含 tooltip）。"""
    scoped(w, "background: transparent;")


def build_qss(p: Palette) -> str:
    """根据调色板生成全局样式表（v1.2 视觉重构）。"""
    tint_bg = p.accent_tint or p.accent
    divider = p.divider or p.border
    shadow = p.shadow or p.bg
    return f"""
    QWidget {{
        color: {p.text};
        font-family: {UI_FONT_CSS};
    }}
    QLabel {{ background: transparent; }}
    /* 侧栏：独立着色面板 + 右侧细线，与内容区拉开层次 */
    QWidget#sidebar {{
        background: {rgba(p.sidebar, 0.88 if p.dark else 0.80)};
        border-right: 1px solid {rgba(p.border, 0.12)};
    }}

    /* ---------- 语义化文本角色：主题切换时随全局 QSS 自动更新 ---------- */
    QLabel#tp-brand {{ color: {p.text}; font-size: 16px; font-weight: 700; }}
    QLabel#tp-brandsub {{ color: {p.text_muted}; font-size: 10px; letter-spacing: 1.4px; }}
    QLabel#tp-navcap {{ color: {p.text_muted}; font-size: 11px; font-weight: 600; padding: 0 12px 6px 12px; }}
    QLabel#tp-online {{ color: {p.text_dim}; font-size: 12px; }}
    QLabel#tp-ver {{ color: {p.text_muted}; font-size: 11px; padding-left: 12px; }}
    QLabel#tp-pagetitle {{ color: {p.text}; font-size: 17px; font-weight: 700; }}
    QLabel#tp-pagesub {{ color: {p.text_muted}; font-size: 12px; }}
    QLabel#tp-field {{ color: {p.text_dim}; font-size: 12px; font-weight: 600; }}
    QLabel#tp-colhead {{ color: {p.text_muted}; font-size: 12px; font-weight: 700; }}
    QLabel#tp-opt {{ color: {p.text}; font-size: 13px; font-weight: 500; }}
    QLabel#tp-hint {{ color: {p.text_muted}; font-size: 12px; }}
    QLabel#tp-hintsm {{ color: {p.text_muted}; font-size: 12px; }}
    QLabel#tp-cat {{ color: {p.text}; font-size: 13px; font-weight: 600; }}
    QLabel#tp-progress {{ color: {p.text_muted}; font-size: 12px; }}
    QLabel#tp-about {{ color: {p.text_dim}; font-size: 12px; line-height: 1.6; }}
    QLabel#tp-muted-ico {{ color: {p.text_muted}; }}
    QLabel#tp-accent-ico {{ color: {p.accent}; }}
    QLabel#tp-success-dot {{ color: {p.success}; font-size: 9px; }}
    QLabel#tp-count-badge {{ color: {p.text_muted}; font-size: 11px;
        background: {rgba(p.text, 0.07)}; border-radius: 8px; padding: 1px 7px; }}

    QToolTip {{
        background: {p.surface().name()};
        color: {p.text};
        border: 1px solid {rgba(p.border, 0.24)};
        border-radius: 9px;
        padding: 7px 10px;
        font-size: 12px;
    }}

    /* ---------- 按钮 ---------- */
    QPushButton {{
        background: transparent;
        border: 1px solid transparent;
        padding: 5px 14px;
        min-height: 22px;
        border-radius: {_px_radius(btn_radius(p))};
        color: {p.text};
        font-size: 13px;
        /* 图标字体在前：PUA 码点走 Segoe 图标，中文/英文自动回退到正文体，
           实现「图标 + 文字」混排，且不会再被 setFont 与全局样式互相覆盖 */
        font-family: "{icon_font_family()}", {UI_FONT_CSS};
    }}
    QPushButton:hover {{ background: {rgba(p.text, 0.07)}; }}
    QPushButton:pressed {{ background: {rgba(p.text, 0.12)}; }}
    QPushButton:disabled {{ color: {p.text_muted}; background: transparent; }}

    QPushButton#choicebtn {{
        background: {rgba(p.text, 0.05)};
        border: 1px solid {rgba(p.border, 0.20)};
        color: {p.text};
        padding: 4px 14px;
        min-height: 20px;
        border-radius: {_px_radius(btn_radius(p))};
    }}
    QPushButton#choicebtn:hover {{ background: {rgba(p.text, 0.09)}; border: 1px solid {rgba(p.accent, 0.45)}; }}

    QPushButton#primary {{
        background: {p.accent};
        color: {p.accent_on};
        font-weight: 600;
        padding: 6px 18px;
        min-height: 24px;
        border-radius: {_px_radius(btn_radius(p))};
    }}
    QPushButton#primary:hover {{ background: {p.accent_hover}; }}
    QPushButton#primary:pressed {{ background: {p.accent}; }}
    QPushButton#primary:disabled {{ background: {rgba(p.text, 0.10)}; color: {p.text_muted}; }}

    QPushButton#soft {{
        background: {rgba(p.accent, 0.15)};
        color: {p.accent};
        border: 1px solid {rgba(p.accent, 0.16)};
        padding: 4px 13px;
        min-height: 20px;
    }}
    QPushButton#soft:hover {{ background: {rgba(p.accent, 0.24)}; border: 1px solid {rgba(p.accent, 0.30)}; }}
    QPushButton#soft:disabled {{ background: {rgba(p.text, 0.05)}; color: {p.text_muted}; }}

    QPushButton#tonal {{
        background: {rgba(p.accent, 0.11)};
        border: 1px solid {rgba(p.accent, 0.30)};
        color: {p.accent};
        font-weight: 600;
        padding: 5px 13px;
        min-height: 20px;
    }}
    QPushButton#tonal:hover {{
        background: {rgba(p.accent, 0.19)};
        border: 1px solid {rgba(p.accent, 0.46)};
    }}
    QPushButton#tonal:pressed {{ background: {rgba(p.accent, 0.26)}; }}
    QPushButton#tonal:disabled {{
        background: {rgba(p.text, 0.04)};
        border: 1px solid {rgba(p.text, 0.08)};
        color: {p.text_muted};
    }}

    QLabel#pushState {{
        background: {rgba(p.accent, 0.10)};
        color: {p.text_dim};
        border-radius: 12px;
        padding: 0px 11px;
    }}

    QPushButton#ghost {{
        background: {rgba(p.text, 0.055)};
        border: 1px solid {rgba(p.border, 0.10)};
        padding: 4px 13px;
        min-height: 20px;
    }}
    QPushButton#ghost:hover {{ background: {rgba(p.text, 0.11)}; }}

    QPushButton#danger {{
        background: {rgba(p.danger, 0.16)};
        color: {p.danger};
        border: 1px solid {rgba(p.danger, 0.18)};
        padding: 4px 13px;
        min-height: 20px;
    }}
    QPushButton#danger:hover {{ background: {rgba(p.danger, 0.26)}; }}

    QPushButton#link {{
        color: {p.accent};
        padding: 2px 4px;
        text-decoration: none;
    }}
    QPushButton#link:hover {{ color: {p.accent_hover}; }}

    /* ---------- 输入框 ---------- */
    QLineEdit, QSpinBox, QDoubleSpinBox {{
        background: {rgba(p.text, 0.045) if p.dark else rgba(p.text, 0.030)};
        border: 1px solid {rgba(p.border, 0.16)};
        border-radius: {_px_radius(field_radius(p))};
        padding: 7px 11px;
        selection-background-color: {rgba(p.accent, 0.45)};
        selection-color: {p.text};
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {rgba(p.accent, 0.72)};
        background: {rgba(p.accent, 0.05)};
    }}
    QLineEdit:hover, QSpinBox:hover {{ border: 1px solid {rgba(p.border, 0.26)}; }}
    QLineEdit:focus:hover, QSpinBox:focus:hover {{ border: 1px solid {rgba(p.accent, 0.72)}; }}
    QLineEdit:read-only {{ color: {p.text_dim}; }}

    /* QSpinBox 上下按钮：右侧上下排列热区 + hover 反馈。
       箭头不在此绘制：QSS 的 border 三角 + transform 在 Windows 原生
       渲染下会退化成残破竖线（实测），由 ArrowSpinBox（QPainter 自绘
       实心三角 + 分隔线）负责，见 widgets.py。 */
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 20px;
        height: 16px;
        border-left: 1px solid {rgba(p.border, 0.16)};
        border-top-right-radius: {_px_radius(field_radius(p) - 1)};
        background: {rgba(p.text, 0.030)};
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {{
        background: {rgba(p.accent, 0.12)};
    }}
    QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed {{
        background: {rgba(p.accent, 0.22)};
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 20px;
        height: 16px;
        border-left: 1px solid {rgba(p.border, 0.16)};
        border-bottom-right-radius: {_px_radius(field_radius(p) - 1)};
        background: {rgba(p.text, 0.030)};
    }}
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background: {rgba(p.accent, 0.12)};
    }}
    QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {{
        background: {rgba(p.accent, 0.22)};
    }}
    QLineEdit#search {{
        background: {rgba(p.text, 0.05) if p.dark else rgba(p.text, 0.04)};
        border-radius: {_px_radius(field_radius(p))};
        padding: 0px 12px 0px 34px;
        font-size: 13px;
    }}

    /* ---------- 文本编辑区 ---------- */
    QPlainTextEdit, QTextEdit {{
        background: {rgba(p.text, 0.035) if p.dark else rgba(p.text, 0.022)};
        border: 1px solid {rgba(p.border, 0.14)};
        border-radius: {_px_radius(field_radius(p))};
        padding: 8px 10px;
        selection-background-color: {rgba(p.accent, 0.40)};
        selection-color: {p.text};
    }}
    QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {rgba(p.accent, 0.55)}; }}
    /* 只读结果区：无边框透明底，颜色随主题 */
    QPlainTextEdit#tp-readonly, QTextEdit#tp-readonly {{
        background: transparent; border: none; color: {p.text};
        font-size: 13px; padding: 2px 4px;
    }}
    QPlainTextEdit#tp-readonly:focus {{ border: none; }}

    /* ---------- 组合框 ---------- */
    QComboBox {{
        background: {rgba(p.text, 0.045) if p.dark else rgba(p.text, 0.030)};
        border: 1px solid {rgba(p.border, 0.16)};
        border-radius: {_px_radius(field_radius(p))};
        padding: 6px 11px;
        min-width: 92px;
    }}
    QComboBox:hover {{ background: {rgba(p.text, 0.08)}; border: 1px solid {rgba(p.border, 0.26)}; }}
    QComboBox:focus {{ border: 1px solid {rgba(p.accent, 0.65)}; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{
        background: {p.surface().name()};
        border: 1px solid {rgba(p.border, 0.20)};
        border-radius: 10px;
        padding: 5px;
        outline: none;
        selection-background-color: {rgba(p.accent, 0.24)};
        selection-color: {p.text};
    }}
    QComboBox QAbstractItemView::item {{ padding: 6px 8px; border-radius: 6px; min-height: 20px; }}

    /* ---------- 滚动区 ---------- */
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{
        background: transparent; width: 9px; margin: 3px 2px 3px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {rgba(p.text, 0.16)};
        border-radius: 4px; min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {rgba(p.text, 0.30)}; }}
    QScrollBar::handle:vertical:pressed {{ background: {rgba(p.accent, 0.55)}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 0 3px 2px 3px; }}
    QScrollBar::handle:horizontal {{ background: {rgba(p.text, 0.16)}; border-radius: 4px; min-width: 30px; }}
    QScrollBar::handle:horizontal:hover {{ background: {rgba(p.text, 0.30)}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

    /* ---------- 进度条 ---------- */
    QProgressBar {{
        background: {rgba(p.text, 0.06)};
        border: none;
        border-radius: 5px;
        height: 8px;
        text-align: center;
        font-size: 10px;
        color: {p.text_muted};
    }}
    QProgressBar::chunk {{
        background: {p.accent};
        border-radius: 5px;
    }}

    /* ---------- 日历 / 菜单 ---------- */
    QMenu {{
        background: {p.surface().name()};
        border: 1px solid {rgba(p.border, 0.20)};
        border-radius: 10px;
        padding: 5px;
    }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; font-size: 12px; }}
    QMenu::item:selected {{ background: {rgba(p.accent, 0.22)}; color: {p.text}; }}
    QMenu::separator {{ height: 1px; background: {rgba(divider, 0.6)}; margin: 4px 8px; }}

    /* ---------- 其它 ---------- */
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{
        width: 18px; height: 18px; border-radius: 6px;
        border: 1px solid {rgba(p.border, 0.28)};
        background: transparent;
    }}
    QCheckBox::indicator:checked {{
        background: {p.accent}; border: 1px solid {p.accent};
    }}
    QCheckBox::indicator:hover {{ border: 1px solid {rgba(p.accent, 0.60)}; }}
    QRadioButton::indicator {{
        width: 16px; height: 16px; border-radius: 8px;
        border: 1px solid {rgba(p.border, 0.30)};
    }}
    QRadioButton::indicator:checked {{ background: {p.accent}; border: 2px solid {p.accent}; }}
    QSlider::groove:horizontal {{ height: 4px; background: {rgba(p.text, 0.14)}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {p.accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        width: 14px; height: 14px; margin: -6px 0; border-radius: 7px;
        background: #FFFFFF; border: 1px solid {rgba(p.border, 0.25)};
    }}
    QToolButton {{
        background: transparent; border: none; border-radius: {_px_radius(btn_radius(p))};
        padding: 4px; color: {p.text_dim};
    }}
    QToolButton:hover {{ background: {rgba(p.text, 0.08)}; color: {p.text}; }}
    QToolButton:pressed {{ background: {rgba(p.text, 0.14)}; }}
    QDialog {{ background: {p.bg}; }}
    QFrame#divider {{ background: {rgba(divider, 0.7)}; border: none; }}
    QFrame#vdivider {{ background: {rgba(divider, 0.55)}; border: none; }}
    """


def card_color(p: Palette, hover: bool = False, alpha_scale: float = 1.0):
    """卡片底色：玻璃皮肤=白色薄层；实色皮肤=卡片本色。

    card_alpha 很低（<=0.15）说明是「玻璃叠层」风格，用白色薄层提亮；
    否则是实心卡片（莫奈 / Miuix），必须用 palettes 里定义的卡片色。
    深色玻璃皮肤一旦关闭模糊，白色薄层失去模糊底托，必须回退到略亮于背景的
    深色实色，否则会出现刺眼的纯白卡片。
    """
    alpha = (p.card_alpha if THEME.blur_active else 1.0) * alpha_scale
    if p.dark and p.card_alpha <= 0.15:
        if not THEME.blur_active:
            base = QColor(p.bg).lighter(118 if hover else 112)
            return qc(base.name(), 1.0)
        if hover:
            alpha = min(1.0, alpha + 0.025)
        return qc("#FFFFFF", alpha)
    return qc(p.card_alt if hover else p.card, min(1.0, alpha))


def _rel_lum(c: QColor) -> float:
    def ch(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def wcag_ratio(fg: QColor, bg: QColor) -> float:
    """两个颜色之间的 WCAG 对比度（1~21）。"""
    l1, l2 = _rel_lum(fg), _rel_lum(bg)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def badge_fg(hex_color: str, dark: bool) -> str:
    """Badge 文字前景色：相对「浅色卡片底」（light）或「深色卡片底」（dark）调到 >=4.5:1。"""
    c = QColor(hex_color)
    bg = QColor("#FFFFFF") if not dark else QColor("#15171C")
    for _ in range(40):
        if wcag_ratio(c, bg) >= 4.5:
            break
        c = c.darker(108) if not dark else c.lighter(108)
    return c.name()


# ------------------------------------------------------------------ 图标字体

_ICON_FONT_CACHE: str | None = None


def icon_font_family() -> str:
    """图标字体族：优先 Segoe Fluent Icons（Win11），缺失时回退 Segoe MDL2 Assets（Win10）。"""
    global _ICON_FONT_CACHE
    if _ICON_FONT_CACHE is not None:
        return _ICON_FONT_CACHE
    fams = set(QFontDatabase.families())
    if "Segoe Fluent Icons" in fams:
        _ICON_FONT_CACHE = "Segoe Fluent Icons"
    elif "Segoe MDL2 Assets" in fams:
        _ICON_FONT_CACHE = "Segoe MDL2 Assets"
    else:
        _ICON_FONT_CACHE = "Segoe UI Symbol"
    return _ICON_FONT_CACHE


def glyph_font(size: int) -> QFont:
    """构造指定像素大小的图标字体。"""
    f = QFont(icon_font_family())
    f.setPixelSize(size)
    return f


GLYPH = {
    "home": "\uE80F",
    "apps": "\uE71D",
    "settings": "\uE713",
    "refresh": "\uE72C",
    "download": "\uE896",
    "check": "\uE73E",
    "warning": "\uE7BA",
    "error": "\uEA39",
    "chevron_down": "\uE70D",
    "chevron_up": "\uE70E",
    "close": "\uE711",
    "min": "\uE921",
    "max": "\uE922",
    "restore": "\uE923",
    "folder": "\uE8B7",
    "filter": "\uE71C",
    "add": "\uE710",
    "delete": "\uE74D",
    "info": "\uE946",
    "link": "\uE71B",
    "stop": "\uE71A",
    "search": "\uE721",
    "brush": "\uE9D5",
    "bright": "\uE706",
    "moon": "\uE708",
    "history": "\uE81C",
    "palette": "\uE9F5",
    "funnel": "\uE71C",
    "clock": "\uE823",
    "timer": "\uE916",
    "save": "\uE74E",
    "notify": "\uE8BD",
    "rocket": "\uE7E6",
    "chat": "\uE9A1",
    "cloud": "\uE753",
    "document": "\uE8A5",
    "paste": "\uE77F",
    "sparkle": "\uE9D5",
    "play": "\uE768",
    "edit": "\uE70F",
    "view": "\uE89D",
    "shield": "\uE83B",
    "lightning": "\uE945",
    "chart": "\uE9E4",
    "clean": "\uE8B7",
    "compass": "\uE80F",
}

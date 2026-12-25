# -*- coding: utf-8 -*-
"""常用玻璃风格控件：Card / NavButton / ToggleSwitch / Toast / SegmentedControl /
StatTile / Tag / Divider / ScoreRing / EmptyState / ProgressBar / Heading。

v1.2.0 视觉重构：更强的层次、细腻的动效与状态反馈，API 保持向后兼容。
"""

from __future__ import annotations

import math

from PySide6.QtCore import (QEvent, QPoint, QPointF, QPropertyAnimation, QRect, QRectF,
                            QSize, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QColor, QFont, QFontMetrics, QIcon, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel,
                               QMenu, QPushButton, QSizePolicy, QSpinBox, QToolTip,
                               QVBoxLayout, QWidget)

from theme import (THEME, card_color, glyph_font, qc, rgba, btn_radius, UI_FONT_FAMILIES)


def draw_glyph(painter: QPainter, key: str, color, cx: float, cy: float,
               s: float, width: float = 1.8, extra: dict | None = None):
    """公共自绘图标：以 (cx,cy) 为中心、s 为半宽基准绘制描边/填充图标。

    被 GlyphIcon、IconButton、NavButton 等处复用，保证全应用图标粗细一致。
    extra 预留扩展（当前未用）。
    """
    pen = QPen(qc(color, 0.95), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)

    if key in ("play", "view_play"):
        # 播放三角形：描边折线（视觉与描边图标体系一致）
        path = QPainterPath()
        path.moveTo(cx - s * 0.85, cy - s * 0.95)
        path.lineTo(cx + s * 0.95, cy)
        path.lineTo(cx - s * 0.85, cy + s * 0.95)
        path.closeSubpath()
        painter.drawPath(path)
    elif key == "view":
        # 眼睛：外轮廓 + 瞳孔
        painter.drawArc(QRectF(cx - s, cy - s * 0.72, s * 2, s * 1.44), 20 * 16, 320 * 16)
        painter.setBrush(qc(color, 0.9))
        painter.drawEllipse(QRectF(cx - s * 0.28, cy - s * 0.28, s * 0.56, s * 0.56))
        painter.setBrush(Qt.NoBrush)
    elif key == "folder":
        painter.drawRoundedRect(QRectF(cx - s, cy - s * 0.72, s * 2, s * 1.44), 1.6, 1.6)
        painter.drawRoundedRect(QRectF(cx - s, cy - s * 0.5, s * 2, s * 1.4), 1.4, 1.4)
        painter.drawLine(QPointF(cx - s * 0.7, cy - s * 0.72), QPointF(cx - s * 0.1, cy - s * 1.0))
    elif key == "document":
        painter.drawRoundedRect(QRectF(cx - s * 0.78, cy - s, s * 1.56, s * 2), 1.4, 1.4)
        painter.drawLine(QPointF(cx - s * 0.35, cy - s * 0.5), QPointF(cx + s * 0.35, cy - s * 0.5))
        painter.drawLine(QPointF(cx - s * 0.35, cy), QPointF(cx + s * 0.35, cy))
        painter.drawLine(QPointF(cx - s * 0.35, cy + s * 0.5), QPointF(cx + s * 0.2, cy + s * 0.5))
    elif key == "chart":
        painter.drawLine(QPointF(cx - s, cy + s * 0.8), QPointF(cx - s * 0.45, cy + s * 0.8))
        painter.drawLine(QPointF(cx - s * 0.45, cy + s * 0.8), QPointF(cx - s * 0.45, cy - s * 0.2))
        painter.drawLine(QPointF(cx - s * 0.45, cy - s * 0.2), QPointF(cx, cy - s * 0.2))
        painter.drawLine(QPointF(cx, cy - s * 0.2), QPointF(cx, cy + s * 0.8))
        painter.drawLine(QPointF(cx, cy + s * 0.8), QPointF(cx + s * 0.55, cy + s * 0.8))
        painter.drawLine(QPointF(cx + s * 0.55, cy + s * 0.8), QPointF(cx + s * 0.55, cy + s * 0.15))
        painter.drawLine(QPointF(cx + s * 0.55, cy + s * 0.15), QPointF(cx + s, cy + s * 0.15))
        painter.drawLine(QPointF(cx + s, cy + s * 0.15), QPointF(cx + s, cy + s * 0.8))
    elif key == "sparkle":
        for ang in (0, 72, 144, 216, 288):
            a = math.radians(ang - 90)
            px_, py_ = cx + math.cos(a) * s * 0.62, cy + math.sin(a) * s * 0.62
            painter.drawLine(QPointF(px_, py_),
                             QPointF(cx + math.cos(a) * s * 1.1, cy + math.sin(a) * s * 1.1))
        painter.setBrush(qc(color))
        painter.drawEllipse(QRectF(cx - 1.3, cy - 1.3, 2.6, 2.6))
        painter.setBrush(Qt.NoBrush)
    elif key == "refresh":
        painter.drawArc(QRectF(cx - s, cy - s, s * 2, s * 2), 30 * 16, 290 * 16)
        painter.drawLine(QPointF(cx - s * 0.95, cy - s * 0.3), QPointF(cx - s * 0.42, cy - s * 0.95))
        painter.drawLine(QPointF(cx - s * 0.42, cy - s * 0.95), QPointF(cx - s * 0.05, cy - s * 0.62))
    elif key == "search":
        painter.drawEllipse(QRectF(cx - s * 0.7, cy - s * 0.7, s * 1.4, s * 1.4))
        painter.drawLine(QPointF(cx + s * 0.45, cy + s * 0.45), QPointF(cx + s, cy + s))
    elif key == "funnel":
        painter.drawLine(QPointF(cx - s, cy - s * 0.5), QPointF(cx + s, cy - s * 0.5))
        painter.drawLine(QPointF(cx - s * 0.55, cy - s * 0.15), QPointF(cx + s * 0.55, cy - s * 0.15))
        painter.drawLine(QPointF(cx - s * 0.2, cy + s * 0.2), QPointF(cx + s * 0.2, cy + s * 0.2))
        painter.drawLine(QPointF(cx, cy + s * 0.2), QPointF(cx, cy + s * 0.8))
    elif key == "edit":
        painter.drawLine(QPointF(cx - s * 0.8, cy + s * 0.8), QPointF(cx - s * 0.2, cy + s * 0.5))
        painter.drawLine(QPointF(cx - s * 0.2, cy + s * 0.5), QPointF(cx + s * 0.9, cy - s * 0.8))
        painter.drawLine(QPointF(cx + s * 0.9, cy - s * 0.8), QPointF(cx + s * 0.45, cy - s * 1.0))
        painter.drawLine(QPointF(cx + s * 0.45, cy - s * 1.0), QPointF(cx - s * 0.65, cy + s * 0.35))
    elif key == "check":
        painter.drawLine(QPointF(cx - s * 0.9, cy), QPointF(cx - s * 0.25, cy + s * 0.6))
        painter.drawLine(QPointF(cx - s * 0.25, cy + s * 0.6), QPointF(cx + s * 0.9, cy - s * 0.65))
    elif key == "download":
        painter.drawLine(QPointF(cx, cy - s * 0.85), QPointF(cx, cy + s * 0.6))
        painter.drawLine(QPointF(cx - s * 0.5, cy + s * 0.15), QPointF(cx, cy + s * 0.6))
        painter.drawLine(QPointF(cx + s * 0.5, cy + s * 0.15), QPointF(cx, cy + s * 0.6))
        painter.drawLine(QPointF(cx - s * 0.8, cy + s * 0.9), QPointF(cx + s * 0.8, cy + s * 0.9))
    elif key == "rocket":
        painter.drawEllipse(QRectF(cx - s * 0.5, cy - s * 0.6, s, s * 1.1))
        painter.drawLine(QPointF(cx - s * 0.35, cy + s * 0.1), QPointF(cx - s * 0.8, cy + s * 0.9))
        painter.drawLine(QPointF(cx + s * 0.35, cy + s * 0.1), QPointF(cx + s * 0.8, cy + s * 0.9))
        painter.drawLine(QPointF(cx - s * 0.2, cy + s * 0.5), QPointF(cx, cy + s * 0.95))
        painter.drawLine(QPointF(cx + s * 0.2, cy + s * 0.5), QPointF(cx, cy + s * 0.95))
    else:
        painter.drawEllipse(QRectF(cx - s, cy - s, s * 2, s * 2))
        painter.setBrush(qc(color))
        painter.drawEllipse(QRectF(cx - 1.2, cy - 1.2, 2.4, 2.4))
        painter.setBrush(Qt.NoBrush)


class GlyphIcon(QWidget):
    """自绘小图标（QPainter 描边 1.8px，替代纤细的字体码点图标）。

    用于规则分类标题、文件输入行、统计卡等装饰性图标，视觉粗细统一。
    支持键名：folder / document / chart / sparkle / refresh / search / funnel /
    edit / check / download / rocket / play / view。
    color 取值：""=主题强调色，'muted'=次要文字色，或具体 "#RRGGBB"。
    """

    def __init__(self, key: str, size: int = 16, color: str = "", parent=None):
        super().__init__(parent)
        self.key = key
        self._color = color
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_color(self, color: str):
        self._color = color
        self.update()

    def refresh_theme(self):
        self.update()

    def _resolved(self):
        p = THEME.p
        if self._color == "muted":
            return p.text_muted
        if self._color.startswith("#"):
            return self._color
        return p.accent

    def paintEvent(self, e):
        col = self._resolved()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        # 绘制基准取 0.30w（原 0.24w 图形仅占控件 ~55%，视觉偏小）
        draw_glyph(painter, self.key, col, w / 2, w / 2, w * 0.30)


class IconButton(QPushButton):
    """带自绘图标的主按钮（primary/tonal/soft/ghost）——替代字体码点图标。

    图标用 QPainter 画进 QPixmap 后经 setIcon 交给 QSS 渲染：由按钮样式自动
    完成「图标 + 文字」的排布与垂直居中，文字仍走 ClearType，不会产生叠影。
    图标色随按钮类型与可用状态自动取：primary→accent_on，tonal/soft→accent，
    ghost/默认→text，禁用→text_muted。主题切换时 refresh_theme 重建图标。

    用法：
        IconButton("play", "开始净化", "primary")
    """

    def __init__(self, icon_key: str | None, text: str, kind: str = "", parent=None):
        super().__init__(text, parent)
        self.icon_key = icon_key
        if kind:
            self.setObjectName(kind)
        self.setCursor(Qt.PointingHandCursor)
        self.setIconSize(QSize(20, 20))
        self._apply_icon()

    def set_icon(self, key: str | None):
        self.icon_key = key
        self._apply_icon()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.EnabledChange:
            self._apply_icon()

    def refresh_theme(self):
        self._apply_icon()

    def _icon_color(self) -> QColor:
        p = THEME.p
        name = self.objectName()
        if not self.isEnabled():
            return qc(p.text_muted)
        if name == "primary":
            return qc(p.accent_on)
        if name in ("tonal", "soft"):
            return qc(p.accent)
        return qc(p.text)

    def _apply_icon(self):
        if not self.icon_key:
            self.setIcon(QIcon())
            return
        # 2x 画布（32px）绘制，setIconSize(20) 时缩放显示 → 线宽需按 2x 放大
        # （否则 20px 显示下笔画会缩成 1.1px，反而比字体图标更细）
        size = 32
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        draw_glyph(painter, self.icon_key, self._icon_color(), size / 2.0, size / 2.0,
                   size * 0.32, width=4.0)
        painter.end()
        self.setIcon(QIcon(pm))


class Card(QFrame):
    """玻璃卡片容器：顶部高光 + 侧边强调色 + 细边框。

    v1.6.1：移除 QGraphicsDropShadowEffect —— Qt 挂上图形特效后会把整个控件
    离屏栅格化到 QImage，ClearType 亚像素渲染被禁用，卡内所有文字退化成
    灰阶抗锯齿（实测整体发糊）。阴影放弃：用 paintEvent 的细边框 + 顶部高光
    拉开层次，文字恢复清晰。
    """

    def __init__(self, parent=None, radius: int | None = None, hoverable: bool = False):
        super().__init__(parent)
        self._hoverable = hoverable
        self._hover = False
        self._radius = radius
        self.setObjectName("glasscard")
        self.setAttribute(Qt.WA_StyledBackground, True)

    def paintEvent(self, event):
        p = THEME.p
        radius = self._radius if self._radius is not None else p.radius_card
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(QRectF(r), radius, radius)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipPath(path)
        color = card_color(p, hover=self._hover and self._hoverable)
        painter.fillPath(path, color)
        # 顶部高光：让玻璃有厚度
        glow = QLinearGradient(0, 0, 0, self.height())
        glow.setColorAt(0, qc("#FFFFFF", 0.075 if p.dark else 0.42))
        glow.setColorAt(0.45, qc("#FFFFFF", 0))
        painter.fillPath(path, glow)
        # 侧边淡入的强调色，进一步拉开层次
        side = QLinearGradient(0, 0, self.width(), 0)
        side.setColorAt(0, qc(p.accent, 0.045 if p.dark else 0.020))
        side.setColorAt(0.5, qc(p.accent, 0))
        painter.fillPath(path, side)
        painter.setPen(QPen(qc(p.border, p.border_alpha + (0.10 if self._hover and self._hoverable else 0)), 1))
        painter.drawPath(path)

    def enterEvent(self, event):
        if self._hoverable:
            self._hover = True
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self._hoverable:
            self._hover = False
            self.update()
        super().leaveEvent(event)


class NavButton(QWidget):
    """侧栏导航按钮：左侧自绘图标 + 文字，选中态高亮 + 指示条。

    v1.4.1：图标由字体码点（Segoe 图标字体，笔画细且报告中心等字形渲染异常）
    改为 QPainter 自绘，统一 1.7px 描边，与窗口按钮图形风格一致。
    """

    # 8 方向单位向量（角度 45° 递增），用于齿轮齿等放射状绘制
    _CS = [(1, 0), (0.707, 0.707), (0, 1), (-0.707, 0.707),
           (-1, 0), (-0.707, -0.707), (0, -1), (0.707, -0.707)]
    clicked = Signal()

    def __init__(self, glyph: str, text: str, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.label_text = text
        self._active = False
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(42)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(40, 0, 10, 0)   # 左侧 40px：14 留白 + 18 图标 + 8 间距
        lay.setSpacing(11)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("navtext")
        lay.addWidget(self.text_label, 1)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("navbtn")
        self._update_style()

    def set_active(self, active: bool):
        self._active = active
        self._update_style()
        self.update()

    def refresh_theme(self):
        """主题切换后重刷内联样式。"""
        self._update_style()
        self.update()

    def _update_style(self):
        p = THEME.p
        if self._active:
            bg = rgba(p.accent, 0.16 if p.dark else 0.12)
            self.setStyleSheet(f"""
                QWidget#navbtn {{ background: {bg}; border-radius: 10px; }}
                QLabel#navtext {{ color: {p.accent}; font-weight: 600; font-size: 14px; }}
            """)
        else:
            bg = rgba(p.text, 0.08) if self._hover else "transparent"
            col = p.text if self._hover else p.text_dim
            self.setStyleSheet(f"""
                QWidget#navbtn {{ background: {bg}; border-radius: 10px; }}
                QLabel#navtext {{ color: {col}; font-size: 14px; }}
            """)

    # ------------------------------------------------------------------ 自绘图标
    def _icon_color(self):
        p = THEME.p
        return qc(p.accent if self._active else (p.text if self._hover else p.text_dim))

    def _paint_icon(self, painter: QPainter, color: QColor, r: QRectF):
        """按 glyph 自绘 18×18 图标（实际放大到 ~21px 视觉，统一 1.7px 描边）。"""
        cx, cy = r.center().x(), r.center().y()
        # 坐标按 18px 盒设计，统一放大 1.18 倍让导航图标更醒目
        painter.save()
        painter.translate(cx, cy)
        painter.scale(1.18, 1.18)
        painter.translate(-cx, -cy)
        pen = QPen(color, 1.55)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)

        if self.glyph in ("home", "compass"):
            # 屋顶 + 房体
            painter.drawLine(QPointF(cx - 6.5, cy - 1.5), QPointF(cx, cy - 6.0))
            painter.drawLine(QPointF(cx, cy - 6.0), QPointF(cx + 6.5, cy - 1.5))
            painter.drawRoundedRect(QRectF(cx - 4.6, cy - 1.8, 9.2, 6.0), 1.0, 1.0)
        elif self.glyph == "apps":
            # 2×2 网格（跨度与其他导航图标一致）
            s = 5.8
            for dx in (-1, 1):
                for dy in (-1, 1):
                    painter.drawRoundedRect(
                        QRectF(cx + dx * 2.5 - s / 2, cy + dy * 2.5 - s / 2, s, s), 1.3, 1.3)
        elif self.glyph in ("settings", "palette"):
            # 齿轮：外圆 + 放射齿 + 中心点（palette 走设置页入口，视觉近似齿轮）
            r_out = 5.4
            painter.drawEllipse(QRectF(cx - r_out, cy - r_out, r_out * 2, r_out * 2))
            for rx, ry in self._CS:
                painter.drawLine(
                    QPointF(cx + rx * 3.9, cy + ry * 3.9),
                    QPointF(cx + rx * 7.2, cy + ry * 7.2))
            painter.setBrush(color)
            painter.drawEllipse(QRectF(cx - 1.1, cy - 1.1, 2.2, 2.2))
            painter.setBrush(Qt.NoBrush)
        elif self.glyph == "history":
            # 时钟：外圆 + 时针分针 + 中心点
            painter.drawEllipse(QRectF(cx - 6.3, cy - 6.3, 12.6, 12.6))
            painter.drawLine(QPointF(cx, cy - 4.0), QPointF(cx, cy))
            painter.drawLine(QPointF(cx, cy), QPointF(cx + 3.4, cy - 0.2))
            painter.setBrush(color)
            painter.drawEllipse(QRectF(cx - 1.0, cy - 1.0, 2.0, 2.0))
            painter.setBrush(Qt.NoBrush)
        elif self.glyph == "brush":
            # 画笔提示（OCR/去污类）
            painter.drawLine(QPointF(cx - 5.0, cy + 5.0), QPointF(cx + 2.0, cy - 4.6))
            painter.drawLine(QPointF(cx - 1.0, cy - 1.6), QPointF(cx + 1.4, cy + 0.8))
            painter.setBrush(color)
            painter.drawEllipse(QRectF(cx + 1.4, cy - 5.2, 3.0, 3.0))
            painter.setBrush(Qt.NoBrush)
        else:
            # 兜底：圆 + 中心点
            painter.drawEllipse(QRectF(cx - 5.5, cy - 5.5, 11, 11))
            painter.setBrush(color)
            painter.drawEllipse(QRectF(cx - 1.2, cy - 1.2, 2.4, 2.4))
            painter.setBrush(Qt.NoBrush)
        painter.restore()

    def paintEvent(self, e):
        super().paintEvent(e)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # 左侧图标：14px 左边距处，18×18 垂直居中
        icon_rect = QRectF(14, (self.height() - 18) / 2, 18, 18)
        self._paint_icon(painter, self._icon_color(), icon_rect)
        if self._active:
            p = THEME.p
            h = 20
            y = (self.height() - h) / 2
            path = QPainterPath()
            path.addRoundedRect(QRectF(2, y, 3, h), 1.5, 1.5)
            painter.setPen(Qt.NoPen)
            painter.fillPath(path, qc(p.accent))

    def enterEvent(self, e):
        self._hover = True
        self._update_style()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self._update_style()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class ToggleSwitch(QWidget):
    """开关控件：滑块带过渡动画与柔和阴影。"""
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self._hover = False
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(40, 22)
        self.setCursor(Qt.PointingHandCursor)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.valueChanged.connect(self._on_anim)

    def is_checked(self) -> bool:
        return self._checked

    def set_checked(self, v: bool, emit: bool = False):
        if self._checked != v:
            self._checked = v
            self._animate_to(1.0 if v else 0.0)
            if emit:
                self.toggled.emit(v)

    def _animate_to(self, target: float):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_anim(self, value):
        self._pos = float(value)
        self.update()

    def paintEvent(self, e):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        track = QRectF(1, 4, 38, 14)
        path = QPainterPath()
        path.addRoundedRect(track, 7, 7)
        if self._checked:
            g = QLinearGradient(track.topLeft(), track.topRight())
            g.setColorAt(0, qc(p.accent))
            g.setColorAt(1, qc(p.accent_hover))
            painter.fillPath(path, g)
        else:
            painter.fillPath(path, qc(p.text, 0.14 if not self._hover else 0.20))
        # 滑块：位置由动画插值
        knob_x = 4 + self._pos * 18
        knob = QRectF(knob_x, 2, 18, 18)
        painter.setPen(QPen(qc(p.shadow or p.bg, 0.30), 1))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(knob)
        # 滑块内的小圆点
        painter.setPen(Qt.NoPen)
        painter.setBrush(qc(p.accent, 0.35 if self._checked else 0.12))
        painter.drawEllipse(QRectF(knob_x + 7, 9, 4, 4))

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.set_checked(not self._checked, emit=True)
        super().mousePressEvent(e)


class SegmentedControl(QFrame):
    """分段选择器。"""
    currentChanged = Signal(int)

    def __init__(self, items: list[str], parent=None):
        super().__init__(parent)
        self.items = items
        self.current = 0
        self._buttons = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        for i, text in enumerate(items):
            b = QPushButton(text)
            b.setObjectName("segbtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: self.set_current(idx))
            lay.addWidget(b)
            self._buttons.append(b)
        self.setObjectName("seg")
        self._refresh()

    def set_current(self, idx: int, emit: bool = True):
        if idx == self.current:
            return
        self.current = idx
        self._refresh()
        if emit:
            self.currentChanged.emit(idx)

    def refresh_theme(self):
        self._refresh()

    def _refresh(self):
        p = THEME.p
        # v1.7.1：给分段控件加可见轨道背景（此前透明导致未选中项像漂浮文字）
        self.setStyleSheet(
            f"QFrame#seg {{ background: {rgba(p.text, 0.06)}; "
            f"border: 1px solid {rgba(p.text, 0.12)}; border-radius: 10px; }}")
        for i, b in enumerate(self._buttons):
            if i == self.current:
                b.setStyleSheet(f"""
                    QPushButton#segbtn {{ background: {p.accent}; color: {p.accent_on};
                        border-radius: 7px; font-size: 12px; padding: 5px 13px; font-weight: 600; }}
                """)
            else:
                b.setStyleSheet(f"""
                    QPushButton#segbtn {{ background: transparent; color: {p.text_dim};
                        border-radius: 7px; font-size: 12px; padding: 5px 13px; }}
                    QPushButton#segbtn:hover {{ background: {rgba(p.text, 0.08)}; color: {p.text}; }}
                """)


class StatTile(QWidget):
    """统计数字卡片：大数字 + 标签 + 可选自绘图标（glyph 传图标键名）。"""
    def __init__(self, label: str, value: str, accent: str = "", glyph: str = "", parent=None):
        super().__init__(parent)
        self._accent = accent
        self._glyph = glyph
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(3)
        top = QHBoxLayout()
        self.value_label = QLabel(value)
        self._icon_label = None
        if glyph:
            ic = GlyphIcon(glyph, 20, accent or "accent")
            self._icon_label = ic
            ic.setStyleSheet("background: transparent;")
            top.addWidget(ic, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.name_label = QLabel(label)
        lay.addWidget(self.name_label)
        self.refresh_theme()

    def refresh_theme(self):
        p = THEME.p
        c = self._accent or p.text
        self.value_label.setStyleSheet(
            f"font-size: 28px; font-weight: 700; color: {c};"
            f'font-family: "{UI_FONT_FAMILIES[0]}", "{UI_FONT_FAMILIES[1]}"; background: transparent;')
        if self._icon_label is not None and hasattr(self._icon_label, "refresh_theme"):
            self._icon_label.refresh_theme()
        self.name_label.setStyleSheet(
            f"font-size: 12px; color: {p.text_muted}; background: transparent;")
        # 主题切换时保持数字在左：重建布局顺序
        lay = self.layout()
        top = lay.itemAt(0).layout()
        while top.count():
            it = top.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        top.addWidget(self.value_label)
        top.addStretch(1)
        if self._icon_label is not None:
            top.addWidget(self._icon_label, 0, Qt.AlignTop)

    def set_value(self, v: str):
        self.value_label.setText(str(v))


class Tag(QLabel):
    """小标签。"""
    def __init__(self, text: str, color: str = "", parent=None):
        super().__init__(text, parent)
        self._color_key = color
        self.refresh_theme()

    def refresh_theme(self):
        p = THEME.p
        c = self._color_key or p.accent
        self.setStyleSheet(f"""
            QLabel {{ background: {rgba(c, 0.15)}; color: {c};
                border: 1px solid {rgba(c, 0.22)};
                border-radius: 10px; padding: 3px 10px; font-size: 12px; }}
        """)


class MetricCell(QWidget):
    """指标单元：小图标 + 眉题标签在上，数值在下（报告中心概览用）。"""

    def __init__(self, label: str, value: str = "--", color: str = "",
                 glyph: str = "", parent=None):
        super().__init__(parent)
        self._accent = color
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        self._icon = GlyphIcon(glyph, 16, color) if glyph else None
        if self._icon is not None:
            self._icon.setStyleSheet("background: transparent;")
            head.addWidget(self._icon, 0, Qt.AlignVCenter)
        self._name = QLabel(label)
        self._name.setObjectName("tp-colhead")
        head.addWidget(self._name)
        head.addStretch(1)
        lay.addLayout(head)
        self.value_label = QLabel(value)
        lay.addWidget(self.value_label)
        self.refresh_theme()

    def set_value(self, v: str):
        self.value_label.setText(str(v))

    def refresh_theme(self):
        p = THEME.p
        self.value_label.setStyleSheet(
            f'font-size: 17px; font-weight: 700; color: {self._accent or p.text};'
            f'background: transparent;')
        if self._icon is not None and hasattr(self._icon, "refresh_theme"):
            self._icon.refresh_theme()
        self._name.setStyleSheet("background: transparent;")


class ChoiceButton(QPushButton):
    """单选弹层：点击弹出选择菜单（互斥项选一），按钮文字随选择更新。

    用于「繁简转换（不转换/转简体/转繁体）」「明暗模式（跟随系统/浅色/深色）」
    这类多选一场景，替代一排互斥开关；菜单由系统渲染，离屏/缩放下都清晰。
    """

    changed = Signal(str)

    def __init__(self, options, value="", label: str = "", parent=None):
        super().__init__(parent)
        # options: [(value, label), ...]
        self._options = list(options)
        self._label = label
        self._value = value if any(v == value for v, _ in self._options) else (
            self._options[0][0] if self._options else "")
        self.setObjectName("choicebtn")
        self.setCursor(Qt.PointingHandCursor)
        menu = QMenu(self)
        self._group = QActionGroup(menu)
        self._group.setExclusive(True)
        self._actions = {}
        for v, text in self._options:
            act = QAction(text, menu)
            act.setCheckable(True)
            act.setChecked(v == self._value)
            act.triggered.connect(lambda _checked=False, val=v: self._pick(val))
            self._group.addAction(act)
            menu.addAction(act)
            self._actions[v] = act
        self.setMenu(menu)
        self._sync_text()

    def value(self) -> str:
        return self._value

    def set_value(self, v: str, emit: bool = False):
        if v == self._value or v not in self._actions:
            return
        self._value = v
        self._actions[v].setChecked(True)
        self._sync_text()
        if emit:
            self.changed.emit(v)

    def _pick(self, v: str):
        if v == self._value:
            return
        self._value = v
        self._sync_text()
        self.changed.emit(v)

    def _sync_text(self):
        text = next((t for v, t in self._options if v == self._value), "")
        self.setText(f"{self._label}：{text}" if self._label else text)


class StatusBadge(QLabel):
    """状态徽章（成功 / 警告 / 危险 / 信息）。"""
    def __init__(self, text: str, kind: str = "info", parent=None):
        super().__init__(text, parent)
        self._kind = kind
        self.set_kind(kind)

    def refresh_theme(self):
        self.set_kind(self._kind)

    def set_kind(self, kind: str):
        self._kind = kind
        p = THEME.p
        c = {"success": p.success, "warning": p.warning, "danger": p.danger,
             "info": p.accent}.get(kind, p.accent)
        self.setStyleSheet(f"""
            QLabel {{ background: {rgba(c, 0.15)}; color: {c};
                border: 1px solid {rgba(c, 0.28)};
                border-radius: 10px; padding: 3px 11px; font-size: 12px; font-weight: 600; }}
        """)


class Divider(QFrame):
    """水平分隔线。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("divider")
        self.setFixedHeight(1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)


class ProgressBar(QFrame):
    """细进度条：可选文字说明。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self._value = 0
        self.setMinimumWidth(40)

    def set_value(self, v: int):
        self._value = max(0, min(100, int(v)))
        self.update()

    def paintEvent(self, e):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        bg = QRectF(0, 1, self.width(), 4)
        painter.setPen(Qt.NoPen)
        painter.setBrush(qc(p.text, 0.09))
        painter.drawRoundedRect(bg, 2, 2)
        if self._value > 0:
            w = max(4, self.width() * self._value / 100)
            g = QLinearGradient(0, 0, w, 0)
            g.setColorAt(0, qc(p.accent))
            g.setColorAt(1, qc(p.accent_hover))
            painter.setBrush(g)
            painter.drawRoundedRect(QRectF(0, 1, w, 4), 2, 2)


class ScoreRing(QWidget):
    """质量评分环：0~100 分，带渐变与中心文字。"""
    def __init__(self, value: int = 0, size: int = 92, parent=None):
        super().__init__(parent)
        self._value = 0
        self._target = value
        self.setFixedSize(size, size)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(500)
        self._anim.valueChanged.connect(self._on_anim)
        if value:
            QTimer.singleShot(80, lambda: self.set_value(value))

    def set_value(self, value: int):
        self._target = max(0, min(100, int(value)))
        self._anim.stop()
        self._anim.setStartValue(self._value)
        self._anim.setEndValue(float(self._target))
        self._anim.start()

    def _on_anim(self, v):
        self._value = float(v)
        self.update()

    def paintEvent(self, e):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        m = 8
        rect = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)
        pen = QPen(qc(p.text, 0.10), 8)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(rect)
        # 评分弧
        span = -int(360 * self._value / 100 * 16)
        color = p.success if self._value >= 80 else (p.warning if self._value >= 55 else p.danger)
        pen = QPen(qc(color), 8)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, 90 * 16, span)
        # 中心文字
        num_font = QFont()
        num_font.setFamilies(UI_FONT_FAMILIES)
        num_font.setPixelSize(26)
        num_font.setBold(True)
        painter.setPen(qc(p.text))
        painter.setFont(num_font)
        painter.drawText(rect, Qt.AlignCenter, str(int(self._value)))
        cap_font = QFont()
        cap_font.setFamilies(UI_FONT_FAMILIES)
        cap_font.setPixelSize(12)
        painter.setPen(qc(p.text_muted))
        painter.setFont(cap_font)
        painter.drawText(QRectF(0, self.height() * 0.66, self.width(), 20), Qt.AlignCenter, "质量分")


class EmptyState(QWidget):
    """空状态占位：图标 + 标题 + 说明。"""
    def __init__(self, glyph: str, title: str, hint: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        ic = QLabel(glyph)
        ic.setFont(glyph_font(42))
        ic.setStyleSheet(f"color: {rgba(THEME.p.accent, 0.35)};")
        ic.setAlignment(Qt.AlignCenter)
        lay.addWidget(ic)
        t = QLabel(title)
        t.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {THEME.p.text_dim};")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        if hint:
            h = QLabel(hint)
            h.setStyleSheet(f"font-size: 12px; color: {THEME.p.text_muted};")
            h.setAlignment(Qt.AlignCenter)
            lay.addWidget(h)


class Toast(QWidget):
    """轻量提示条：窗口内浮层（不再新建透明顶层窗口，文字可走 ClearType）。"""
    def __init__(self, parent, message: str, kind: str = "info", duration: int = 2400):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        p = THEME.p
        color = {"info": p.accent, "success": p.success, "warning": p.warning,
                 "danger": p.danger}.get(kind, p.accent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 18, 10)
        lay.setSpacing(10)
        bar = QLabel()
        bar.setObjectName("toastbar")
        bar.setFixedSize(3, 16)
        lay.addWidget(bar)
        lbl = QLabel(message)
        lbl.setObjectName("toastmsg")
        lay.addWidget(lbl)
        self.setStyleSheet(f"""
            QWidget#toast {{ background: {p.surface().name()};
                border: 1px solid {rgba(color, 0.38)}; border-radius: 11px; }}
            QLabel#toastbar {{ background: {color}; border-radius: 2px; }}
            QLabel#toastmsg {{ color: {p.text}; font-size: 13px; background: transparent; }}
        """)
        self.adjustSize()
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._timer.start(duration)

    def pop(self, parent_widget):
        """在父窗口顶部居中显示（作为子浮层，随窗口移动/裁剪）。"""
        if parent_widget is None:
            return
        self.adjustSize()
        x = max(8, (parent_widget.width() - self.width()) // 2)
        self.move(x, 60)
        self.show()
        self.raise_()


class SectionHeading(QLabel):
    """分组标题：带渐变竖线装饰。"""
    def __init__(self, text: str, parent=None, accent: bool = False):
        super().__init__(text, parent)
        self._accent = accent
        self.refresh_theme()

    def refresh_theme(self):
        p = THEME.p
        c = p.accent if self._accent else p.text_dim
        self.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {c}; padding: 3px 0px 5px 11px;"
            f"border-left: 3px solid {rgba(p.accent, 0.75 if self._accent else 0.35)};"
            f"background: transparent;")


class HelpIcon(QWidget):
    """选项旁的问号帮助图标：鼠标悬停即时显示解释（跟随光标，不挡操作）。

    用法：
        HelpIcon("自动分章：按「第X章/回/节」标题把全文切分为章节结构")
    """

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._help = text
        self._hover = False
        self.setFixedSize(18, 18)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTipDuration(60000)

    def set_help(self, text: str):
        self._help = text

    def refresh_theme(self):
        self.update()

    def _show_tip(self):
        p = THEME.p
        try:
            pos = self.mapToGlobal(QPoint(4, self.height() + 8))
        except Exception:
            pos = QPoint(0, 0)
        # 支持富文本：较长的说明用 <br> 换行排列，避免超宽单行
        QToolTip.showText(pos, self._help.replace("\n", "<br>"), self, self.rect(), 60000)

    def enterEvent(self, e):
        self._hover = True
        self.update()
        self._tip_timer = QTimer(self)
        self._tip_timer.setSingleShot(True)
        self._tip_timer.timeout.connect(self._show_tip)
        self._tip_timer.start(320)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        t = getattr(self, "_tip_timer", None)
        if t is not None:
            t.stop()
        QToolTip.hideText()
        super().leaveEvent(e)

    def paintEvent(self, e):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        # 常态：细边框圆 + 半透明问号；悬停：填充主题色、反白问号
        if self._hover:
            painter.setPen(Qt.NoPen)
            painter.setBrush(qc(p.accent))
            painter.drawEllipse(r)
            painter.setPen(qc(p.accent_on))
            painter.setFont(self._q_font())
            painter.drawText(r, Qt.AlignCenter, "?")
        else:
            painter.setPen(QPen(qc(p.text_dim, 0.95), 1.3))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(r)
            painter.setPen(qc(p.text_dim))
            painter.setFont(self._q_font())
            painter.drawText(r, Qt.AlignCenter, "?")

    def _q_font(self):
        f = QFont()
        f.setFamilies(["Segoe UI", "Arial"])
        f.setPixelSize(12)
        f.setBold(True)
        return f


class ArrowSpinBox(QSpinBox):
    """数字输入框：右侧上下箭头由 QPainter 自绘实心三角。

    背景：QSS 的 border-left/top + rotate(45deg) 三角在 Windows 原生渲染
    下会变形（用户实机呈残破竖线「乱码」）；QProxyStyle 方案在应用级 QSS
    下调用路径不稳定。最终改为 QSpinBox 子类：super().paintEvent() 由
    QSS 绘制边框/文本/按钮 hover 背景，之后再叠画两个实心小三角，
    QPainter 直绘跨平台稳定。

    用法：数字输入框用 ArrowSpinBox 替换 QSpinBox 即可。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if h < 20:
            painter.end()
            return
        btn_w = 20
        x = w - btn_w
        # 竖向分隔线（与 QSS up/down-button 的 border-left 一致，明暗可辨）
        painter.setPen(QPen(qc(p.border, 0.22), 1))
        painter.drawLine(int(x) + 1, 2, int(x) + 1, int(h) - 3)
        # 上下箭头中心
        cx = w - btn_w / 2.0
        up_cy = h * 0.26
        dn_cy = h * 0.74
        s = 3.0
        col = qc(p.text_dim)
        painter.setPen(QPen(col, 0.9))
        painter.setBrush(col)
        # 上三角（尖朝上）
        painter.drawPolygon([QPointF(cx, up_cy - s * 0.75),
                             QPointF(cx - s, up_cy + s * 0.38),
                             QPointF(cx + s, up_cy + s * 0.38)])
        # 下三角（尖朝下）
        painter.drawPolygon([QPointF(cx - s, dn_cy - s * 0.38),
                             QPointF(cx + s, dn_cy - s * 0.38),
                             QPointF(cx, dn_cy + s * 0.75)])
        painter.end()

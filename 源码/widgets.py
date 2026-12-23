# -*- coding: utf-8 -*-
"""常用玻璃风格控件：Card / NavButton / ToggleSwitch / Toast / SegmentedControl /
StatTile / Tag / Divider / ScoreRing / EmptyState / ProgressBar / Heading。

v1.2.0 视觉重构：更强的层次、细腻的动效与状态反馈，API 保持向后兼容。
"""

from __future__ import annotations

from PySide6.QtCore import (QEvent, QPoint, QPointF, QPropertyAnimation, QRect, QRectF,
                            QSize, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QToolTip, QVBoxLayout, QWidget)

from theme import (THEME, card_color, glyph_font, qc, rgba, btn_radius, UI_FONT_FAMILIES)


class Card(QFrame):
    """玻璃卡片容器：柔和阴影 + 顶部高光 + 可 hover 抬升。"""

    def __init__(self, parent=None, radius: int | None = None, hoverable: bool = False):
        super().__init__(parent)
        self._hoverable = hoverable
        self._hover = False
        self._radius = radius
        self.setObjectName("glasscard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(20)
        self._shadow.setOffset(0, 4)
        self._update_shadow(False)
        self.setGraphicsEffect(self._shadow)

    def _update_shadow(self, hover: bool):
        p = THEME.p
        c = QColor(p.shadow or p.bg)
        c.setAlphaF(0.30 if hover and self._hoverable else 0.20)
        self._shadow.setColor(c)
        self._shadow.setBlurRadius(26 if hover else 18)
        self._shadow.setOffset(0, 6 if hover else 3)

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
        painter.setPen(QPen(qc(p.border, p.border_alpha + (0.04 if self._hover and self._hoverable else 0)), 1))
        painter.drawPath(path)

    def enterEvent(self, event):
        if self._hoverable:
            self._hover = True
            self._update_shadow(True)
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self._hoverable:
            self._hover = False
            self._update_shadow(False)
            self.update()
        super().leaveEvent(event)


class NavButton(QWidget):
    """侧栏导航按钮：左侧强调指示条 + 图标 + 文字，选中态高亮。"""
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
        lay.setContentsMargins(12, 0, 10, 0)
        lay.setSpacing(11)
        self.icon_label = QLabel(glyph)
        self.icon_label.setFont(glyph_font(17))
        self.icon_label.setFixedWidth(22)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("navtext")
        lay.addWidget(self.icon_label)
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
            self.icon_label.setStyleSheet(f"color: {p.accent};")
        else:
            bg = rgba(p.text, 0.08) if self._hover else "transparent"
            col = p.text if self._hover else p.text_dim
            self.setStyleSheet(f"""
                QWidget#navbtn {{ background: {bg}; border-radius: 10px; }}
                QLabel#navtext {{ color: {col}; font-size: 14px; }}
            """)
            self.icon_label.setStyleSheet(f"color: {col};")

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._active:
            p = THEME.p
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            h = 20
            y = (self.height() - h) / 2
            path = QPainterPath()
            path.addRoundedRect(QRectF(2, y, 3, h), 1.5, 1.5)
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
        self.setStyleSheet("QFrame#seg { background: transparent; }")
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
    """统计数字卡片：大数字 + 标签 + 可选图标。"""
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
            ic = QLabel(glyph)
            ic.setFont(glyph_font(18))
            self._icon_label = ic
            top.addWidget(ic)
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
        if self._icon_label is not None:
            self._icon_label.setStyleSheet(
                f"color: {rgba(self._accent or p.accent, 0.55)}; background: transparent;")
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
            top.addWidget(self._icon_label)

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
        self.setFixedSize(16, 16)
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
            painter.setPen(QPen(qc(p.text_muted, 0.8 if not p.dark else 0.65), 1.2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(r)
            painter.setPen(qc(p.text_muted))
            painter.setFont(self._q_font())
            painter.drawText(r, Qt.AlignCenter, "?")

    def _q_font(self):
        f = QFont()
        f.setFamilies(["Segoe UI", "Arial"])
        f.setPixelSize(11)
        f.setBold(True)
        return f

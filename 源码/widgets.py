# -*- coding: utf-8 -*-
"""常用玻璃风格控件：Card / NavButton / ToggleSwitch / Toast / SegmentedControl /
StatTile / Tag / ProgressBar / Heading。风格与参考工具一致。"""

from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from theme import THEME, card_color, qc, rgba, btn_radius


class Card(QFrame):
    """玻璃卡片容器。"""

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
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect().adjusted(1, 1, -1, -1)), radius, radius)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipPath(path)
        color = card_color(p, hover=self._hover and self._hoverable)
        painter.fillPath(path, color)
        painter.setPen(QPen(qc(p.border, p.border_alpha), 1))
        painter.drawPath(path)
        # 顶部高光
        glow = QLinearGradient(0, 0, 0, self.height())
        glow.setColorAt(0, qc("#FFFFFF", 0.05 if p.dark else 0.35))
        glow.setColorAt(0.5, qc("#FFFFFF", 0))
        painter.fillPath(path, glow)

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


from PySide6.QtGui import QLinearGradient  # noqa: E402


class NavButton(QWidget):
    """侧栏导航按钮：左侧图标 + 文字，选中态高亮。"""
    clicked = Signal()

    def __init__(self, glyph: str, text: str, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.label_text = text
        self._active = False
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 8, 0)
        lay.setSpacing(10)
        self.icon_label = QLabel(glyph)
        from theme import glyph_font
        self.icon_label.setFont(glyph_font(16))
        self.icon_label.setFixedWidth(22)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("navtext")
        lay.addWidget(self.icon_label)
        lay.addWidget(self.text_label, 1)
        self.setAttribute(Qt.WA_StyledBackground, True)

    def set_active(self, active: bool):
        self._active = active
        self._update_style()

    def _update_style(self):
        p = THEME.p
        self.icon_label.setText(p.text if False else self.glyph)
        if self._active:
            self.setStyleSheet(f"""
                QWidget#navbtn {{ background: {rgba(p.accent, 0.16)}; border-radius: 9px; }}
                QLabel#navtext {{ color: {p.accent}; font-weight: 600; font-size: 13px; }}
            """)
            self.icon_label.setStyleSheet(f"color: {p.accent};")
        else:
            bg = rgba(p.text, 0.07) if self._hover else "transparent"
            self.setStyleSheet(f"""
                QWidget#navbtn {{ background: {bg}; border-radius: 9px; }}
                QLabel#navtext {{ color: {p.text_dim if not self._hover else p.text}; font-size: 13px; }}
            """)
            self.icon_label.setStyleSheet(f"color: {p.text_dim};")
        self.setObjectName("navbtn")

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
    """开关控件。"""
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self._hover = False
        self.setFixedSize(38, 22)
        self.setCursor(Qt.PointingHandCursor)

    def is_checked(self) -> bool:
        return self._checked

    def set_checked(self, v: bool, emit: bool = False):
        if self._checked != v:
            self._checked = v
            self.update()
            if emit:
                self.toggled.emit(v)

    def paintEvent(self, e):
        p = THEME.p
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        track = QRectF(1, 3, 36, 16)
        path = QPainterPath()
        path.addRoundedRect(track, 8, 8)
        painter.fillPath(path, qc(p.accent) if self._checked else qc(p.text, 0.16))
        knob_x = 21 if self._checked else 4
        knob = QRectF(knob_x, 2, 18, 18)
        painter.setPen(QPen(qc(p.border, 0.2), 1))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(knob)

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
        self.setStyleSheet("QFrame { background: transparent; }")
        self._refresh()

    def set_current(self, idx: int, emit: bool = True):
        if idx == self.current:
            return
        self.current = idx
        self._refresh()
        if emit:
            self.currentChanged.emit(idx)

    def _refresh(self):
        p = THEME.p
        for i, b in enumerate(self._buttons):
            if i == self.current:
                b.setStyleSheet(f"""
                    QPushButton#segbtn {{ background: {p.accent}; color: {p.accent_on};
                        border-radius: 7px; font-size: 12px; padding: 5px 12px; font-weight: 600; }}
                """)
            else:
                b.setStyleSheet(f"""
                    QPushButton#segbtn {{ background: transparent; color: {p.text_dim};
                        border-radius: 7px; font-size: 12px; padding: 5px 12px; }}
                    QPushButton#segbtn:hover {{ background: {rgba(p.text, 0.07)}; }}
                """)


class StatTile(QWidget):
    """统计数字卡片。"""
    def __init__(self, label: str, value: str, accent: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        self.value_label = QLabel(value)
        self.value_label.setStyleSheet(
            f"font-size: 24px; font-weight: 700; color: {accent or THEME.p.text};")
        self.name_label = QLabel(label)
        self.name_label.setStyleSheet(f"font-size: 12px; color: {THEME.p.text_muted};")
        lay.addWidget(self.value_label)
        lay.addWidget(self.name_label)

    def set_value(self, v: str):
        self.value_label.setText(str(v))


class Tag(QLabel):
    """小标签。"""
    def __init__(self, text: str, color: str = "", parent=None):
        super().__init__(text, parent)
        p = THEME.p
        c = color or p.accent
        self.setStyleSheet(f"""
            QLabel {{ background: {rgba(c, 0.14)}; color: {c};
                border-radius: 9px; padding: 2px 8px; font-size: 11px; }}
        """)


class Toast(QWidget):
    """轻量提示条。"""
    def __init__(self, parent, message: str, kind: str = "info", duration: int = 2600):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        p = THEME.p
        color = {"info": p.accent, "success": p.success, "warning": p.warning,
                 "danger": p.danger}.get(kind, p.accent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lbl = QLabel(message)
        lbl.setStyleSheet(f"color: {p.text}; font-size: 13px;")
        lay.addWidget(lbl)
        self.setStyleSheet(f"""
            QWidget {{ background: {p.surface().name()}; border: 1px solid {rgba(color, 0.4)};
                border-radius: 10px; }}
        """)
        self.adjustSize()
        QTimer.singleShot(duration, self.close)

    def pop(self, parent_widget):
        """在父窗口顶部居中显示。"""
        gp = parent_widget.mapToGlobal(parent_widget.rect().topLeft())
        self.move(gp.x() + (parent_widget.width() - self.width()) // 2, gp.y() + 46)
        self.show()
        self.raise_()


class SectionHeading(QLabel):
    """分组标题。"""
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        p = THEME.p
        self.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {p.text_dim}; padding: 4px 0px;")

"""Shared building blocks for the glass interface: cards, ring, metric tiles, switch, chart..."""
import math
from typing import Optional, Sequence, Tuple

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                             QVBoxLayout, QWidget)

from ui.glass import theme
from ui.glass.theme import qcolor


def prop(widget: QWidget, **values) -> QWidget:
    """Set style-sheet properties (muted, h1, primary, ...) and re-apply the style."""
    for key, value in values.items():
        widget.setProperty(key, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    return widget


def label(text: str = "", **props) -> QLabel:
    item = QLabel(text)
    item.setWordWrap(True)
    return prop(item, **props) if props else item


def button(text: str, primary: bool = False, link: bool = False) -> QPushButton:
    item = QPushButton(text)
    item.setCursor(Qt.PointingHandCursor)
    if primary:
        prop(item, primary=True)
    if link:
        prop(item, link=True)
    return item


def format_clock(seconds: float) -> str:
    seconds = max(0, int(math.ceil(seconds - 1e-9)))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def format_span(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"
    return f"{seconds // 60}m {seconds % 60:02d}s"


class Card(QFrame):
    """A rounded translucent panel (the export's `card`)."""

    def __init__(self, parent=None, glass: bool = False) -> None:
        super().__init__(parent)
        self._glass = glass
        self.setAttribute(Qt.WA_StyledBackground, False)
        theme._manager.changed.connect(self.update)

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setBrush(qcolor(t.glass if self._glass else t.panel))
        p.setPen(QPen(qcolor(t.edge), 1))
        p.drawRoundedRect(rect, 17, 17)
        p.end()


def card_layout(card: Card, margins=(20, 16, 20, 16), spacing: int = 8) -> QVBoxLayout:
    layout = QVBoxLayout(card)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


class StatusPill(QWidget):
    """A dot and text. Meaning is always in the text, never only in the colour."""

    def __init__(self, text: str = "", active: bool = False) -> None:
        super().__init__()
        self._text, self._active = text, active
        theme._manager.changed.connect(self.update)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def set_state(self, text: str, active: bool) -> None:
        if (text, active) != (self._text, self._active):
            self._text, self._active = text, active
            self.updateGeometry()
            self.update()

    def text(self) -> str:
        return self._text

    def _font(self) -> QFont:
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        return f

    def sizeHint(self) -> QSize:
        from PyQt5.QtGui import QFontMetrics
        return QSize(QFontMetrics(self._font()).horizontalAdvance(self._text) + 36, 26)

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        base = qcolor(t.positive) if self._active else qcolor(t.muted)
        fill = QColor(base); fill.setAlpha(26 if self._active else 0)
        p.setBrush(fill if self._active else qcolor(t.tint))
        edge = QColor(base); edge.setAlpha(64) if self._active else None
        p.setPen(QPen(edge if self._active else qcolor(t.edge), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 13, 13)
        p.setPen(Qt.NoPen); p.setBrush(base)
        p.drawEllipse(QPointF(15, self.height() / 2), 3, 3)
        p.setFont(self._font()); p.setPen(base)
        p.drawText(QRectF(26, 0, self.width() - 30, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self._text)
        p.end()


class Logo(QWidget):
    def __init__(self, size: int = 40) -> None:
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.setBrush(QColor("#b7e094")); p.setPen(QPen(QColor(120, 153, 101, 100), 1))
        p.drawRoundedRect(QRectF(.5, .5, s - 1, s - 1), s * .3, s * .3)
        p.setPen(QPen(QColor("#263b24"), max(1.6, s * .055), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        k = s / 24.0 * .6
        ox, oy = s * .2, s * .2
        for path in ("M12 21C11 13 8 8 3 5c3 5 4 10 4 16", "M12 21c0-8 3-14 8-18-2 6-3 12-3 18", "M12 17c0-5-1-9-3-13"):
            p.drawPath(_svg_path(path, k, ox, oy))
        p.end()


def _svg_path(d: str, k: float, ox: float, oy: float) -> QPainterPath:
    """The few SVG path commands the export's icons use (M, C, c, Q, L, l, h, v, a rounded to lines)."""
    import re
    tokens = re.findall(r"[MmCcLlHhVvZz]|-?\d*\.?\d+", d)
    path, i, cur, cmd = QPainterPath(), 0, (0.0, 0.0), ""
    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])
    def pt(x, y): return QPointF(ox + x * k, oy + y * k)
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]; i += 1
            if cmd in "Zz":
                path.closeSubpath(); continue
        if cmd == "M": cur = (num(), num()); path.moveTo(pt(*cur)); cmd = "L"
        elif cmd == "m": cur = (cur[0] + num(), cur[1] + num()); path.moveTo(pt(*cur)); cmd = "l"
        elif cmd == "L": cur = (num(), num()); path.lineTo(pt(*cur))
        elif cmd == "l": cur = (cur[0] + num(), cur[1] + num()); path.lineTo(pt(*cur))
        elif cmd == "H": cur = (num(), cur[1]); path.lineTo(pt(*cur))
        elif cmd == "h": cur = (cur[0] + num(), cur[1]); path.lineTo(pt(*cur))
        elif cmd == "V": cur = (cur[0], num()); path.lineTo(pt(*cur))
        elif cmd == "v": cur = (cur[0], cur[1] + num()); path.lineTo(pt(*cur))
        elif cmd == "C":
            a, b, c = (num(), num()), (num(), num()), (num(), num()); path.cubicTo(pt(*a), pt(*b), pt(*c)); cur = c
        elif cmd == "c":
            a = (cur[0] + num(), cur[1] + num()); b = (cur[0] + num(), cur[1] + num()); c = (cur[0] + num(), cur[1] + num())
            path.cubicTo(pt(*a), pt(*b), pt(*c)); cur = c
        else:
            break
    return path


class Ring(QWidget):
    """The wellness score ring."""

    def __init__(self) -> None:
        super().__init__()
        self._value: Optional[float] = None
        self.setFixedSize(106, 106)
        theme._manager.changed.connect(self.update)

    def set_value(self, value: Optional[float]) -> None:
        if value != self._value:
            self._value = value
            self.update()

    @property
    def value(self) -> Optional[float]:
        return self._value

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(5, 5, self.width() - 10, self.height() - 10)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(qcolor(t.edge), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(rect)
        if self._value:
            p.setPen(QPen(qcolor(t.positive), 5, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rect, 90 * 16, -int(self._value / 100.0 * 360 * 16))
        p.setPen(qcolor(t.ink))
        f = QFont(self.font()); f.setPixelSize(33); f.setWeight(QFont.DemiBold); p.setFont(f)
        p.drawText(QRectF(0, 22, self.width(), 40), Qt.AlignCenter, "\u2014" if self._value is None else str(int(round(self._value))))
        f.setPixelSize(12); f.setWeight(QFont.Normal); p.setFont(f); p.setPen(qcolor(t.muted))
        p.drawText(QRectF(0, 62, self.width(), 18), Qt.AlignCenter, "/ 100")
        p.end()


class Bar(QWidget):
    """A thin progress bar (the export's `Progress`)."""

    def __init__(self) -> None:
        super().__init__()
        self._value = 0.0
        self.setFixedHeight(6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        theme._manager.changed.connect(self.update)

    def set_value(self, percent: float) -> None:
        percent = max(0.0, min(100.0, percent))
        if abs(percent - self._value) > 0.05:
            self._value = percent
            self.update()

    @property
    def value(self) -> float:
        return self._value

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(qcolor(t.edge)); p.drawRoundedRect(QRectF(self.rect()), 3, 3)
        p.setBrush(qcolor(t.positive))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self._value / 100.0, self.height()), 3, 3)
        p.end()


class Switch(QAbstractButton):
    """A macOS-style switch. It is a checkable button, so it has isChecked/setChecked/toggled like a checkbox."""

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(text)
        self.setFixedSize(46, 28)
        theme._manager.changed.connect(self.update)

    def sizeHint(self) -> QSize:
        return QSize(46, 28)

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setOpacity(1.0 if self.isEnabled() else .45)
        p.setPen(QPen(qcolor(t.edge), 1))
        p.setBrush(QColor("#71965e") if on else qcolor(t.tint))
        p.drawRoundedRect(QRectF(1.5, 2.5, 43, 23), 11.5, 11.5)
        p.setPen(Qt.NoPen); p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(33.5 if on else 12.5, 14), 9, 9)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush); p.setPen(QPen(qcolor(t.blue), 1.5))
            p.drawRoundedRect(QRectF(.5, .5, 45, 27), 13.5, 13.5)
        p.end()


class Metric(Card):
    """A tile with an icon chip, a caption, a value and a detail line."""

    def __init__(self, caption: str, tone: str = "positive") -> None:
        super().__init__()
        self._tone = tone
        layout = card_layout(self, (16, 14, 16, 14), 4)
        head = QHBoxLayout(); head.setSpacing(8)
        self._chip = QLabel(); self._chip.setFixedSize(10, 10)
        self._caption = label(caption, muted=True)
        head.addWidget(self._chip); head.addWidget(self._caption, 1)
        self.value = label("\u2014", big=True)
        self.detail = label("", muted=True)
        layout.addLayout(head); layout.addWidget(self.value); layout.addWidget(self.detail)
        theme._manager.changed.connect(self._tint)
        self._tint()

    def _tint(self) -> None:
        colour = getattr(theme.current(), self._tone)
        self._chip.setStyleSheet(f"background: {theme.css(colour)}; border-radius: 5px;")

    def set(self, value: str, detail: str) -> None:
        self.value.setText(value)
        self.detail.setText(detail)


class TrendChart(QWidget):
    """A line chart of recent values with a dashed grid (blink rate per minute)."""

    def __init__(self, height: int = 90) -> None:
        super().__init__()
        self._points: Sequence[Tuple[float, float]] = ()
        self._window_s = 1800.0
        self._empty = "No samples yet."
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(height)
        theme._manager.changed.connect(self.update)

    def set_points(self, points: Sequence[Tuple[float, float]], now: float, window_s: float = 1800.0, empty: str = "No samples yet.") -> None:
        """``points`` are (time, value) pairs on the same clock as ``now``."""
        self._points = [(t - now, v) for t, v in points if now - t <= window_s]
        self._window_s, self._empty = window_s, empty
        self.update()

    @property
    def point_count(self) -> int:
        return len(self._points)

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, bottom = 28, 16
        area = QRectF(left, 4, self.width() - left - 2, self.height() - bottom - 6)
        lo, hi = 0.0, 24.0
        pen = QPen(qcolor(t.muted), 1, Qt.DashLine); pen.setColor(QColor(qcolor(t.muted).red(), qcolor(t.muted).green(), qcolor(t.muted).blue(), 50))
        f = QFont(self.font()); f.setPixelSize(10); p.setFont(f)
        for v in (24, 16, 8):
            y = area.bottom() - (v - lo) / (hi - lo) * area.height()
            p.setPen(pen); p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(qcolor(t.muted)); p.drawText(QRectF(0, y - 7, left - 4, 14), Qt.AlignRight | Qt.AlignVCenter, str(v))
        for i, name in enumerate(("-30m", "-20m", "-10m", "Now")):
            x = area.left() + area.width() * i / 3.0
            align = Qt.AlignLeft if i == 0 else Qt.AlignRight if i == 3 else Qt.AlignHCenter
            box = QRectF(x - (0 if i == 0 else 40 if i == 3 else 20) , self.height() - bottom + 2, 40, bottom)
            p.setPen(qcolor(t.muted)); p.drawText(box, align | Qt.AlignTop, name)
        if len(self._points) < 2:
            p.setPen(qcolor(t.muted)); p.drawText(area, Qt.AlignCenter, self._empty)
            p.end(); return
        path = QPainterPath()
        for n, (dt, v) in enumerate(self._points):
            x = area.right() + dt / self._window_s * area.width()
            y = area.bottom() - (max(lo, min(hi, v)) - lo) / (hi - lo) * area.height()
            path.moveTo(x, y) if n == 0 else path.lineTo(x, y)
        fill = QPainterPath(path)
        fill.lineTo(QPointF(area.right(), area.bottom())); fill.lineTo(QPointF(area.right() + self._points[0][0] / self._window_s * area.width(), area.bottom())); fill.closeSubpath()
        c = qcolor(t.positive); c.setAlpha(45); p.setPen(Qt.NoPen); p.setBrush(c); p.drawPath(fill)
        p.setBrush(Qt.NoBrush); p.setPen(QPen(qcolor(t.positive), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.drawPath(path)
        p.end()


class PostureComparison(QWidget):
    """Slouching and upright stick figures side by side, drawn in the theme's colours."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(150)
        theme._manager.changed.connect(self.update)

    def paintEvent(self, _event) -> None:
        from ui.posture_alert_window import PostureFigures
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        half = self.width() / 2.0
        for n, slouched in enumerate((False, True)):
            box = QRectF(n * half + 6, 0, half - 12, self.height())
            p.setBrush(qcolor(t.panel)); p.setPen(QPen(qcolor(t.edge), 1))
            p.drawRoundedRect(box.adjusted(.5, .5, -.5, -.5), 17, 17)
            colour = qcolor(t.caution if slouched else t.positive)
            scale = min(box.width(), box.height() - 28) / 100.0
            ox = box.x() + (box.width() - 100 * scale) / 2.0
            pts = PostureFigures.figure_points(slouched)
            at = lambda q: QPointF(ox + q.x() * scale, box.y() + 4 + q.y() * scale)
            p.setPen(QPen(qcolor(t.muted), max(2.0, 2.2 * scale), Qt.SolidLine, Qt.RoundCap)); p.setOpacity(.5)
            p.drawLine(at(QPointF(24, 72)), at(QPointF(54, 72))); p.drawLine(at(QPointF(24, 72)), at(QPointF(24, 44)))
            p.drawLine(at(QPointF(72, 62)), at(QPointF(96, 62))); p.setOpacity(1.0)
            p.setPen(QPen(colour, max(3.0, 3.4 * scale), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush)
            back = QPainterPath(at(pts["hip"])); back.quadTo(at(pts["back_control"]), at(pts["shoulder"])); p.drawPath(back)
            for a, b in (("shoulder", "elbow"), ("elbow", "hand"), ("hip", "knee"), ("knee", "foot"), ("shoulder", "head")):
                p.drawLine(at(pts[a]), at(pts[b]))
            p.setBrush(qcolor(t.panel)); p.drawEllipse(at(pts["head"]), 9.5 * scale, 9.5 * scale)
            p.setPen(qcolor(t.ink)); f = QFont(self.font()); f.setPixelSize(12); f.setWeight(QFont.DemiBold); p.setFont(f)
            p.drawText(QRectF(box.x(), box.bottom() - 26, box.width(), 22), Qt.AlignCenter, "Leaning forward" if slouched else "Upright")
        p.end()


class Row(QFrame):
    """A settings row: a title and optional detail on the left, a control on the right."""

    def __init__(self, title: str, detail: str = "", control: Optional[QWidget] = None) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        text = QVBoxLayout(); text.setSpacing(2)
        self.title = label(title, **{"h2": True}); self.title.setStyleSheet("font-size: 13px;")
        self.detail = label(detail, muted=True)
        text.addWidget(self.title); text.addWidget(self.detail)
        if not detail:
            # Hide only once it has a parent: showing a parentless widget opens it as its own window.
            self.detail.hide()
        layout.addLayout(text, 1)
        if control is not None:
            layout.addWidget(control, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.control = control
        theme._manager.changed.connect(self.update)

    def set_detail(self, text: str) -> None:
        self.detail.setText(text)
        self.detail.setVisible(bool(text))

    def paintEvent(self, _event) -> None:
        if self.property("last"):
            return
        p = QPainter(self)
        p.setPen(qcolor(theme.current().edge))
        p.drawLine(16, self.height() - 1, self.width() - 16, self.height() - 1)
        p.end()


def section(title: str, rows: Sequence[QWidget]) -> Card:
    """A card with a heading and rows."""
    card = Card()
    layout = card_layout(card, (0, 14, 0, 6), 0)
    heading = label(title, **{"h2": True}); heading.setContentsMargins(16, 0, 16, 6)
    layout.addWidget(heading)
    for row in rows:
        layout.addWidget(row)
    if rows:
        rows[-1].setProperty("last", True)     # No divider under the last row.
    return card

"""The full-screen posture reminder: a dimmed desktop, a centred card and a stick-figure picture.

Two kinds of window are used, so the reminder never traps you:
  * a dim layer per screen: translucent, click-through and never focused. Clicks go to the
    windows underneath, and the keyboard stays with your work;
  * one card in the middle with the message, the picture and the Dismiss and Snooze buttons.
    It appears without taking keyboard focus, like the break reminder.

On this desktop (GNOME on Wayland, Qt through XWayland) the window manager keeps managed windows
inside the work area, so the dim covers the screen minus the top bar. The desktop cannot be blurred
(no blur protocol is available), so the dim is a plain translucent layer. Without the dim layer
(native Wayland, where windows cannot be positioned or kept on top) only the card is shown.
This window only displays state. PostureAlertController decides when to show it.
"""
from typing import List

from PyQt5.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

import config
from ui.wellness_panel import reserve_lines

_CARD_WIDTH_PX = 640
_STYLE = """
QLabel#title { font-size: 22pt; font-weight: bold; color: #1f4d17; }
QLabel#body { font-size: 12pt; color: #2d4a28; }
QLabel#brand { font-size: 8pt; color: #4a6b44; }
QPushButton { padding: 9px 20px; border: 1px solid #7a9a72; background: #ffffff; border-radius: 6px; }
QPushButton:hover { background: #eaf3e6; }
QPushButton#primary { background: #3f8f2f; color: #ffffff; font-weight: bold; border: 1px solid #2d6b20; }
QPushButton#primary:hover { background: #357a27; }
"""
_TITLE = "Time to fix your posture"
_BODY = "Sit upright, relax your shoulders and reposition yourself comfortably."
_GREEN = QColor("#3f8f2f")
_AMBER = QColor("#c2761b")


def platform_supports_dim() -> bool:
    """A dim layer needs positionable, always-on-top windows: X11/XWayland or the test platforms."""
    return QGuiApplication.platformName() != "wayland"


class DimLayer(QWidget):
    """A translucent, click-through layer over one screen."""

    def __init__(self, alpha: int) -> None:
        super().__init__(None)
        self.setObjectName("postureAlertDim")
        self.setWindowTitle("TouchGrass posture dim")
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        # Without this Qt would paint an opaque background first, which hides the desktop.
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._alpha = int(max(0, min(255, alpha)))

    @property
    def alpha(self) -> int:
        return self._alpha

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(8, 20, 8, self._alpha))
        painter.end()


class PostureFigures(QWidget):
    """Two seated stick figures in profile: slouching on the left, upright on the right."""

    def __init__(self) -> None:
        super().__init__()
        self._bad, self._good = _AMBER, _GREEN
        self._chair = QColor("#9fb597")
        self._face_fill = QColor("#ffffff")
        self._caption_text = None
        self.setMinimumHeight(230)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_colours(self, bad: str, good: str, chair: str, face: str) -> None:
        self._bad, self._good, self._chair, self._face_fill = QColor(bad), QColor(good), QColor(chair), QColor(face)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        half = self.width() / 2.0
        self._panel(painter, QRectF(0, 0, half, self.height()), slouched=True, caption="Slouching")
        self._panel(painter, QRectF(half, 0, half, self.height()), slouched=False, caption="Upright")
        painter.end()

    @staticmethod
    def figure_points(slouched: bool) -> dict:
        """Joint positions in a 100 x 100 box, seen from the side. Public so tests can check them."""
        hip = QPointF(38, 70)
        if slouched:
            shoulder = QPointF(54, 44)    # Back rounded, shoulders rolled forward.
            head = QPointF(66, 36)        # Head pushed forward and dropped.
            back_control = QPointF(38, 52)
        else:
            shoulder = QPointF(38, 34)
            head = QPointF(38, 20)
            back_control = QPointF(38, 52)
        return {
            "hip": hip, "shoulder": shoulder, "head": head, "back_control": back_control,
            "knee": QPointF(66, 70), "foot": QPointF(66, 96),
            "elbow": QPointF(max(shoulder.x() + 8, 52), 60), "hand": QPointF(78, 62),
        }

    def _panel(self, painter: QPainter, rect: QRectF, slouched: bool, caption: str) -> None:
        colour = self._bad if slouched else self._good
        caption_h = 26.0
        scale = min(rect.width(), rect.height() - caption_h) / 100.0
        origin = QPointF(rect.x() + (rect.width() - 100 * scale) / 2.0, rect.y())

        def at(p: QPointF) -> QPointF:
            return QPointF(origin.x() + p.x() * scale, origin.y() + p.y() * scale)

        pts = self.figure_points(slouched)
        thin = QPen(self._chair, max(2.0, 2.2 * scale), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(thin)  # Chair and desk.
        painter.drawLine(at(QPointF(24, 72)), at(QPointF(54, 72)))
        painter.drawLine(at(QPointF(24, 72)), at(QPointF(24, 44)))
        painter.drawLine(at(QPointF(30, 72)), at(QPointF(30, 98)))
        painter.drawLine(at(QPointF(72, 62)), at(QPointF(96, 62)))
        painter.drawLine(at(QPointF(88, 62)), at(QPointF(88, 98)))
        painter.setPen(QPen(colour, max(3.0, 3.6 * scale), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        back = QPainterPath(at(pts["hip"]))
        back.quadTo(at(pts["back_control"]), at(pts["shoulder"]))
        painter.drawPath(back)
        painter.drawLine(at(pts["shoulder"]), at(pts["elbow"]))
        painter.drawLine(at(pts["elbow"]), at(pts["hand"]))
        painter.drawLine(at(pts["hip"]), at(pts["knee"]))
        painter.drawLine(at(pts["knee"]), at(pts["foot"]))
        painter.drawLine(at(pts["shoulder"]), at(pts["head"]))  # Neck (the head is drawn over its end).
        painter.setBrush(self._face_fill)
        radius = 9.5 * scale
        centre = at(pts["head"])
        painter.drawEllipse(centre, radius, radius)
        # A small friendly face: eyes and a smile (slouching looks down and a little tired).
        painter.setPen(QPen(colour, max(1.5, 1.6 * scale), Qt.SolidLine, Qt.RoundCap))
        eye_y = centre.y() - radius * 0.2
        for dx in (-0.3, 0.35):
            painter.drawPoint(QPointF(centre.x() + dx * radius, eye_y))
        mouth = QPainterPath(QPointF(centre.x() - 0.35 * radius, centre.y() + 0.35 * radius))
        sag = -0.15 if slouched else 0.35
        mouth.quadTo(QPointF(centre.x(), centre.y() + (0.35 + sag) * radius * 1.4), QPointF(centre.x() + 0.4 * radius, centre.y() + 0.3 * radius))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(mouth)
        # Caption with a mark: text carries the meaning, colour is only extra.
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(max(10.0, font.pointSizeF()))
        painter.setFont(font)
        painter.setPen(colour)
        painter.drawText(QRectF(rect.x(), rect.bottom() - caption_h, rect.width(), caption_h), Qt.AlignCenter, caption)


class AlertCard(QWidget):
    dismiss_clicked = pyqtSignal()
    snooze_clicked = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setObjectName("alertCard")
        self.setWindowTitle("TouchGrass posture reminder")
        # WindowDoesNotAcceptFocus: the buttons still take mouse clicks, but the window manager never
        # gives the card keyboard focus, so a keystroke meant for your work is not swallowed.
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        # Transparent outside the rounded card (painted in paintEvent), so no square corners show.
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(_STYLE)
        self.setFixedWidth(_CARD_WIDTH_PX)
        brand = QLabel("TouchGrass")
        brand.setObjectName("brand")
        self.title_label = QLabel(_TITLE)
        self.title_label.setObjectName("title")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.figures = PostureFigures()
        self.body_label = QLabel(_BODY)
        self.body_label.setObjectName("body")
        self.body_label.setWordWrap(True)
        self.body_label.setAlignment(Qt.AlignCenter)
        reserve_lines(self.body_label, 2)
        self.dismiss_button = QPushButton("Dismiss")
        self.dismiss_button.setObjectName("primary")
        self.dismiss_button.clicked.connect(self.dismiss_clicked)
        self.snooze_button = QPushButton("Snooze")
        self.snooze_button.clicked.connect(self.snooze_clicked)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.dismiss_button)
        buttons.addWidget(self.snooze_button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 16, 28, 24)
        layout.setSpacing(12)
        layout.addWidget(brand)
        layout.addWidget(self.title_label)
        layout.addWidget(self.figures)
        layout.addWidget(self.body_label)
        layout.addLayout(buttons)

    def set_palette_tokens(self, t) -> None:
        """Use the glass theme's colours (dark or light). Without it the original light-green card is used."""
        from ui.glass.theme import css, qcolor
        self._tokens = (qcolor(t.glass), qcolor(t.edge))
        self.setStyleSheet(f"""
QLabel {{ background: transparent; color: {t.ink}; }}
QLabel#title {{ font-size: 22pt; font-weight: 600; color: {t.ink}; }}
QLabel#body {{ font-size: 12pt; color: {t.muted}; }}
QLabel#brand {{ font-size: 8pt; color: {t.muted}; }}
QPushButton {{ padding: 9px 20px; border: 1px solid {css(t.edge)}; background: {css(t.tint)}; border-radius: 11px; color: {t.ink}; }}
QPushButton:hover {{ background: {css(t.hover)}; }}
QPushButton#primary {{ background: {t.primary}; color: {t.primary_ink}; font-weight: 600; border: none; }}
QPushButton#primary:hover {{ background: {t.primary_hover}; }}""")
        self.figures.set_colours(t.caution, t.positive, t.muted, t.panel)
        self.update()

    def paintEvent(self, _event) -> None:
        fill, edge = getattr(self, "_tokens", (QColor("#f6faf4"), QColor("#4c9a3c")))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(edge, 2 if not hasattr(self, "_tokens") else 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14 if not hasattr(self, "_tokens") else 22, 14 if not hasattr(self, "_tokens") else 22)
        painter.end()

    def set_snooze_text(self, minutes: float) -> None:
        text = f"{int(round(minutes * 60))} s" if minutes < 1.0 else f"{minutes:g} min"
        self.snooze_button.setText(f"Snooze ({text})")

    def closeEvent(self, event) -> None:
        """Closing (Alt+F4) means Dismiss; the controller then hides the card."""
        self.dismiss_clicked.emit()
        event.ignore()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.dismiss_clicked.emit()
            return
        super().keyPressEvent(event)


class PostureAlertWindow(QObject):
    """Owner of the dim layers and the card. One instance exists, so alerts cannot be duplicated."""

    dismiss_clicked = pyqtSignal()
    snooze_clicked = pyqtSignal()

    def __init__(self, dim: bool = None) -> None:
        super().__init__(None)
        self._dim_enabled = platform_supports_dim() if dim is None else dim
        self._layers: List[DimLayer] = []
        self._shown = False
        self.card = AlertCard()
        self.card.dismiss_clicked.connect(self.dismiss_clicked)
        self.card.snooze_clicked.connect(self.snooze_clicked)

    @property
    def is_shown(self) -> bool:
        return self._shown

    @property
    def dim_layers(self) -> List[DimLayer]:
        return list(self._layers)

    @property
    def has_dim(self) -> bool:
        return self._dim_enabled

    def set_snooze_minutes(self, minutes: float) -> None:
        self.card.set_snooze_text(minutes)

    def present(self) -> None:
        """Show the dim layers, then the card above them, without taking keyboard focus."""
        if self._shown:
            return
        self._shown = True
        if self._dim_enabled:
            for screen in QGuiApplication.screens():
                layer = DimLayer(config.POSTURE_ALERT_DIM_ALPHA)
                layer.setGeometry(screen.geometry())
                layer.show()
                self._layers.append(layer)
        self.card.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.card.move(area.center().x() - self.card.width() // 2, area.center().y() - self.card.height() // 2)
        self.card.show()
        from system import services
        for layer in self._layers:
            services().prepare_reminder_window(layer)
        services().prepare_reminder_window(self.card)
        self._raise_all()
        # A window mapped while another has focus is placed just above that window, which can be below
        # the always-on-top grass overlay. Raising again once mapped puts the alert on top, with no focus change.
        QTimer.singleShot(config.POSTURE_ALERT_RAISE_MS, self._raise_all)

    def _raise_all(self) -> None:
        if not self._shown:
            return
        for layer in self._layers:
            layer.raise_()
        self.card.raise_()

    def dismiss_window(self) -> None:
        """Hide everything. Safe to call when nothing is shown."""
        self._shown = False
        for layer in self._layers:
            layer.hide()
            layer.deleteLater()
        self._layers = []
        self.card.hide()

    def shutdown(self) -> None:
        self.dismiss_window()
        self.card.deleteLater()

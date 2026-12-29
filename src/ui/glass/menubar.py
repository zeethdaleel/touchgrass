"""Menu bar interface: a status icon with a popover showing the score and the main controls.

On macOS the system tray icon is the menu bar extra. On a Linux desktop without a tray (GNOME without
an AppIndicator extension) no icon is created, ``available`` is False and the window behaves as usual.
The popover itself works without a tray, so it can be tested.
"""
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QIcon, QPainter, QPixmap
from PyQt5.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QVBoxLayout, QWidget

from ui.glass import icons, theme
from ui.glass.theme import qcolor
from ui.glass.widgets import Logo, button, format_span, label, prop
from system import services


class Popover(QWidget):
    def __init__(self, window) -> None:
        super().__init__(None)
        self._window = window
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(300)
        lay = QVBoxLayout(self); lay.setContentsMargins(16, 14, 16, 12); lay.setSpacing(6)
        head = QWidget(); from PyQt5.QtWidgets import QHBoxLayout
        hl = QHBoxLayout(head); hl.setContentsMargins(0, 0, 0, 0); hl.addWidget(Logo(36))
        col = QVBoxLayout(); col.setSpacing(0); col.addWidget(label("TouchGrass", **{"h2": True})); self.status = label("", muted=True); col.addWidget(self.status)
        hl.addLayout(col, 1); lay.addWidget(head)
        self.rows = {}
        for key in ("Wellness score", "Session duration", "Blink rate", "Next break"):
            row = QWidget(); rl = QHBoxLayout(row); rl.setContentsMargins(0, 3, 0, 3)
            value = label(""); value.setAlignment(Qt.AlignRight)
            rl.addWidget(label(key, muted=True), 1); rl.addWidget(value); lay.addWidget(row); self.rows[key] = value
        self.toggle = button("Pause monitoring"); self.toggle.clicked.connect(self._toggle)
        self.open = button("Open TouchGrass", link=True); self.open.clicked.connect(self._open)
        lay.addWidget(self.toggle); lay.addWidget(self.open)
        theme._manager.changed.connect(self.update)

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(qcolor(t.glass)); p.setPen(qcolor(t.edge))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 16, 16)
        p.end()

    def refresh(self) -> None:
        w = self._window
        text, _ = w._status_pill()
        self.status.setText(text)
        score = w._feed.score
        s = w._feed.snapshot
        self.rows["Wellness score"].setText("\u2014" if score is None else f"{score:.0f} / 100")
        self.rows["Session duration"].setText(format_span(s.session_elapsed_s) if s else "\u2014")
        rate = w._feed.blink_rate
        self.rows["Blink rate"].setText("\u2014" if rate is None else f"{rate:.1f} / min")
        left, _ = w.next_break_info()
        from ui.glass.widgets import format_clock
        self.rows["Next break"].setText("\u2014" if left is None else format_clock(left))
        self.toggle.setText("Pause monitoring" if w._is_monitoring else "Start monitoring")

    def _toggle(self) -> None:
        self._window._toggle_monitoring()
        self.refresh()

    def _open(self) -> None:
        self.hide()
        w = self._window
        w.showNormal(); w.raise_(); w.activateWindow()


class MenuBar:
    def __init__(self, window) -> None:
        self._window = window
        self.popover = Popover(window)
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self._icon(), window)
            self.tray.setToolTip("TouchGrass")
            menu = QMenu()
            menu.addAction("Open TouchGrass", self.popover._open)
            menu.addAction("Quit TouchGrass", window.quit_application)
            self._menu = menu
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self._activated)
            self.tray.show()
        self.refresh()

    @property
    def available(self) -> bool:
        return self.tray is not None and self.tray.isVisible()

    def _icon(self) -> QIcon:
        return icons.icon("grass", "#000000" if services().is_macos else theme.current().positive, 22)

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_popover()

    def show_popover(self) -> None:
        self.refresh()
        self.popover.adjustSize()
        geo = self.tray.geometry() if self.tray else None
        screen = QApplication.primaryScreen().availableGeometry()
        x = (geo.center().x() - self.popover.width() // 2) if geo and not geo.isEmpty() else screen.right() - self.popover.width() - 12
        y = (geo.bottom() + 6) if geo and not geo.isEmpty() and geo.top() < screen.height() // 2 else screen.top() + 8
        x = max(screen.left() + 8, min(x, screen.right() - self.popover.width() - 8))
        self.popover.move(QPoint(x, y))
        services().prepare_reminder_window(self.popover)
        self.popover.show(); self.popover.raise_()

    def refresh(self) -> None:
        if self.popover.isVisible():
            self.popover.refresh()

    def shutdown(self) -> None:
        self.popover.hide()
        if self.tray is not None:
            self.tray.hide()

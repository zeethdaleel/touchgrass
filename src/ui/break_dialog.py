"""The break reminder window: reminder, countdown and completion message in one window.

This is a normal interactive top-level window. It is deliberately not part of the grass
overlay, which must stay click-through. It stays above other windows, appears without taking
keyboard focus (so a keystroke meant for your work is not swallowed), and is persistent: it
stays until you choose an action. It only displays state. BreakController decides what to show.
"""

import math
from typing import Optional

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from ui.wellness_panel import reserve_lines

_WIDTH_PX = 420
_RAISE_AFTER_MAP_MS = 150   # Wait for the window manager to map the window before raising it.

_STYLE = """
QWidget#breakWindow { background: #f6faf4; border: 2px solid #4c9a3c; }
QLabel#title { font-size: 19pt; font-weight: bold; color: #1f4d17; }
QLabel#countdown { font-size: 38pt; font-weight: bold; color: #1f4d17; }
QLabel#brand { font-size: 8pt; color: #4a6b44; }
QLabel#demoBanner { font-weight: bold; padding: 3px; border: 2px solid #b36b00; background: #fff4e0; }
QPushButton { padding: 8px 16px; border: 1px solid #7a9a72; background: #ffffff; }
QPushButton:hover { background: #eaf3e6; }
QPushButton#primary { background: #3f8f2f; color: #ffffff; font-weight: bold; border: 1px solid #2d6b20; }
QPushButton#primary:hover { background: #357a27; }
QProgressBar { border: 1px solid #7a9a72; background: #ffffff; height: 12px; text-align: center; }
QProgressBar::chunk { background: #4c9a3c; }
"""


def format_countdown(seconds: float) -> str:
    """MM:SS, rounding up so the display never reads 00:00 while time is left."""
    total = max(0, int(math.ceil(seconds - 1e-9)))
    return f"{total // 60:02d}:{total % 60:02d}"


def format_span(minutes: float) -> str:
    """'5 min' or '15 s' for a duration given in minutes."""
    if minutes < 1.0:
        return f"{int(round(minutes * 60))} s"
    return f"{minutes:g} min"


class BreakDialog(QWidget):
    start_break_clicked = pyqtSignal()
    snooze_clicked = pyqtSignal()
    end_early_clicked = pyqtSignal()
    done_clicked = pyqtSignal()

    MODE_NONE = "none"
    MODE_REMINDER = "reminder"
    MODE_BREAK = "break"
    MODE_COMPLETE = "complete"

    def __init__(self) -> None:
        super().__init__(None)
        self.setObjectName("breakWindow")
        self.setWindowTitle("TouchGrass break")
        # Above other windows and out of the taskbar, with no title bar: the buttons are the controls.
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_StyledBackground, True)  # Needed for the frame drawn by the stylesheet.
        self.setStyleSheet(_STYLE)
        # At least the designed width, wider when the buttons need it (wide system fonts or large text).
        self.setMinimumWidth(_WIDTH_PX)
        self.setMaximumWidth(_WIDTH_PX * 2)
        self._mode = self.MODE_NONE

        brand = QLabel("TouchGrass")
        brand.setObjectName("brand")
        self._demo_banner = QLabel()
        self._demo_banner.setObjectName("demoBanner")
        reserve_lines(self._demo_banner, 2, extra=10)
        self._demo_banner.hide()

        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_reminder_page())
        self._pages.addWidget(self._build_break_page())
        self._pages.addWidget(self._build_complete_page())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 20)
        layout.setSpacing(10)
        layout.addWidget(brand)
        layout.addWidget(self._demo_banner)
        layout.addWidget(self._pages)

        self._autohide = QTimer(self)
        self._autohide.setSingleShot(True)
        self._autohide.timeout.connect(self._on_autohide)

    # --- Pages ---------------------------------------------------------------
    def _title(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("title")
        return label

    def _build_reminder_page(self) -> QWidget:
        page = QWidget()
        self._reminder_title = self._title("Time for a break")
        self._reminder_body = QLabel()
        reserve_lines(self._reminder_body, 4)
        self.start_button = QPushButton("Start Break")
        self.start_button.setObjectName("primary")
        self.start_button.setDefault(True)
        self.start_button.clicked.connect(self.start_break_clicked)
        self.snooze_button = QPushButton("Remind Me Later")
        self.snooze_button.clicked.connect(self.snooze_clicked)
        buttons = QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.snooze_button)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._reminder_title)
        layout.addWidget(self._reminder_body)
        layout.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _build_break_page(self) -> QWidget:
        page = QWidget()
        self._break_title = self._title("Break in progress")
        self._countdown = QLabel("00:00")
        self._countdown.setObjectName("countdown")
        self._countdown.setAlignment(Qt.AlignCenter)
        self._progress = QProgressBar()
        self._progress.setRange(0, 1000)
        self._progress.setTextVisible(False)
        self._break_body = QLabel(
            "Look at something far away and rest your eyes. Wellness monitoring is paused until the break ends."
        )
        reserve_lines(self._break_body, 3)
        self.end_early_button = QPushButton("End Break Early")
        self.end_early_button.clicked.connect(self.end_early_clicked)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._break_title)
        layout.addWidget(self._countdown)
        layout.addWidget(self._progress)
        layout.addWidget(self._break_body)
        layout.addStretch(1)
        layout.addWidget(self.end_early_button)
        return page

    def _build_complete_page(self) -> QWidget:
        page = QWidget()
        self._complete_title = self._title("Break complete")
        self._complete_body = QLabel()
        reserve_lines(self._complete_body, 4)
        self.done_button = QPushButton("Back to Work")
        self.done_button.setObjectName("primary")
        self.done_button.setDefault(True)
        self.done_button.clicked.connect(self.done_clicked)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._complete_title)
        layout.addWidget(self._complete_body)
        layout.addStretch(1)
        layout.addWidget(self.done_button)
        return page

    # --- State shown ---------------------------------------------------------
    @property
    def mode(self) -> str:
        return self._mode

    @property
    def countdown_text(self) -> str:
        return self._countdown.text()

    def set_demo(self, enabled: bool, scale: float = 1.0) -> None:
        """Mark the window as running on simulated, accelerated time."""
        if enabled:
            self._demo_banner.setText(f"DEMO MODE: timers run {scale:g}x faster (simulated time).")
        self._demo_banner.setVisible(enabled)

    def show_reminder(self, work_min: int, break_min: float, snooze_min: float) -> None:
        self._reminder_body.setText(
            f"You have been working for {format_span(work_min)}. Look away from the screen, "
            f"stretch, and rest your eyes for {format_span(break_min)}."
        )
        self.snooze_button.setText(f"Remind Me Later ({format_span(snooze_min)})")
        self._set_mode(self.MODE_REMINDER, self._pages.widget(0))

    def show_break(self, planned_s: float, remaining_s: float) -> None:
        self.update_countdown(remaining_s, planned_s)
        self._set_mode(self.MODE_BREAK, self._pages.widget(1))

    def update_countdown(self, remaining_s: float, planned_s: float) -> None:
        self._countdown.setText(format_countdown(remaining_s))
        done = 1.0 - (remaining_s / planned_s if planned_s > 0 else 0.0)
        self._progress.setValue(int(max(0.0, min(1.0, done)) * 1000))

    def show_completion(self, completed: bool, credit: float) -> None:
        if completed:
            self._complete_title.setText("Break complete")
            self._complete_body.setText(
                "Welcome back. Wellness monitoring has resumed, and your session time has been reset."
            )
        else:
            self._complete_title.setText("Break ended early")
            self._complete_body.setText(
                f"{credit * 100:.0f}% of the break counted toward your session. "
                "Wellness monitoring has resumed."
            )
        self._set_mode(self.MODE_COMPLETE, self._pages.widget(2))
        self._autohide.start(int(config.BREAK_COMPLETION_AUTOHIDE_S * 1000))

    def hide_dialog(self) -> None:
        self._autohide.stop()
        self._mode = self.MODE_NONE
        self.hide()

    def _set_mode(self, mode: str, page: QWidget) -> None:
        self._mode = mode
        if mode != self.MODE_COMPLETE:
            self._autohide.stop()
        self._pages.setCurrentWidget(page)

    # --- Showing -------------------------------------------------------------
    def _fit_and_place(self) -> None:
        """Size the window to its contents (at least the designed width) and put it in the top-right corner."""
        self.adjustSize()
        layout = self.layout()
        layout.activate()
        needed = max(layout.totalMinimumSize().width(), layout.totalSizeHint().width())
        if self.width() < needed:
            self.resize(min(needed, self.maximumWidth()), self.height())
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            margin = config.BREAK_WINDOW_MARGIN_PX
            self.move(area.right() - self.width() - margin + 1, area.top() + margin)

    def present(self) -> None:
        """Show the window in the top-right corner, above other windows, without taking focus."""
        self._fit_and_place()
        if not self.isVisible():
            self.show()
            # Before its first show Qt leaves the page's widgets out of the size, so a wide font could clip
            # the buttons. Fit again now, in the same event-loop pass, before anything is drawn.
            self._fit_and_place()
        from system import services
        services().prepare_reminder_window(self)
        self.raise_()
        # The window manager places a window that is mapped while another has focus just above that
        # window, which can be below other always-on-top windows (the grass overlay). Raising again
        # once it is mapped puts the reminder on top. This does not change which window has focus.
        QTimer.singleShot(_RAISE_AFTER_MAP_MS, self.raise_if_visible)

    def raise_if_visible(self) -> None:
        """Bring a visible reminder above other always-on-top windows, without taking focus."""
        if self.isVisible() and self._mode != self.MODE_NONE:
            self.raise_()

    def _on_autohide(self) -> None:
        if self._mode == self.MODE_COMPLETE:
            self.hide_dialog()

    # --- Closing and keys ----------------------------------------------------
    def closeEvent(self, event) -> None:
        """Closing (for example Alt+F4) is a choice, never a way to lose the reminder or the timer."""
        if self._mode == self.MODE_REMINDER:
            self.snooze_clicked.emit()
            event.ignore()
        elif self._mode == self.MODE_COMPLETE:
            self.done_clicked.emit()
            event.ignore()
        elif self._mode == self.MODE_BREAK:
            event.ignore()  # A running break is ended only with the button.
        else:
            event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape and self._mode in (self.MODE_REMINDER, self.MODE_COMPLETE):
            self.close()
            return
        super().keyPressEvent(event)

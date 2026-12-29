"""Posture panel: status, calibration status and controls, and a simple deviation indicator.

It only displays what it is given and emits the user's choices. Calibration itself runs in the
camera worker. States are always written out in words, never shown by colour alone. The panel
keeps the same height whether or not a calibration is running, so the window does not jump.
"""

from typing import Optional

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from posture.calibration import CalibrationResult
from posture.features import PostureBaseline
from posture.status import PostureStatus
from posture.tracker import PostureState
from ui.wellness_panel import reserve_lines

_UNAVAILABLE = "\u2014"
INSTRUCTION = (
    "Sit naturally in your usual upright position, with your head and both shoulders in view. "
    f"Hold still for about {config.POSTURE_CALIBRATION_S:g} seconds."
)
NOTE = (
    "Approximate head and shoulder alignment compared with your own calibrated position. "
    "Not a spinal or medical assessment. The calibration is stored only on this computer."
)


def baseline_text(baseline: Optional[PostureBaseline]) -> str:
    if baseline is None:
        return "Not calibrated: posture is not counted yet."
    when = baseline.created.replace("T", " ")[:16] if baseline.created else "earlier"
    return f"Calibrated {when} ({baseline.samples} frames)."


class PosturePanel(QGroupBox):
    calibrate_requested = pyqtSignal()
    cancel_requested = pyqtSignal()
    clear_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__("Posture (approximate)", parent)
        self._monitoring = False
        self._calibrating = False
        self._baseline: Optional[PostureBaseline] = None

        self.status_label = QLabel()
        font = self.status_label.font()
        font.setBold(True)
        self.status_label.setFont(font)
        reserve_lines(self.status_label, 2)

        # The deviation row and the calibration progress share one slot.
        self.deviation_label = QLabel()
        self.deviation_bar = QProgressBar()
        self.deviation_bar.setRange(0, 100)
        self.deviation_bar.setTextVisible(False)
        self.deviation_bar.setFixedHeight(10)
        deviation_page = QWidget()
        deviation_row = QHBoxLayout(deviation_page)
        deviation_row.setContentsMargins(0, 0, 0, 0)
        deviation_row.addWidget(self.deviation_label, 1)
        deviation_row.addWidget(self.deviation_bar, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self._slot = QStackedWidget()
        self._slot.addWidget(deviation_page)
        self._slot.addWidget(self.progress)
        self._slot.setFixedHeight(max(deviation_page.sizeHint().height(), self.progress.sizeHint().height()))

        self.calibration_label = QLabel()
        # Instructions while calibrating, the result afterwards.
        self.message_label = QLabel()
        reserve_lines(self.message_label, 3)

        self.calibrate_button = QPushButton("Calibrate Posture")
        self.calibrate_button.clicked.connect(self.calibrate_requested)
        self.cancel_button = QPushButton("Cancel Calibration")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.clear_button = QPushButton("Clear Calibration")
        self.clear_button.clicked.connect(self.clear_requested)
        buttons = QHBoxLayout()
        buttons.addWidget(self.calibrate_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.clear_button)

        self.note_label = QLabel(NOTE)
        small = self.note_label.font()
        small.setPointSize(max(7, small.pointSize() - 1))
        self.note_label.setFont(small)
        reserve_lines(self.note_label, 2)

        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.addWidget(self.status_label)
        layout.addWidget(self._slot)
        layout.addWidget(self.calibration_label)
        layout.addWidget(self.message_label)
        layout.addLayout(buttons)
        layout.addWidget(self.note_label)

        self.set_baseline(None)
        self.set_monitoring(False)

    # --- Inputs --------------------------------------------------------------
    @property
    def instruction_label(self) -> QLabel:
        """The label that shows the calibration instruction (shared with results)."""
        return self.message_label

    def set_baseline(self, baseline: Optional[PostureBaseline]) -> None:
        self._baseline = baseline
        self.calibration_label.setText(baseline_text(baseline))
        self._update_controls()

    def set_monitoring(self, monitoring: bool) -> None:
        self._monitoring = monitoring
        if not monitoring:
            if self._calibrating:
                self.message_label.setText("")
            self._calibrating = False
            self.status_label.setText("Posture: not monitoring")
            self._show_deviation(None)
        self._update_controls()

    def show_status(self, status: PostureStatus) -> None:
        was_calibrating = self._calibrating
        self._calibrating = status.calibrating or (was_calibrating and status.calibration_progress == 0.0)
        reading = status.reading
        text = reading.status
        if status.problem:
            text = f"Posture unavailable: {status.problem}"
        elif reading.state == PostureState.UNAVAILABLE and status.last_reason:
            text = f"Unavailable: {status.last_reason}"
        elif reading.available and reading.detail:
            text = f"{text}. {reading.detail}"
        self.status_label.setText(f"Posture: {text}")
        self._show_deviation(reading.deviation if reading.available else None, reading.detail if reading.available else "")
        if status.calibrating:
            self.progress.setValue(int(round(status.calibration_progress * 100)))
            self.progress.setFormat(f"Calibrating... {status.calibration_valid_frames} usable frames")
        self._update_controls()

    def show_result(self, result: CalibrationResult) -> None:
        self._calibrating = False
        self.message_label.setText(result.message)
        if result.ok:
            self.set_baseline(result.baseline)
        self._update_controls()

    def show_message(self, text: str) -> None:
        self.message_label.setText(text)

    def begin_calibration(self) -> None:
        """The request was sent. Show the instruction at once, before the first progress update."""
        self._calibrating = True
        self.progress.setValue(0)
        self.progress.setFormat("Starting...")
        self.message_label.setText(INSTRUCTION)
        self._update_controls()

    # --- Display -------------------------------------------------------------
    def _show_deviation(self, deviation: Optional[float], detail: str = "") -> None:
        if deviation is None:
            self.deviation_label.setText(f"Deviation from baseline: {_UNAVAILABLE}")
            self.deviation_bar.setValue(0)
            self.deviation_bar.setToolTip("")
            return
        words = "within tolerance" if deviation <= config.POSTURE_DEVIATION_THRESHOLD else "beyond tolerance"
        self.deviation_label.setText(f"Deviation from baseline: {deviation:.1f}x ({words})")
        self.deviation_bar.setValue(int(min(1.0, deviation / config.POSTURE_DEVIATION_POOR) * 100))
        self.deviation_bar.setToolTip(detail)

    def _update_controls(self) -> None:
        calibrating = self._calibrating
        self._slot.setCurrentIndex(1 if calibrating else 0)
        # Calibrate and Cancel take turns in the same place.
        self.calibrate_button.setVisible(not calibrating)
        self.cancel_button.setVisible(calibrating)
        self.calibrate_button.setText("Recalibrate Posture" if self._baseline is not None else "Calibrate Posture")
        self.calibrate_button.setEnabled(self._monitoring)
        self.calibrate_button.setToolTip("" if self._monitoring else "Start monitoring to calibrate.")
        self.clear_button.setEnabled(self._baseline is not None and not calibrating)

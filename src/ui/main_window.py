"""Minimal main window: webcam preview, EAR, blink count and monitoring status."""

from typing import Optional

from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import config
from camera.camera_worker import CameraWorker, FrameResult, Status

# Status text carries the meaning; it is never conveyed by colour alone (NFR-017).
_STATUS_LABELS = {
    Status.STOPPED: "Stopped",
    Status.STARTING: "Starting...",
    Status.TRACKING: "Tracking",
    Status.NO_FACE: "No face detected",
    Status.ERROR: "Error",
}

_WORKER_STOP_TIMEOUT_MS = 5000
_UNAVAILABLE = "\u2014"  # Shown instead of a value when no measurement exists.


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(config.WINDOW_TITLE)
        self._worker: Optional[CameraWorker] = None
        self._build_ui()
        self._set_idle_state(Status.STOPPED, "Monitoring is stopped.")

    # --- Layout --------------------------------------------------------------
    def _build_ui(self) -> None:
        self._video = QLabel("Camera is off")
        self._video.setAlignment(Qt.AlignCenter)
        self._video.setMinimumSize(config.CAMERA_WIDTH, config.CAMERA_HEIGHT)
        self._video.setStyleSheet("background: #1e1e1e; color: #dddddd;")

        self._status_value = QLabel()
        self._ear_value = QLabel(_UNAVAILABLE)
        self._blink_value = QLabel("0")
        for label in (self._status_value, self._ear_value, self._blink_value):
            font = label.font()
            font.setPointSize(16)
            font.setBold(True)
            label.setFont(font)

        stats = QGridLayout()
        for row, (caption, value) in enumerate(
            (
                ("Status", self._status_value),
                ("Eye aspect ratio (EAR)", self._ear_value),
                ("Blinks", self._blink_value),
            )
        ):
            stats.addWidget(QLabel(caption), row, 0)
            stats.addWidget(value, row, 1)
        stats.setColumnStretch(1, 1)

        self._detail = QLabel()
        self._detail.setWordWrap(True)

        self._toggle_button = QPushButton("Start monitoring")
        self._toggle_button.clicked.connect(self._toggle_monitoring)
        self._reset_button = QPushButton("Reset blink count")
        self._reset_button.clicked.connect(self._reset_counter)

        buttons = QHBoxLayout()
        buttons.addWidget(self._toggle_button)
        buttons.addWidget(self._reset_button)

        privacy = QLabel("Camera frames are processed on this computer and are never saved or sent.")
        privacy.setWordWrap(True)

        layout = QVBoxLayout()
        layout.addWidget(self._video)
        layout.addLayout(stats)
        layout.addWidget(self._detail)
        layout.addLayout(buttons)
        layout.addWidget(privacy)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

    # --- Monitoring control --------------------------------------------------
    @property
    def _is_monitoring(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _toggle_monitoring(self) -> None:
        if self._is_monitoring:
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def start_monitoring(self) -> None:
        if self._is_monitoring:
            return
        self._worker = CameraWorker(self)
        self._worker.frame_ready.connect(self._on_frame)
        self._worker.status_changed.connect(self._on_status)
        self._worker.finished.connect(self._on_worker_finished)
        self._ear_value.setText(_UNAVAILABLE)
        self._blink_value.setText("0")
        self._toggle_button.setText("Stop monitoring")
        self._worker.start()

    def stop_monitoring(self) -> None:
        """Stop the worker and wait until the camera has been released."""
        worker = self._worker
        if worker is None:
            return
        worker.request_stop()
        if not worker.wait(_WORKER_STOP_TIMEOUT_MS):
            # The worker could not stop (for example a driver call is hung).
            worker.terminate()
            worker.wait()
        self._on_worker_finished()

    def _reset_counter(self) -> None:
        if self._worker is not None:
            self._worker.request_reset_counter()
        self._blink_value.setText("0")

    # --- Slots ---------------------------------------------------------------
    @pyqtSlot(object)
    def _on_frame(self, result: FrameResult) -> None:
        if self._worker is None:
            return
        scaled = QPixmap.fromImage(result.image).scaled(
            self._video.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self._video.setPixmap(scaled)
        # Missing measurements are shown as unavailable, never as a healthy value (NFR-012).
        self._ear_value.setText(f"{result.ear:.3f}" if result.ear is not None else _UNAVAILABLE)
        self._blink_value.setText(str(result.blink_count))

    @pyqtSlot(str, str)
    def _on_status(self, status: str, detail: str) -> None:
        # Ignore late tracking updates queued before the worker was stopped.
        if self._worker is None and status in (Status.TRACKING, Status.NO_FACE, Status.STARTING):
            return
        self._status_value.setText(_STATUS_LABELS.get(status, status))
        self._detail.setText(detail)
        if status in (Status.NO_FACE, Status.ERROR):
            self._ear_value.setText(_UNAVAILABLE)

    def _on_worker_finished(self) -> None:
        worker = self._worker
        if worker is None:
            return
        # Keep an error message visible after the worker exits.
        last_status = self._status_value.text()
        last_detail = self._detail.text()
        self._worker = None
        worker.deleteLater()
        if last_status == _STATUS_LABELS[Status.ERROR]:
            self._set_idle_state(Status.ERROR, last_detail)
        else:
            self._set_idle_state(Status.STOPPED, "Monitoring is stopped.")

    def _set_idle_state(self, status: str, detail: str) -> None:
        self._status_value.setText(_STATUS_LABELS[status])
        self._detail.setText(detail)
        self._ear_value.setText(_UNAVAILABLE)
        self._toggle_button.setText("Start monitoring")
        self._video.setPixmap(QPixmap())
        self._video.setText("Camera is off")

    # --- Window events -------------------------------------------------------
    def closeEvent(self, event) -> None:
        self.stop_monitoring()
        super().closeEvent(event)

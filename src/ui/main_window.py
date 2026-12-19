"""Main window: webcam preview, EAR, blink count, monitoring status and the grass scene."""

from typing import Optional

from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

import config
from camera.camera_worker import CameraWorker, FrameResult, Status
from graphics.grass_widget import GrassWidget, growth_from_wellness
from ui.overlay import OverlayWindow, overlay_supported, platform_notes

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
        self._overlay: Optional[OverlayWindow] = None  # Created the first time it is shown.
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

        monitor_column = QVBoxLayout()
        monitor_column.addWidget(self._video)
        monitor_column.addLayout(stats)
        monitor_column.addWidget(self._detail)
        monitor_column.addLayout(buttons)
        monitor_column.addWidget(privacy)

        layout = QHBoxLayout()
        layout.addLayout(monitor_column)
        layout.addLayout(self._build_grass_panel(), 1)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

    def _build_grass_panel(self) -> QVBoxLayout:
        """Grass scene with simulated controls. The scene is independent of the camera."""
        self._grass = GrassWidget()
        self._grass.setMinimumSize(420, config.CAMERA_HEIGHT)

        self._wellness_slider, self._wellness_label = self._make_slider(0, 100, config.GRASS_DEMO_WELLNESS)
        self._density_slider, self._density_label = self._make_slider(
            0, int(config.GRASS_MAX_DENSITY * 100), int(config.GRASS_DEFAULT_DENSITY * 100)
        )
        self._height_slider, self._height_label = self._make_slider(
            20, 150, int(config.GRASS_DEFAULT_HEIGHT_SCALE * 100)
        )
        self._wellness_slider.valueChanged.connect(self._on_wellness_changed)
        self._density_slider.valueChanged.connect(self._on_density_changed)
        self._height_slider.valueChanged.connect(self._on_height_changed)

        controls = QGridLayout()
        for row, (caption, slider, label) in enumerate(
            (
                ("Simulated wellness", self._wellness_slider, self._wellness_label),
                ("Grass density", self._density_slider, self._density_label),
                ("Grass height", self._height_slider, self._height_label),
            )
        ):
            controls.addWidget(QLabel(caption), row, 0)
            controls.addWidget(slider, row, 1)
            controls.addWidget(label, row, 2)
        controls.setColumnStretch(1, 1)

        note = QLabel("Demo controls. Wellness is simulated and not yet connected to the camera.")
        note.setWordWrap(True)

        self._overlay_checkbox = QCheckBox("Show grass overlay on the desktop")
        self._overlay_checkbox.setEnabled(overlay_supported())
        self._overlay_checkbox.toggled.connect(self._on_overlay_toggled)
        overlay_note = QLabel(platform_notes())
        overlay_note.setWordWrap(True)

        column = QVBoxLayout()
        column.addWidget(self._grass, 1)
        column.addLayout(controls)
        column.addWidget(note)
        column.addWidget(self._overlay_checkbox)
        column.addWidget(overlay_note)

        # Apply initial values (the grass eases in from zero when the window opens).
        self._on_wellness_changed(self._wellness_slider.value())
        self._on_density_changed(self._density_slider.value())
        self._on_height_changed(self._height_slider.value())
        return column

    @staticmethod
    def _make_slider(low: int, high: int, value: int):
        slider = QSlider(Qt.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        label = QLabel()
        label.setMinimumWidth(48)
        return slider, label

    def _grass_views(self):
        """The preview and, once created, the overlay. Both follow the same controls."""
        return (self._grass,) if self._overlay is None else (self._grass, self._overlay)

    def _on_wellness_changed(self, value: int) -> None:
        growth = growth_from_wellness(value)
        for view in self._grass_views():
            view.set_growth(growth)
        self._wellness_label.setText(f"{value}")

    def _on_density_changed(self, value: int) -> None:
        for view in self._grass_views():
            view.set_density(value / 100.0)
        self._density_label.setText(f"{value}%")

    def _on_height_changed(self, value: int) -> None:
        for view in self._grass_views():
            view.set_height_scale(value / 100.0)
        self._height_label.setText(f"{value}%")

    # --- Desktop overlay -----------------------------------------------------
    def _ensure_overlay(self) -> OverlayWindow:
        if self._overlay is None:
            overlay = OverlayWindow()
            # Start from the preview's current state so the two views match.
            overlay.set_growth(self._grass.growth_target)
            overlay.set_growth_immediately(self._grass.growth)
            overlay.set_density(self._density_slider.value() / 100.0)
            overlay.set_height_scale(self._height_slider.value() / 100.0)
            self._overlay = overlay
        return self._overlay

    def set_overlay_visible(self, visible: bool) -> None:
        """Show or hide the desktop overlay (keeps the checkbox in step)."""
        self._overlay_checkbox.setChecked(visible)

    def _on_overlay_toggled(self, checked: bool) -> None:
        if checked and not overlay_supported():
            self._overlay_checkbox.setChecked(False)
            return
        if checked:
            self._ensure_overlay().show_overlay()
        elif self._overlay is not None:
            self._overlay.hide_overlay()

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

    # --- Shutdown ------------------------------------------------------------
    def shutdown(self) -> None:
        """Release the camera and close the overlay. Safe to call more than once."""
        self.stop_monitoring()
        if self._overlay is not None:
            self._overlay.shutdown()
            self._overlay = None

    # --- Window events -------------------------------------------------------
    def closeEvent(self, event) -> None:
        # The overlay is a separate top-level window, so close it explicitly or the
        # application would keep running after the main window closes.
        self.shutdown()
        super().closeEvent(event)

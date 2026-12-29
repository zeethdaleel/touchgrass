"""Main window: webcam preview, blink data, wellness assessment and the grass scene."""

import time
from typing import Optional

from PyQt5.QtCore import QSettings, Qt, QTimer, pyqtSlot
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

import config
from app.settings import (
    BreakSettings,
    PostureAlertSettings,
    clear_posture_baseline,
    load_break_settings,
    load_posture_alert_settings,
    load_posture_baseline,
    save_break_settings,
    save_posture_alert_settings,
    save_posture_baseline,
)
from camera.camera_worker import CameraWorker, FrameResult, Status
from graphics.grass_widget import GrassWidget
from graphics.growth import GrowthSmoother
from ui.break_controller import BreakController
from ui.overlay import OverlayWindow, overlay_supported, platform_notes
from ui.posture_alert_controller import PostureAlertController
from services.break_manager import BreakState
from ui.settings_dialog import SettingsDialog
from ui.posture_panel import PosturePanel
from ui.wellness_panel import WellnessPanel, reserve_lines
from wellness.evaluator import growth_from_score
from wellness.models import WellnessSnapshot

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
_MAX_GROWTH_STEP_S = 0.1  # Longest time step for growth easing (guards against stalls).


class MainWindow(QMainWindow):
    def __init__(self, settings: Optional[QSettings] = None, clock=None) -> None:
        """``settings`` and ``clock`` can be supplied by tests (a temporary file and a fake clock)."""
        super().__init__()
        self.setWindowTitle(config.WINDOW_TITLE)
        self._settings = settings if settings is not None else QSettings()
        self._last_away_break = False
        self._worker: Optional[CameraWorker] = None
        self._pose_detector_factory = None   # Tests set a fake factory to avoid the real model.
        self._overlay: Optional[OverlayWindow] = None  # Created the first time it is shown.
        self._overlay_suppressed = False  # True while the posture alert covers the screen.
        self._snapshot: Optional[WellnessSnapshot] = None
        # One eased growth value feeds the preview and the overlay, so they always match.
        self._growth = GrowthSmoother()
        self._last_growth_tick = time.monotonic()
        self._build_ui()

        # Break reminders: logic, the reminder window and its timer live in the controller.
        self._break_controller = BreakController(load_break_settings(self._settings), clock=clock, parent=self)
        self._break_controller.break_started.connect(self._on_break_started)
        self._break_controller.break_finished.connect(self._on_break_finished)
        self._break_controller.state_changed.connect(lambda _state: self._update_break_controls())
        self._break_controller.status_changed.connect(self._break_status.setText)
        self._break_status.setText(self._break_controller.status_text)
        # Posture alerts: never while a break reminder or break is up, or monitoring is stopped.
        self._alert_controller = PostureAlertController(
            load_posture_alert_settings(self._settings), clock=clock, blocked=self._alerts_blocked, parent=self
        )
        self._alert_controller.visibility_changed.connect(self._on_alert_visibility)
        self._break_controller.state_changed.connect(lambda _state: self._alert_controller.tick())

        self._set_idle_state(Status.STOPPED, "Monitoring is stopped.")

        self._growth_timer = QTimer(self)
        self._growth_timer.setTimerType(Qt.PreciseTimer)
        self._growth_timer.setInterval(max(1, round(1000 / max(config.GRASS_FPS, 1))))
        self._growth_timer.timeout.connect(self._tick_growth)
        self._growth_timer.start()

    # --- Layout --------------------------------------------------------------
    def _build_ui(self) -> None:
        self._posture_panel = PosturePanel()
        self._posture_panel.calibrate_requested.connect(self._calibrate_posture)
        self._posture_panel.cancel_requested.connect(self._cancel_posture_calibration)
        self._posture_panel.clear_requested.connect(self._clear_posture_calibration)
        self._posture_baseline = load_posture_baseline(self._settings)
        self._posture_panel.set_baseline(self._posture_baseline)

        self._video = QLabel("Camera is off")
        self._video.setAlignment(Qt.AlignCenter)
        # The preview scales the camera image, keeping its shape. A little smaller than the camera's
        # 640x480 leaves room for the posture panel on a 1080p screen.
        self._video.setMinimumSize(int(config.CAMERA_WIDTH * 0.85), int(config.CAMERA_HEIGHT * 0.85))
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

        self._break_status = QLabel()  # One line, so its height is predictable.
        self._break_now_button = QPushButton("Take a break now")
        self._break_now_button.clicked.connect(lambda: self._break_controller.start_break())
        self._settings_button = QPushButton("Settings...")
        self._settings_button.clicked.connect(self._open_settings)
        break_buttons = QHBoxLayout()
        break_buttons.addWidget(self._break_now_button)
        break_buttons.addWidget(self._settings_button)

        privacy = QLabel("Camera frames are processed on this computer and are never saved or sent.")
        privacy.setWordWrap(True)

        monitor_column = QVBoxLayout()
        monitor_column.addWidget(self._video)
        monitor_column.addLayout(stats)
        monitor_column.addWidget(self._detail)
        monitor_column.addLayout(buttons)
        monitor_column.addWidget(self._break_status)
        monitor_column.addLayout(break_buttons)
        monitor_column.addWidget(self._posture_panel)
        monitor_column.addWidget(privacy)

        layout = QHBoxLayout()
        layout.addLayout(monitor_column)
        layout.addLayout(self._build_wellness_column(), 1)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

    def _build_wellness_column(self) -> QVBoxLayout:
        """Wellness panel, grass scene, grass settings, overlay switch and the demo-mode group."""
        self._wellness_panel = WellnessPanel()
        self._grass = GrassWidget()
        self._grass.setMinimumSize(420, 170)

        self._density_slider, self._density_label = self._make_slider(
            0, int(config.GRASS_MAX_DENSITY * 100), int(config.GRASS_DEFAULT_DENSITY * 100)
        )
        self._height_slider, self._height_label = self._make_slider(
            20, 150, int(config.GRASS_DEFAULT_HEIGHT_SCALE * 100)
        )
        self._density_slider.valueChanged.connect(self._on_density_changed)
        self._height_slider.valueChanged.connect(self._on_height_changed)

        controls = QGridLayout()
        for row, (caption, slider, label) in enumerate(
            (
                ("Grass density", self._density_slider, self._density_label),
                ("Grass height", self._height_slider, self._height_label),
            )
        ):
            controls.addWidget(QLabel(caption), row, 0)
            controls.addWidget(slider, row, 1)
            controls.addWidget(label, row, 2)
        controls.setColumnStretch(1, 1)

        self._overlay_checkbox = QCheckBox("Show grass overlay on the desktop")
        self._overlay_checkbox.setEnabled(overlay_supported())
        self._overlay_checkbox.toggled.connect(self._on_overlay_toggled)
        overlay_note = QLabel(platform_notes())
        reserve_lines(overlay_note, 2 if overlay_supported() else 4)

        # Demo mode: simulated input, clearly separated from the live assessment.
        self._demo_group = QGroupBox("Demo mode (simulated wellness)")
        self._demo_group.setCheckable(True)
        self._demo_group.setChecked(False)
        self._demo_slider, self._demo_label = self._make_slider(0, 100, config.WELLNESS_DEMO_DEFAULT)
        self._demo_slider.valueChanged.connect(self._on_demo_value_changed)
        demo_note = QLabel(
            "The grass follows this simulated score instead of your webcam, and break timers run "
            f"{config.BREAK_DEMO_TIME_SCALE:g}x faster (simulated time). Measurements are unchanged."
        )
        reserve_lines(demo_note, 3)
        demo_row = QHBoxLayout()
        demo_row.addWidget(QLabel("Simulated score"))
        demo_row.addWidget(self._demo_slider, 1)
        demo_row.addWidget(self._demo_label)
        demo_layout = QVBoxLayout(self._demo_group)
        demo_layout.addLayout(demo_row)
        demo_layout.addWidget(demo_note)
        self._demo_group.toggled.connect(self._on_demo_toggled)
        self._demo_label.setText(str(self._demo_slider.value()))

        column = QVBoxLayout()
        column.addWidget(self._wellness_panel)
        column.addWidget(self._grass, 1)
        column.addLayout(controls)
        column.addWidget(self._overlay_checkbox)
        column.addWidget(overlay_note)
        column.addWidget(self._demo_group)

        # Apply initial values (the grass grows in from zero when there is something to show).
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

    # --- Grass: shared growth, density, height ---------------------------------
    def _grass_views(self):
        """The preview and, once created, the overlay. Both follow the same controls."""
        return (self._grass,) if self._overlay is None else (self._grass, self._overlay)

    @property
    def demo_mode(self) -> bool:
        return self._demo_group.isChecked()

    def _simulated_score(self) -> float:
        return float(self._demo_slider.value())

    def _update_growth_target(self) -> None:
        """Choose what the grass follows: demo value, live wellness, or nothing."""
        if self.demo_mode:
            growth = growth_from_score(self._simulated_score())
        elif self._snapshot is not None and self._is_monitoring:
            growth = self._snapshot.growth
        else:
            growth = 0.0  # No assessment, so no grass.
        self._growth.set_target(growth)

    def _tick_growth(self, dt: Optional[float] = None) -> None:
        """Ease the shared growth value and show it on every view."""
        if dt is None:
            now = time.monotonic()
            dt = now - self._last_growth_tick
            self._last_growth_tick = now
        value = self._growth.advance(min(dt, _MAX_GROWTH_STEP_S))
        for view in self._grass_views():
            if view.growth != value:
                # Each view's own timer repaints, so do not request a second paint here.
                view.set_growth_immediately(value, repaint=False)

    def _on_density_changed(self, value: int) -> None:
        for view in self._grass_views():
            view.set_density(value / 100.0)
        self._density_label.setText(f"{value}%")

    def _on_height_changed(self, value: int) -> None:
        for view in self._grass_views():
            view.set_height_scale(value / 100.0)
        self._height_label.setText(f"{value}%")

    # --- Demo mode -----------------------------------------------------------
    def _on_demo_toggled(self, checked: bool) -> None:
        self._wellness_panel.set_demo(checked)
        self._break_controller.set_demo(checked)
        self._refresh_wellness_panel()
        self._update_growth_target()

    def _on_demo_value_changed(self, value: int) -> None:
        self._demo_label.setText(str(value))
        if self.demo_mode:
            self._refresh_wellness_panel()
            self._update_growth_target()

    # --- Wellness display ----------------------------------------------------
    def _refresh_wellness_panel(self, message: Optional[str] = None) -> None:
        if self._snapshot is not None and self._is_monitoring:
            self._wellness_panel.show_snapshot(
                self._snapshot, self._simulated_score() if self.demo_mode else None
            )
        elif self.demo_mode:
            self._wellness_panel.show_simulated(self._simulated_score())
        else:
            self._wellness_panel.clear(message or "Monitoring is stopped. Start monitoring for an assessment.")

    @pyqtSlot(object)
    def _on_wellness(self, snapshot: WellnessSnapshot) -> None:
        if self._worker is None:  # A late snapshot queued before the worker was stopped.
            return
        self._snapshot = snapshot
        if snapshot.on_break and not self._last_away_break:
            self._break_controller.note_away_break()  # You walked away: the work timer restarts.
        self._last_away_break = snapshot.on_break
        self._refresh_wellness_panel()
        self._update_growth_target()

    # --- Breaks --------------------------------------------------------------
    def _on_break_started(self) -> None:
        if self._worker is not None:
            self._worker.request_break_start()
        self._update_break_controls()

    def _on_break_finished(self, credit: float, completed: bool) -> None:
        # Resume the assessment with the credit earned. After monitoring has stopped there is
        # no assessment to resume.
        if self._is_monitoring:
            self._worker.request_break_end(credit)
        self._update_break_controls()

    def _update_break_controls(self) -> None:
        """Enable only the break actions that make sense in the current state."""
        controller = self._break_controller
        monitoring = self._is_monitoring
        self._break_now_button.setEnabled(monitoring and controller.can_start_break)
        blocked = controller.break_active and not monitoring
        self._toggle_button.setEnabled(not blocked)
        self._toggle_button.setToolTip("Monitoring can restart when the break ends." if blocked else "")

    def _alerts_blocked(self) -> bool:
        return self._break_controller.state in (BreakState.REMINDER, BreakState.BREAK)

    def _on_alert_visibility(self, visible: bool) -> None:
        """The grass overlay is hidden while the posture alert shows, and restored afterwards."""
        self._overlay_suppressed = visible
        self._apply_overlay_visibility()

    def _apply_overlay_visibility(self) -> None:
        if self._overlay is None:
            return
        if self._overlay_checkbox.isChecked() and not self._overlay_suppressed:
            self._overlay.show_overlay()
            QTimer.singleShot(200, self._break_controller.dialog.raise_if_visible)
        else:
            self._overlay.hide_overlay()

    def apply_posture_alert_settings(self, values: PostureAlertSettings) -> None:
        save_posture_alert_settings(self._settings, values)
        self._alert_controller.apply_settings(values)

    def apply_break_settings(self, values: BreakSettings) -> None:
        """Save new break settings and apply them at once."""
        save_break_settings(self._settings, values)
        self._break_controller.apply_settings(values)

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            self._break_controller.settings, demo=self.demo_mode, parent=self, alerts=self._alert_controller.settings
        )
        if dialog.exec_() == QDialog.Accepted:
            self.apply_break_settings(dialog.settings())
            self.apply_posture_alert_settings(dialog.alert_settings())

    # --- Desktop overlay -----------------------------------------------------
    def _ensure_overlay(self) -> OverlayWindow:
        if self._overlay is None:
            overlay = OverlayWindow()
            # Start from the shared growth level so the two views match from the first frame.
            overlay.set_growth_immediately(self._growth.value)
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
        if checked and self._overlay_suppressed:
            self._ensure_overlay()  # Shown again when the posture alert closes.
        elif checked:
            self._ensure_overlay().show_overlay()
            # A newly shown overlay is the newest always-on-top window: keep the reminder above it.
            QTimer.singleShot(200, self._break_controller.dialog.raise_if_visible)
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
        if self._is_monitoring or self._break_controller.break_active:
            return  # Already running, or a break is in progress: monitoring restarts when it ends.
        self._snapshot = None
        self._last_away_break = False
        self._worker = CameraWorker(self)
        self._worker.frame_ready.connect(self._on_frame)
        self._worker.status_changed.connect(self._on_status)
        self._worker.wellness_changed.connect(self._on_wellness)
        self._worker.posture_changed.connect(self._posture_panel.show_status)
        self._worker.posture_changed.connect(self._alert_controller.on_posture)
        self._worker.calibration_finished.connect(self._on_calibration_finished)
        self._worker.pose_detector_factory = self._pose_detector_factory
        self._worker.finished.connect(self._on_worker_finished)
        self._ear_value.setText(_UNAVAILABLE)
        self._blink_value.setText("0")
        self._toggle_button.setText("Stop monitoring")
        self._refresh_wellness_panel("Starting. The first reading follows shortly.")
        self._worker.start()
        if self._posture_baseline is not None:
            self._worker.set_posture_baseline(self._posture_baseline)
        self._break_controller.start_session()
        self._posture_panel.set_monitoring(True)
        self._alert_controller.set_monitoring(True)
        self._update_break_controls()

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

    # --- Posture -------------------------------------------------------------
    def _calibrate_posture(self) -> None:
        if self._is_monitoring:
            self._posture_panel.begin_calibration()
            self._worker.request_posture_calibration()

    def _cancel_posture_calibration(self) -> None:
        if self._is_monitoring:
            self._worker.cancel_posture_calibration()

    def _clear_posture_calibration(self) -> None:
        self._posture_baseline = None
        clear_posture_baseline(self._settings)
        if self._is_monitoring:
            self._worker.set_posture_baseline(None)
        self._posture_panel.set_baseline(None)

    @pyqtSlot(object)
    def _on_calibration_finished(self, result) -> None:
        # The worker set its own tracker baseline already; here we persist it and update the panel.
        if result.ok:
            self._posture_baseline = result.baseline
            save_posture_baseline(self._settings, result.baseline)
        self._posture_panel.show_result(result)

    def _on_worker_finished(self) -> None:
        worker = self._worker
        if worker is None:
            return
        # Keep an error message visible after the worker exits.
        last_status = self._status_value.text()
        last_detail = self._detail.text()
        self._worker = None
        self._alert_controller.set_monitoring(False)
        worker.deleteLater()
        # Cancel a waiting reminder and discard the work timer. A running break keeps counting.
        self._break_controller.stop_session()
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
        # The monitoring session is over: drop its wellness data. Without an assessment the
        # grass eases back to nothing (unless demo mode is on).
        self._snapshot = None
        self._refresh_wellness_panel(
            "Stopped by an error. No wellness data."
            if status == Status.ERROR
            else None
        )
        self._update_growth_target()
        self._update_break_controls()
        if hasattr(self, "_posture_panel"):
            self._posture_panel.set_monitoring(False)

    # --- Shutdown ------------------------------------------------------------
    def shutdown(self) -> None:
        """Release the camera and close the overlay. Safe to call more than once."""
        self._posture_panel.set_monitoring(False)
        self.stop_monitoring()
        if hasattr(self, "_alert_controller"):
            self._alert_controller.shutdown()
        if hasattr(self, "_break_controller"):
            self._break_controller.shutdown()
        if hasattr(self, "_growth_timer"):
            self._growth_timer.stop()
        if self._overlay is not None:
            self._overlay.shutdown()
            self._overlay = None

    # --- Window events -------------------------------------------------------
    def closeEvent(self, event) -> None:
        # The overlay is a separate top-level window, so close it explicitly or the
        # application would keep running after the main window closes.
        self.shutdown()
        super().closeEvent(event)

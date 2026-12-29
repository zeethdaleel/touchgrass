"""Posture panel, calibration persistence and main-window wiring (offscreen Qt, fake worker)."""

import dataclasses
import os
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import helpers  # noqa: F401
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication, QLabel, QProgressBar, QPushButton

_app = QApplication.instance() or QApplication([])

import config  # noqa: E402
import test_main_window_breaks as base  # noqa: E402
import ui.main_window as main_window_module  # noqa: E402
from app.settings import clear_posture_baseline, load_posture_baseline, save_posture_baseline  # noqa: E402
from posture.calibration import CalibrationOutcome, CalibrationResult, MESSAGES  # noqa: E402
from posture.status import PostureStatus  # noqa: E402
from posture.tracker import PostureReading, PostureState  # noqa: E402
from test_posture_wellness import baseline  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.posture_panel import PosturePanel  # noqa: E402
from wellness.models import Indicator, WellnessSnapshot  # noqa: E402


def stamped():
    return dataclasses.replace(baseline(), created="2026-12-19T14:30:00", samples=28)


def reading(state=PostureState.GOOD, score=100.0, deviation=0.3, detail="Close to your baseline"):
    return PostureReading(state, score, deviation, detail, calibrated=True)


def status(**kwargs):
    values = dict(reading=reading(), running=True)
    values.update(kwargs)
    return PostureStatus(**values)


def snapshot(growth=0.0, posture_score=100.0):
    blink = Indicator("blink", "Blink behaviour", 0.48, 90.0, "Normal", "14.0 blinks/min")
    session = Indicator("session", "Session duration", 0.32, 100.0, "Comfortable", "Uninterrupted: 1 min")
    posture = Indicator("posture", "Posture alignment", 0.20, posture_score, "Good alignment", "Deviation 0.3x tolerance")
    return WellnessSnapshot(0.0, True, 90.0, "Good", growth, "Blink behaviour, session duration and posture",
                            14.0, "normal", "Normal", 65.0, 65.0, False, (blink, session, posture),
                            posture=reading())


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "s.ini")

    def tearDown(self):
        self._tmp.cleanup()

    def qs(self):
        return QSettings(self.path, QSettings.IniFormat)

    def test_nothing_saved_means_not_calibrated(self):
        self.assertIsNone(load_posture_baseline(self.qs()))

    def test_round_trip_survives_a_restart(self):
        b = stamped()
        save_posture_baseline(self.qs(), b)
        self.assertEqual(load_posture_baseline(self.qs()), b)       # A fresh QSettings: a new run.

    def test_clear_removes_it(self):
        save_posture_baseline(self.qs(), stamped())
        clear_posture_baseline(self.qs())
        self.assertIsNone(load_posture_baseline(self.qs()))

    def test_damaged_or_out_of_range_values_are_rejected(self):
        for field, value in (("shoulder_width", "abc"), ("shoulder_tilt", "500"), ("frame_width", "0"),
                             ("head_height", "nan"), ("version", "99")):
            with self.subTest(field=field):
                save_posture_baseline(self.qs(), stamped())
                q = self.qs()
                q.beginGroup("posture")
                q.setValue(field, value)
                q.endGroup()
                q.sync()
                self.assertIsNone(load_posture_baseline(self.qs()))

    def test_only_numbers_describing_the_position_are_stored(self):
        save_posture_baseline(self.qs(), stamped())
        q = self.qs()
        q.beginGroup("posture")
        keys = sorted(q.childKeys())
        q.endGroup()
        self.assertEqual(keys, sorted(["version", "frame_width", "frame_height", "samples", "created", "shoulder_tilt",
                                       "head_lateral", "head_height", "shoulder_mid_x", "shoulder_mid_y", "shoulder_width"]))


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.panel = PosturePanel()
        self.panel.show()

    def tearDown(self):
        self.panel.close()

    def test_initial_state_offers_calibration_only_while_monitoring(self):
        self.assertEqual(self.panel.calibrate_button.text(), "Calibrate Posture")
        self.assertFalse(self.panel.calibrate_button.isEnabled())
        self.assertIn("Start monitoring", self.panel.calibrate_button.toolTip())
        self.assertFalse(self.panel.clear_button.isEnabled())
        self.assertTrue(self.panel.cancel_button.isHidden())
        self.assertIn("Not calibrated", self.panel.calibration_label.text())
        self.panel.set_monitoring(True)
        self.assertTrue(self.panel.calibrate_button.isEnabled())

    def test_calibration_progress_instruction_and_cancel(self):
        self.panel.set_monitoring(True)
        self.panel.begin_calibration()
        self.assertIn("upright", self.panel.instruction_label.text())
        self.assertIn("shoulders", self.panel.instruction_label.text())
        self.assertFalse(self.panel.cancel_button.isHidden())
        self.assertTrue(self.panel.calibrate_button.isHidden())      # Cancel takes its place.
        self.assertTrue(self.panel.progress.isVisible())
        self.panel.show_status(status(calibrating=True, calibration_progress=0.5, calibration_valid_frames=14,
                                      reading=PostureReading(PostureState.NOT_CALIBRATED, None, None, "", False)))
        self.assertEqual(self.panel.progress.value(), 50)
        self.assertIn("14 usable frames", self.panel.progress.format())
        got = []
        self.panel.cancel_requested.connect(lambda: got.append(1))
        self.panel.cancel_button.click()
        self.assertEqual(got, [1])

    def test_success_shows_confirmation_and_offers_recalibrate_and_clear(self):
        self.panel.set_monitoring(True)
        self.panel.begin_calibration()
        b = stamped()
        self.panel.show_result(CalibrationResult(CalibrationOutcome.SUCCESS, b, 28, 30, MESSAGES[CalibrationOutcome.SUCCESS]))
        self.assertIn("Calibration complete", self.panel.message_label.text())
        self.assertEqual(self.panel.calibrate_button.text(), "Recalibrate Posture")
        self.assertTrue(self.panel.clear_button.isEnabled())
        self.assertTrue(self.panel.cancel_button.isHidden())
        self.assertFalse(self.panel.progress.isVisible())
        self.assertIn("2026-12-19 14:30", self.panel.calibration_label.text())
        self.assertIn("28 frames", self.panel.calibration_label.text())

    def test_failures_explain_what_went_wrong(self):
        for outcome, words in ((CalibrationOutcome.NOT_VISIBLE, "not clearly visible"),
                               (CalibrationOutcome.MOVED, "moved too much"),
                               (CalibrationOutcome.CANCELLED, "cancelled")):
            with self.subTest(outcome=outcome):
                self.panel.set_monitoring(True)
                self.panel.begin_calibration()
                self.panel.show_result(CalibrationResult(outcome, None, 3, 30, MESSAGES[outcome]))
                self.assertIn(words, self.panel.message_label.text())
                self.assertEqual(self.panel.calibrate_button.text(), "Calibrate Posture")

    def test_live_status_and_deviation_in_words(self):
        self.panel.set_monitoring(True)
        self.panel.set_baseline(stamped())
        self.panel.show_status(status(reading=reading(PostureState.SUSTAINED, 40.0, 1.9,
                                                      "Head lower than your baseline (leaning forward or slumping)")))
        self.assertIn("Sustained deviation", self.panel.status_label.text())
        self.assertIn("Head lower", self.panel.status_label.text())
        self.assertIn("1.9x", self.panel.deviation_label.text())
        self.assertIn("beyond tolerance", self.panel.deviation_label.text())
        self.assertGreater(self.panel.deviation_bar.value(), 50)
        self.panel.show_status(status(reading=reading()))
        self.assertIn("within tolerance", self.panel.deviation_label.text())

    def test_unavailable_is_shown_as_unavailable_with_the_reason(self):
        self.panel.set_monitoring(True)
        self.panel.set_baseline(stamped())
        self.panel.show_status(status(reading=PostureReading(PostureState.UNAVAILABLE, None, None, "", True),
                                      last_reason="shoulders outside the frame"))
        self.assertIn("shoulders outside the frame", self.panel.status_label.text())
        self.assertIn("\u2014", self.panel.deviation_label.text())
        self.panel.show_status(status(problem="Pose model not found. Run: python scripts/download_model.py",
                                      running=False, reading=PostureReading(PostureState.DISABLED, None, None, "", True)))
        self.assertIn("Pose model not found", self.panel.status_label.text())

    def test_no_widget_is_clipped_or_overlapping(self):
        self.panel.set_monitoring(True)
        self.panel.set_baseline(stamped())
        self.panel.begin_calibration()
        self.panel.show_status(status(calibrating=True, calibration_progress=0.4,
                                      reading=reading(PostureState.SUSTAINED, 40.0, 1.9,
                                                      "Head lower than your baseline (leaning forward or slumping)")))
        self.panel.show_message(MESSAGES[CalibrationOutcome.NOT_VISIBLE])
        self.panel.setFixedWidth(int(config.CAMERA_WIDTH * 0.85))     # Its width in the window.
        self.panel.resize(self.panel.sizeHint())
        for _ in range(10):
            _app.processEvents()
        widgets = [w for w in self.panel.findChildren((QLabel, QProgressBar, QPushButton)) if w.isVisible()]
        problems = []
        for i, a in enumerate(widgets):
            if isinstance(a, QLabel) and a.wordWrap() and a.height() < a.heightForWidth(a.width()) - 1:
                problems.append(f"clipped: {a.text()[:40]!r}")
            if isinstance(a, QPushButton) and a.width() < a.minimumSizeHint().width() - 1:
                problems.append(f"button clipped: {a.text()!r}")
            for b in widgets[i + 1:]:
                if a.geometry().intersects(b.geometry()) and a.parentWidget() is b.parentWidget():
                    problems.append(f"overlap: {getattr(a, 'text', lambda: '')()[:20]!r} / {getattr(b, 'text', lambda: '')()[:20]!r}")
        self.assertEqual(problems, [])


class WindowCase(base.BreakWindowCase):
    def setUp(self):
        super().setUp()
        self.panel = self.w._posture_panel


class MainWindowPostureTests(WindowCase):
    def test_the_posture_row_is_in_the_wellness_panel(self):
        rows = self.w._wellness_panel._rows
        self.assertIn("posture", rows)
        self.w._worker = base.FakeWorker()
        self.w._worker.running = True
        self.w._on_wellness(snapshot())
        self.assertIn("Posture alignment (20%)", rows["posture"].caption.text())
        self.assertIn("Blink behaviour (48%)", rows["blink"].caption.text())

    def test_calibrate_is_only_possible_while_monitoring(self):
        self.assertFalse(self.panel.calibrate_button.isEnabled())
        worker = self.start()
        self.assertTrue(self.panel.calibrate_button.isEnabled())
        self.panel.calibrate_button.click()
        self.assertEqual(worker.posture_calls[-1], ("calibrate",))
        self.assertIn("upright", self.panel.instruction_label.text())
        self.panel.cancel_button.click()
        self.assertEqual(worker.posture_calls[-1], ("cancel",))

    def test_a_successful_calibration_is_saved_and_survives_a_restart(self):
        worker = self.start()
        b = stamped()
        worker.calibration_finished.emit(CalibrationResult(CalibrationOutcome.SUCCESS, b, 28, 30, MESSAGES["success"]))
        self.assertEqual(load_posture_baseline(QSettings(self.settings_path, QSettings.IniFormat)), b)
        self.assertEqual(self.panel.calibrate_button.text(), "Recalibrate Posture")
        # Restart the application: a new window reads the same settings file.
        self.w.shutdown()
        self.w.close()
        again = MainWindow(settings=QSettings(self.settings_path, QSettings.IniFormat), clock=self.clock)
        try:
            self.assertEqual(again._posture_baseline, b)
            self.assertIn("Calibrated 2026-12-19 14:30", again._posture_panel.calibration_label.text())
            again.start_monitoring()
            new_worker = base.FakeWorker.instances[-1]
            self.assertEqual(new_worker.posture_calls[0], ("baseline", b))        # Sent to the worker at start.
        finally:
            again.shutdown()
            again.close()
        self.w = MainWindow(settings=QSettings(self.settings_path, QSettings.IniFormat), clock=self.clock)
        self.c = self.w._break_controller

    def test_a_failed_calibration_saves_nothing_and_keeps_the_old_one(self):
        worker = self.start()
        b = stamped()
        worker.calibration_finished.emit(CalibrationResult(CalibrationOutcome.SUCCESS, b, 28, 30, MESSAGES["success"]))
        worker.calibration_finished.emit(CalibrationResult(CalibrationOutcome.MOVED, None, 20, 30, MESSAGES["moved"]))
        self.assertEqual(load_posture_baseline(QSettings(self.settings_path, QSettings.IniFormat)), b)
        self.assertIn("moved too much", self.panel.message_label.text())

    def test_clear_calibration_removes_it_everywhere(self):
        worker = self.start()
        worker.calibration_finished.emit(CalibrationResult(CalibrationOutcome.SUCCESS, stamped(), 28, 30, MESSAGES["success"]))
        self.panel.clear_button.click()
        self.assertIsNone(load_posture_baseline(QSettings(self.settings_path, QSettings.IniFormat)))
        self.assertEqual(worker.posture_calls[-1], ("baseline", None))
        self.assertIn("Not calibrated", self.panel.calibration_label.text())
        self.assertFalse(self.panel.clear_button.isEnabled())

    def test_clear_works_while_not_monitoring(self):
        save_posture_baseline(self.qsettings, stamped())
        self.w.shutdown()
        self.w.close()
        self.w = MainWindow(settings=QSettings(self.settings_path, QSettings.IniFormat), clock=self.clock)
        self.c = self.w._break_controller
        self.w._posture_panel.clear_button.click()
        self.assertIsNone(load_posture_baseline(QSettings(self.settings_path, QSettings.IniFormat)))

    def test_posture_status_from_the_worker_reaches_the_panel(self):
        worker = self.start()
        worker.posture_changed.emit(status(reading=reading(PostureState.SHIFTED, 85.0, 1.3, "Shoulders tilted")))
        self.assertIn("Temporary shift", self.panel.status_label.text())
        self.assertIn("1.3x", self.panel.deviation_label.text())

    def test_stopping_monitoring_resets_the_live_part_of_the_panel(self):
        worker = self.start()
        self.panel.calibrate_button.click()
        self.w.stop_monitoring()
        self.assertIn("not monitoring", self.panel.status_label.text())
        self.assertTrue(self.panel.cancel_button.isHidden())
        self.assertFalse(self.panel.calibrate_button.isEnabled())
        self.assertFalse(self.panel.calibrate_button.isHidden())

    def test_preview_and_overlay_stay_in_step_as_posture_changes_the_growth(self):
        self.w.set_overlay_visible(True)
        worker = self.start()
        for growth, posture_score in ((0.0, 100.0), (0.35, 20.0), (0.1, 90.0)):
            worker.wellness_changed.emit(snapshot(growth=growth, posture_score=posture_score))
            steps = []
            last = self.w._grass.growth
            for _ in range(90):
                self.w._tick_growth(1 / 30)
                self.assertEqual(self.w._overlay.growth, self.w._grass.growth)
                steps.append(abs(self.w._grass.growth - last))
                last = self.w._grass.growth
            self.assertLess(max(steps), 0.04)

    def test_the_window_still_fits_on_the_screen(self):
        if _app.platformName() != "xcb":
            self.skipTest("needs real fonts: run with QT_QPA_PLATFORM=xcb on a desktop")
        self.w.resize(self.w.sizeHint())
        # Leave room for the title bar in a 1080p screen's 1028 px work area.
        self.assertLessEqual(self.w.sizeHint().height(), 960)


if __name__ == "__main__":
    unittest.main()

"""Break workflow through the main window, with a fake camera worker and a fake clock."""

import os
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import helpers  # noqa: F401
from helpers import FrameSim
from PyQt5.QtCore import QObject, QSettings, pyqtSignal
from PyQt5.QtWidgets import QApplication

# Create the application before OpenCV is imported (through ui.main_window).
_app = QApplication.instance() or QApplication([])

import config  # noqa: E402
import ui.main_window as main_window_module  # noqa: E402
from app.settings import BreakSettings, load_break_settings, save_break_settings  # noqa: E402
from services.break_manager import BreakState as S  # noqa: E402
from ui.break_dialog import BreakDialog  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.settings_dialog import SettingsDialog  # noqa: E402
from wellness.models import Indicator, WellnessSnapshot  # noqa: E402
from wellness.monitor import WellnessMonitor  # noqa: E402


class FakeWorker(QObject):
    """Stands in for CameraWorker: records the break commands it receives."""

    frame_ready = pyqtSignal(object)
    status_changed = pyqtSignal(str, str)
    wellness_changed = pyqtSignal(object)
    posture_changed = pyqtSignal(object)
    calibration_finished = pyqtSignal(object)
    finished = pyqtSignal()
    instances = []
    pose_detector_factory = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = False
        self.calls = []
        self.posture_calls = []       # Posture commands, kept apart from the break commands.
        self.monitor = None           # Optional: a WellnessMonitor driven in virtual time.
        self.virtual_now = 0.0
        FakeWorker.instances.append(self)

    def start(self):
        self.running = True

    def isRunning(self):
        return self.running

    def request_stop(self):
        self.running = False

    def wait(self, *_):
        return True

    def terminate(self):
        self.running = False

    def deleteLater(self):
        pass

    def request_reset_counter(self):
        pass

    def set_posture_baseline(self, baseline):
        self.posture_calls.append(("baseline", baseline))

    def request_posture_calibration(self):
        self.posture_calls.append(("calibrate",))

    def cancel_posture_calibration(self):
        self.posture_calls.append(("cancel",))

    def request_break_start(self):
        self.calls.append(("start",))
        if self.monitor is not None:
            self.monitor.pause(self.virtual_now)

    def request_break_end(self, credit):
        self.calls.append(("end", credit))
        if self.monitor is not None:
            self.monitor.resume(self.virtual_now, credit)

    def fail(self, message="The camera stopped delivering frames."):
        """Simulate a camera disconnection."""
        self.running = False
        self.status_changed.emit("error", message)
        self.finished.emit()


def snapshot(growth=0.0, on_break=False, paused=False, rate=14.0):
    blink = Indicator("blink", "Blink behaviour", 0.6, 90.0, "Normal", f"{rate:.1f} blinks/min")
    session = Indicator("session", "Session duration", 0.4, 100.0, "Comfortable", "Uninterrupted: 1 min")
    return WellnessSnapshot(0.0, True, 80.0, "Good", growth, "Blink behaviour and session duration", rate,
                            "normal", "Normal", 65.0, 65.0, on_break, (blink, session), paused=paused)


class BreakWindowCase(unittest.TestCase):
    INTERVAL, DURATION, SNOOZE = 10.0, 2.0, 1.0

    def setUp(self):
        FakeWorker.instances = []
        self._tmp = tempfile.TemporaryDirectory()
        self.settings_path = os.path.join(self._tmp.name, "s.ini")
        self.qsettings = QSettings(self.settings_path, QSettings.IniFormat)
        save_break_settings(self.qsettings, BreakSettings(True, self.INTERVAL, self.DURATION, self.SNOOZE))
        self.clock = type("Clock", (), {"t": 9000.0, "__call__": lambda s: s.t})()
        self.patch = mock.patch.object(main_window_module, "CameraWorker", FakeWorker)
        self.patch.start()
        self.w = MainWindow(settings=self.qsettings, clock=self.clock)
        self.w.show()
        self.c = self.w._break_controller
        self.d = self.c.dialog

    def tearDown(self):
        self.w.shutdown()
        self.w.close()
        self.patch.stop()
        self._tmp.cleanup()

    def run_for(self, seconds, step=1.0):
        remaining = seconds
        while remaining > 1e-9:
            dt = min(step, remaining)
            self.clock.t += dt
            remaining -= dt
            self.c.tick()

    def start(self):
        self.w.start_monitoring()
        self.worker = FakeWorker.instances[-1]
        return self.worker

    def to_reminder(self):
        worker = self.start()
        self.run_for(self.INTERVAL * 60 + 1)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        return worker


class WorkflowTests(BreakWindowCase):
    def test_monitoring_starts_the_break_session_and_the_reminder_appears(self):
        self.assertEqual(self.c.state, S.IDLE)
        self.assertIn("start with monitoring", self.w._break_status.text())
        self.start()
        self.assertEqual(self.c.state, S.WORKING)
        self.assertIn("Next break reminder in", self.w._break_status.text())
        self.run_for(self.INTERVAL * 60 + 1)
        self.assertTrue(self.d.isVisible())

    def test_start_break_pauses_wellness_and_completion_resumes_it_with_full_credit(self):
        worker = self.to_reminder()
        self.d.start_button.click()
        self.assertEqual(worker.calls, [("start",)])
        self.run_for(self.DURATION * 60 + 2)
        self.assertEqual(worker.calls, [("start",), ("end", 1.0)])
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)

    def test_ending_early_resumes_wellness_with_partial_credit(self):
        worker = self.to_reminder()
        self.d.start_button.click()
        self.run_for(self.DURATION * 30)                      # Half the break.
        self.d.end_early_button.click()
        self.assertEqual(worker.calls[0], ("start",))
        self.assertEqual(worker.calls[1][0], "end")
        self.assertAlmostEqual(worker.calls[1][1], 0.5, delta=0.02)

    def test_remind_me_later_sends_nothing_to_the_worker(self):
        worker = self.to_reminder()
        self.d.snooze_button.click()
        self.run_for(self.SNOOZE * 60 + 1)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        self.assertEqual(worker.calls, [])

    def test_take_a_break_now_button_follows_the_state(self):
        self.assertFalse(self.w._break_now_button.isEnabled())    # Not monitoring.
        worker = self.start()
        self.assertTrue(self.w._break_now_button.isEnabled())
        self.w._break_now_button.click()
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        self.assertFalse(self.w._break_now_button.isEnabled())    # Already on a break.
        self.assertEqual(worker.calls, [("start",)])

    def test_status_line_tracks_countdown_and_snooze(self):
        self.to_reminder()
        self.assertIn("waiting", self.w._break_status.text())
        self.d.snooze_button.click()
        self.assertIn("snoozed", self.w._break_status.text())
        self.run_for(self.SNOOZE * 60 + 1)
        self.d.start_button.click()
        self.assertIn("Break in progress", self.w._break_status.text())
        self.assertIn("02:00", self.w._break_status.text())

    def test_the_away_break_signal_restarts_the_work_timer(self):
        self.start()
        self.run_for(300)
        self.assertGreater(self.c.manager.work_s, 290)
        self.w._on_wellness(snapshot(on_break=True))
        self.assertEqual(self.c.manager.work_s, 0.0)
        self.run_for(30)
        self.w._on_wellness(snapshot(on_break=True))          # Still away: not a second reset.
        self.assertGreater(self.c.manager.work_s, 25)


class StopRestartAndDisconnectTests(BreakWindowCase):
    def test_stopping_monitoring_while_the_reminder_shows_withdraws_it(self):
        self.to_reminder()
        self.w.stop_monitoring()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.state, S.IDLE)
        self.run_for(3600)
        self.assertFalse(self.d.isVisible())

    def test_restart_after_stopping_starts_a_new_interval_and_a_new_worker(self):
        self.to_reminder()
        self.w.stop_monitoring()
        self.start()
        self.assertEqual(len(FakeWorker.instances), 2)
        self.run_for(60)
        self.assertFalse(self.d.isVisible())
        self.run_for(self.INTERVAL * 60)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)

    def test_camera_disconnection_during_a_reminder_withdraws_it_and_reports_the_error(self):
        worker = self.to_reminder()
        worker.fail()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.state, S.IDLE)
        self.assertIn("stopped delivering frames", self.w._detail.text())
        self.assertIsNone(self.w._worker)
        self.run_for(3600)
        self.assertFalse(self.d.isVisible())

    def test_camera_disconnection_during_a_break_lets_the_break_finish(self):
        worker = self.to_reminder()
        self.d.start_button.click()
        self.run_for(30)
        worker.fail()
        self.assertTrue(self.c.break_active)
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        # Monitoring cannot restart until the break is over.
        self.assertFalse(self.w._toggle_button.isEnabled())
        before = len(FakeWorker.instances)
        self.w.start_monitoring()
        self.assertEqual(len(FakeWorker.instances), before)
        self.run_for(self.DURATION * 60)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.assertEqual(worker.calls, [("start",)])           # Nothing sent to the dead worker.
        self.assertTrue(self.w._toggle_button.isEnabled())
        self.start()
        self.assertEqual(self.c.state, S.WORKING)

    def test_stopping_monitoring_during_a_break_keeps_the_break_and_blocks_restart(self):
        self.to_reminder()
        self.d.start_button.click()
        self.w.stop_monitoring()
        self.assertTrue(self.c.break_active)
        self.assertFalse(self.w._toggle_button.isEnabled())
        self.assertIn("break ends", self.w._toggle_button.toolTip())
        self.run_for(self.DURATION * 60 + 1)
        self.assertTrue(self.w._toggle_button.isEnabled())

    def test_each_monitoring_session_gets_its_own_wellness_commands(self):
        first = self.to_reminder()
        self.d.start_button.click()
        self.run_for(self.DURATION * 60 + 1)
        self.d.done_button.click()
        self.w.stop_monitoring()
        second = self.start()
        self.assertIsNot(first, second)
        self.assertEqual(second.calls, [])


class DemoModeWindowTests(BreakWindowCase):
    def test_demo_mode_accelerates_timers_and_labels_them_simulated(self):
        self.start()
        self.w._demo_group.setChecked(True)
        self.assertTrue(self.c.demo)
        self.assertFalse(self.w._wellness_panel._demo_banner.isHidden())
        self.assertIn("faster", self.w._wellness_panel._demo_banner.text())
        self.assertIn("simulated", self.w._break_status.text())
        self.run_for(self.INTERVAL + 1)                        # 10 simulated minutes in 11 real seconds.
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        self.assertFalse(self.d._demo_banner.isHidden())
        self.d.start_button.click()
        self.run_for(self.DURATION + 1)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)

    def test_leaving_demo_mode_restores_real_time(self):
        self.start()
        self.w._demo_group.setChecked(True)
        self.w._demo_group.setChecked(False)
        self.assertFalse(self.c.demo)
        self.assertNotIn("simulated", self.w._break_status.text())
        self.assertTrue(self.d._demo_banner.isHidden())


class SettingsTests(BreakWindowCase):
    def test_new_settings_apply_immediately_and_persist(self):
        self.start()
        self.w.apply_break_settings(BreakSettings(True, 45.0, 3.0, 4.0))
        self.assertEqual(self.c.manager.interval_s, 45 * 60)
        self.assertEqual(self.c.manager.duration_s, 3 * 60)
        self.assertEqual(self.c.manager.snooze_s, 4 * 60)
        self.run_for(self.INTERVAL * 60 + 5)
        self.assertFalse(self.d.isVisible())                   # The 45 minute interval is in force.
        # A fresh window reading the same file (a restart) gets the same values.
        again = load_break_settings(QSettings(self.settings_path, QSettings.IniFormat))
        self.assertEqual(again, BreakSettings(True, 45.0, 3.0, 4.0))

    def test_changed_break_length_is_used_by_the_next_break(self):
        self.w.apply_break_settings(BreakSettings(True, self.INTERVAL, 0.5, self.SNOOZE))
        self.to_reminder()
        self.d.start_button.click()
        self.assertEqual(self.d.countdown_text, "00:30")

    def test_settings_dialog_edits_and_clamps(self):
        dialog = SettingsDialog(self.c.settings, demo=False)
        self.assertEqual(dialog.interval_spin.value(), self.INTERVAL)
        dialog.enabled_checkbox.setChecked(False)
        dialog.interval_spin.setValue(25)
        dialog.duration_spin.setValue(0.25)
        dialog.snooze_spin.setValue(9999)                      # The spin box limits it.
        values = dialog.settings()
        self.assertEqual(values, BreakSettings(False, 25.0, 0.25, config.BREAK_SNOOZE_RANGE_MIN[1]))
        self.assertEqual(dialog.interval_spin.maximum(), config.BREAK_INTERVAL_RANGE_MIN[1])

    def test_settings_dialog_restore_defaults_and_demo_note(self):
        dialog = SettingsDialog(BreakSettings(False, 99.0, 9.0, 9.0), demo=True)
        self.assertFalse(dialog._demo_note.isHidden())
        dialog.buttons.button(dialog.buttons.RestoreDefaults).click()
        self.assertEqual(dialog.settings().interval_min, config.BREAK_INTERVAL_MIN)
        self.assertEqual(dialog.settings().enabled, config.BREAK_REMINDERS_ENABLED)

    def test_the_settings_loaded_at_start_come_from_the_file(self):
        self.assertEqual(self.c.settings, BreakSettings(True, self.INTERVAL, self.DURATION, self.SNOOZE))
        self.assertEqual(self.c.manager.interval_s, self.INTERVAL * 60)

    def test_disabled_reminders_never_show(self):
        self.w.apply_break_settings(BreakSettings(False, self.INTERVAL, self.DURATION, self.SNOOZE))
        self.start()
        self.run_for(3 * 3600)
        self.assertFalse(self.d.isVisible())
        self.assertTrue(self.w._break_now_button.isEnabled())   # Manual breaks still work.


class FullWorkflowSimulationTests(BreakWindowCase):
    """Real wellness monitor, break controller, window, preview and overlay in virtual time."""

    def test_wellness_recovers_gradually_after_a_break_and_the_grass_views_stay_in_step(self):
        # Make the session penalty bite within a few minutes of virtual time.
        patches = [
            mock.patch.object(config, "SESSION_FULL_SCORE_MIN", 2.0),
            mock.patch.object(config, "SESSION_ZERO_SCORE_MIN", 10.0),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

        self.w.set_overlay_visible(True)
        worker = self.start()
        start_t = self.clock.t
        worker.monitor = WellnessMonitor(start_t)
        sim = FrameSim(_ClockedMonitor(worker, self.clock), start=start_t, fps=10)
        dt = 0.1
        log = {"growth": [], "paused": [], "mismatch": 0, "phase": []}
        state = {"i": 0}

        def step(_t):
            self.clock.t = sim.t
            worker.virtual_now = sim.t
            self.c.tick()
            state["i"] += 1
            if state["i"] % 3 == 0:                            # Roughly 3 snapshots per second.
                self.w._on_wellness(worker.monitor.snapshot())
            self.w._tick_growth(dt)
            if self.w._overlay.growth != self.w._grass.growth:
                log["mismatch"] += 1
            log["growth"].append(self.w._grass.growth)
            log["paused"].append(worker.monitor.snapshot().paused)

        sim.run(self.INTERVAL * 60 + 2, bpm=16, on_frame=step)  # Until the reminder appears.
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        growth_before = self.w._grass.growth
        score_before = worker.monitor.snapshot().overall_score
        self.assertGreater(growth_before, 0.3)                  # The long session shows as grass.

        self.d.start_button.click()
        self.assertTrue(worker.monitor.paused)
        index_break = len(log["growth"])
        sim.run(self.DURATION * 60 + 1, bpm=16, on_frame=step)  # The break (frames keep arriving).
        index_resume = len(log["growth"])
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.assertFalse(worker.monitor.paused)
        self.assertEqual(worker.calls, [("start",), ("end", 1.0)])
        held = log["growth"][index_break + 30: index_resume - 5]
        self.assertLess(max(held) - min(held), 0.02)            # Grass is held during the break.

        sim.run(180, bpm=16, on_frame=step)                     # Back at work for three minutes.
        snap = worker.monitor.snapshot()

        self.assertEqual(log["mismatch"], 0)                    # Preview and overlay never differed.
        steps = [abs(b - a) for a, b in zip(log["growth"], log["growth"][1:])]
        self.assertLess(max(steps), 0.01)                       # Never an abrupt change.
        right_after = log["growth"][index_resume + 3]
        self.assertGreater(right_after, growth_before - 0.05)   # It did not vanish at once.
        self.assertLess(self.w._grass.growth, growth_before - 0.25)   # But it recovered.
        self.assertGreater(snap.overall_score, score_before + 5)
        self.assertLess(snap.overall_score, 100.0)               # Never forced to 100.
        self.assertFalse(snap.paused)
        self.assertLess(snap.uninterrupted_s, 4 * 60)


class _ClockedMonitor:
    """Adapter: FrameSim drives ``update(now, face, blinked)`` on the worker's monitor."""

    def __init__(self, worker, clock):
        self.worker, self.clock = worker, clock

    def update(self, now, face_present, blinked):
        self.worker.monitor.update(now, face_present, blinked)


class DialogLayoutTests(unittest.TestCase):
    """Every page of the reminder window fits its contents. Also run with QT_QPA_PLATFORM=xcb."""
    def test_wide_system_fonts_do_not_clip_the_buttons(self):
        """Regression: with DejaVu Sans 12 pt (Ubuntu's default) 'Remind Me Later (5 min)' was cut off."""
        from PyQt5.QtGui import QFont, QFontInfo
        original = _app.font()
        for size in (12, 16):
            font = QFont("DejaVu Sans"); font.setPointSizeF(size)
            if QFontInfo(font).family() != "DejaVu Sans":
                self.skipTest("DejaVu Sans is not installed")
            _app.setFont(font)
            try:
                with self.subTest(size=size):
                    self.test_no_page_has_overlapping_or_clipped_widgets()
                    dialog = BreakDialog()
                    dialog.show_reminder(120, 5.0, 5.0); dialog.present()
                    self.assertGreaterEqual(dialog.width(), 420)
                    dialog.hide_dialog(); dialog.close()
            finally:
                _app.setFont(original)


    def test_no_page_has_overlapping_or_clipped_widgets(self):
        from PyQt5.QtWidgets import QLabel, QProgressBar, QPushButton

        dialog = BreakDialog()
        dialog.set_demo(True, 60.0)
        pages = (
            lambda: dialog.show_reminder(120, 5.0, 5.0),
            lambda: dialog.show_break(300.0, 244.0),
            lambda: dialog.show_completion(False, 0.37),
        )
        try:
            for show in pages:
                show()
                dialog.present()
                _wait_for_stable_size(dialog)
                widgets = [
                    c for c in dialog.findChildren((QLabel, QProgressBar, QPushButton)) if c.isVisible()
                ]
                self.assertGreater(len(widgets), 3)
                problems = []
                for i, a in enumerate(widgets):
                    ra = a.geometry().translated(a.parentWidget().mapTo(dialog, a.pos()) - a.pos())
                    if a.width() < a.minimumSizeHint().width() - 1 and isinstance(a, QPushButton):
                        problems.append(f"button text clipped: {a.text()!r} {a.width()} < {a.minimumSizeHint().width()}")
                    if isinstance(a, QLabel) and not a.wordWrap() and a.height() < a.sizeHint().height() - 1:
                        problems.append(f"clipped: {a.text()!r}")
                    for b in widgets[i + 1:]:
                        rb = b.geometry().translated(b.parentWidget().mapTo(dialog, b.pos()) - b.pos())
                        if ra.intersects(rb):
                            problems.append(f"overlap: {getattr(a, 'text', lambda: 'bar')()!r} / {getattr(b, 'text', lambda: 'bar')()!r}")
                self.assertEqual(problems, [], f"mode {dialog.mode}")
                # The window is inside the screen.
                area = QApplication.primaryScreen().availableGeometry()
                self.assertTrue(area.contains(dialog.geometry().topLeft()) or area.width() < 1000)
        finally:
            dialog.hide_dialog()
            dialog.close()


def _wait_for_stable_size(widget, timeout=3.0):
    deadline = time.monotonic() + timeout
    last, stable = None, 0
    while time.monotonic() < deadline and stable < 20:
        _app.processEvents()
        time.sleep(0.01)
        size = (widget.width(), widget.height())
        stable = stable + 1 if size == last else 0
        last = size


if __name__ == "__main__":
    unittest.main()

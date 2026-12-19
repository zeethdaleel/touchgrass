"""BreakController and the reminder window, driven with a fake clock (offscreen Qt)."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import helpers  # noqa: F401
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])

import config  # noqa: E402
from app.settings import BreakSettings, default_break_settings, load_break_settings, save_break_settings  # noqa: E402
from services.break_manager import BreakState as S  # noqa: E402
from ui.break_controller import BreakController  # noqa: E402
from ui.break_dialog import BreakDialog, format_countdown, format_span  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 5000.0

    def __call__(self):
        return self.t


class ControllerCase(unittest.TestCase):
    INTERVAL, DURATION, SNOOZE = 10.0, 5.0, 2.0       # minutes

    def setUp(self):
        self.clock = FakeClock()
        settings = BreakSettings(True, self.INTERVAL, self.DURATION, self.SNOOZE)
        self.c = BreakController(settings, clock=self.clock)
        self.started, self.finished = [], []
        self.c.break_started.connect(lambda: self.started.append(True))
        self.c.break_finished.connect(lambda credit, completed: self.finished.append((credit, completed)))
        self.states = []
        self.c.state_changed.connect(self.states.append)
        self.d = self.c.dialog

    def tearDown(self):
        self.c.shutdown()

    def run_for(self, seconds, step=1.0):
        """Advance the fake clock, ticking like the Qt timer would."""
        remaining = seconds
        while remaining > 1e-9:
            dt = min(step, remaining)
            self.clock.t += dt
            remaining -= dt
            self.c.tick()

    def begin(self):
        self.assertTrue(self.c.start_session())

    def to_reminder(self):
        self.begin()
        self.run_for(self.INTERVAL * 60 + 1)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)


class ReminderWindowTests(ControllerCase):
    def test_reminder_appears_at_the_interval_and_not_before(self):
        self.begin()
        self.run_for(self.INTERVAL * 60 - 5)
        self.assertFalse(self.d.isVisible())
        self.run_for(10)
        self.assertTrue(self.d.isVisible())
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        self.assertEqual(self.c.state, S.REMINDER)

    def test_reminder_offers_start_break_and_remind_me_later(self):
        self.to_reminder()
        self.assertEqual(self.d.start_button.text(), "Start Break")
        self.assertTrue(self.d.snooze_button.text().startswith("Remind Me Later"))
        self.assertIn("2 min", self.d.snooze_button.text())
        self.assertIn("10 min", self.d._reminder_body.text())
        self.assertIn("5 min", self.d._reminder_body.text())

    def test_the_reminder_is_persistent(self):
        self.to_reminder()
        self.run_for(3600)                                   # An hour of being ignored.
        self.assertTrue(self.d.isVisible())
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)

    def test_only_one_reminder_window_ever_exists(self):
        window = self.d
        self.to_reminder()
        self.d.snooze_button.click()
        self.run_for(self.SNOOZE * 60 + 1)
        self.assertIs(self.c.dialog, window)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        toplevels = [w for w in QApplication.topLevelWidgets() if isinstance(w, BreakDialog) and w.isVisible()]
        self.assertEqual(len(toplevels), 1)

    def test_remind_me_later_hides_it_and_it_returns_after_the_snooze(self):
        self.to_reminder()
        self.d.snooze_button.click()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.d.mode, BreakDialog.MODE_NONE)
        self.assertEqual(self.c.state, S.WORKING)
        self.run_for(self.SNOOZE * 60 - 5)
        self.assertFalse(self.d.isVisible())
        self.assertIn("snoozed", self.c.status_text)
        self.run_for(10)
        self.assertTrue(self.d.isVisible())
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)

    def test_closing_the_reminder_window_counts_as_remind_me_later(self):
        self.to_reminder()
        self.d.close()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.state, S.WORKING)
        self.assertGreater(self.c.manager.snooze_remaining_s, 0)

    def test_escape_dismisses_the_reminder_like_remind_me_later(self):
        from PyQt5.QtCore import QEvent, Qt
        from PyQt5.QtGui import QKeyEvent

        self.to_reminder()
        _app.sendEvent(self.d, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.state, S.WORKING)

    def test_window_flags_keep_it_above_other_windows_and_off_the_taskbar(self):
        from PyQt5.QtCore import Qt

        flags = self.d.windowFlags()
        self.assertTrue(flags & Qt.WindowStaysOnTopHint)
        self.assertTrue(flags & Qt.Tool)
        self.assertTrue(self.d.testAttribute(Qt.WA_ShowWithoutActivating))   # It must not steal keyboard focus.
        self.assertFalse(flags & Qt.WindowTransparentForInput)               # It must accept clicks.

    def test_disabling_reminders_withdraws_a_waiting_reminder(self):
        self.to_reminder()
        self.c.apply_settings(BreakSettings(False, self.INTERVAL, self.DURATION, self.SNOOZE))
        self.assertFalse(self.d.isVisible())
        self.run_for(3600)
        self.assertFalse(self.d.isVisible())
        self.assertIn("off", self.c.status_text)


class BreakCountdownTests(ControllerCase):
    def test_nothing_counts_down_until_start_break_is_pressed(self):
        self.to_reminder()
        self.run_for(120)
        self.assertEqual(self.started, [])
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        self.d.start_button.click()
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        self.assertEqual(self.started, [True])
        self.assertEqual(self.d.countdown_text, "05:00")

    def test_countdown_shows_the_remaining_time(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(75)
        self.assertEqual(self.d.countdown_text, "03:45")
        self.assertIn("03:45", self.c.status_text)
        self.run_for(200)
        self.assertEqual(self.d.countdown_text, "00:25")
        self.assertGreater(self.d._progress.value(), 900)

    def test_completion_message_resume_signal_and_return_to_work(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(self.DURATION * 60 + 2)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.assertTrue(self.d.isVisible())
        self.assertEqual(self.d._complete_title.text(), "Break complete")
        self.assertEqual(self.finished, [(1.0, True)])
        self.assertEqual(self.c.state, S.WORKING)
        self.d.done_button.click()
        self.assertFalse(self.d.isVisible())
        self.run_for(60)
        self.assertEqual(self.finished, [(1.0, True)])       # Reported exactly once.

    def test_break_length_follows_the_setting(self):
        self.c.apply_settings(BreakSettings(True, self.INTERVAL, 0.5, self.SNOOZE))
        self.to_reminder()
        self.d.start_button.click()
        self.assertEqual(self.d.countdown_text, "00:30")
        self.run_for(29)
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        self.run_for(2)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)

    def test_ending_early_reports_partial_credit(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(150)                                    # Half of 5 minutes.
        self.d.end_early_button.click()
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.assertEqual(self.d._complete_title.text(), "Break ended early")
        self.assertIn("50%", self.d._complete_body.text())
        self.assertEqual(len(self.finished), 1)
        credit, completed = self.finished[0]
        self.assertAlmostEqual(credit, 0.5, delta=0.01)
        self.assertFalse(completed)
        self.run_for(30)
        self.assertEqual(len(self.finished), 1)

    def test_no_second_timer_or_second_start_signal(self):
        self.to_reminder()
        self.d.start_button.click()
        self.c.start_break()
        self.c.start_break()
        self.assertEqual(self.started, [True])
        self.run_for(100)
        remaining = self.c.manager.break_remaining_s
        self.c.start_break()                                # Does not restart the countdown.
        self.assertAlmostEqual(self.c.manager.break_remaining_s, remaining, delta=1)
        self.c.snooze()                                     # Nor can a reminder action interfere.
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)

    def test_no_reminder_while_a_break_is_active(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(self.DURATION * 60 - 5)
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        self.assertEqual(self.c.state, S.BREAK)

    def test_closing_the_window_cannot_cancel_a_running_break(self):
        self.to_reminder()
        self.d.start_button.click()
        self.d.close()
        self.assertTrue(self.d.isVisible())
        self.assertEqual(self.c.state, S.BREAK)

    def test_completion_message_hides_itself(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(self.DURATION * 60 + 2)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.d._autohide.timeout.emit()                      # The timer firing, without waiting 20 s.
        self.assertFalse(self.d.isVisible())

    def test_manual_break_before_any_reminder(self):
        self.begin()
        self.run_for(60)
        self.assertTrue(self.c.can_start_break)
        self.c.start_break()
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        self.assertEqual(self.started, [True])


class SessionHandlingTests(ControllerCase):
    def test_stopping_monitoring_withdraws_the_reminder(self):
        self.to_reminder()
        self.c.stop_session()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.state, S.IDLE)
        self.run_for(7200)
        self.assertFalse(self.d.isVisible())

    def test_restart_after_stopping_begins_a_new_interval(self):
        self.to_reminder()
        self.c.stop_session()
        self.begin()
        self.run_for(30)
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.state, S.WORKING)
        self.run_for(self.INTERVAL * 60)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)

    def test_a_running_break_survives_a_stopped_session_and_blocks_a_restart(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(60)
        self.c.stop_session()                                # Camera disconnected, say.
        self.assertTrue(self.c.break_active)
        self.assertEqual(self.d.mode, BreakDialog.MODE_BREAK)
        self.assertFalse(self.c.start_session())
        self.run_for(self.DURATION * 60)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.assertEqual(self.finished, [(1.0, True)])
        self.assertEqual(self.c.state, S.IDLE)
        self.assertTrue(self.c.start_session())

    def test_away_break_cancels_the_reminder_and_resets_the_work_timer(self):
        self.to_reminder()
        self.c.note_away_break()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.manager.work_s, 0.0)

    def test_state_changes_are_reported_once_each(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(self.DURATION * 60 + 2)
        self.assertEqual(self.states, [S.WORKING, S.REMINDER, S.BREAK, S.WORKING])

    def test_shutdown_is_safe_to_repeat_and_closes_the_window(self):
        self.to_reminder()
        self.c.shutdown()
        self.c.shutdown()
        self.assertFalse(self.d.isVisible())


class DemoModeTests(ControllerCase):
    def test_demo_mode_runs_the_whole_workflow_quickly_and_says_so(self):
        self.begin()
        self.c.set_demo(True)
        self.assertFalse(self.d._demo_banner.isHidden())
        self.assertIn("60x", self.d._demo_banner.text())
        self.assertIn("simulated", self.d._demo_banner.text())
        self.run_for(self.INTERVAL + 1)                      # 10 minutes of simulated time in 11 real seconds.
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        self.d.snooze_button.click()
        self.run_for(self.SNOOZE + 1)
        self.assertEqual(self.d.mode, BreakDialog.MODE_REMINDER)
        self.d.start_button.click()
        self.assertIn("simulated", self.c.status_text)
        self.run_for(self.DURATION + 1)
        self.assertEqual(self.d.mode, BreakDialog.MODE_COMPLETE)
        self.assertEqual(self.finished, [(1.0, True)])

    def test_turning_demo_mode_off_restores_real_time_and_hides_the_banner(self):
        self.begin()
        self.c.set_demo(True)
        self.c.set_demo(False)
        self.assertTrue(self.d._demo_banner.isHidden())
        self.assertNotIn("simulated", self.c.status_text)
        self.run_for(60)
        self.assertAlmostEqual(self.c.manager.work_s, 60, delta=1)

    def test_demo_mode_can_start_during_a_break_without_jumping(self):
        self.to_reminder()
        self.d.start_button.click()
        self.run_for(30)
        remaining = self.c.manager.break_remaining_s
        self.c.set_demo(True)
        self.assertAlmostEqual(self.c.manager.break_remaining_s, remaining, delta=1)


class FormatTests(unittest.TestCase):
    def test_countdown_format(self):
        self.assertEqual(format_countdown(300), "05:00")
        self.assertEqual(format_countdown(299.2), "05:00")     # Rounds up: never 00:00 with time left.
        self.assertEqual(format_countdown(0.1), "00:01")
        self.assertEqual(format_countdown(0), "00:00")
        self.assertEqual(format_countdown(-5), "00:00")
        self.assertEqual(format_countdown(3725), "62:05")

    def test_span_format(self):
        self.assertEqual(format_span(5), "5 min")
        self.assertEqual(format_span(0.25), "15 s")
        self.assertEqual(format_span(1.5), "1.5 min")


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "s.ini")

    def tearDown(self):
        self._tmp.cleanup()

    def qs(self):
        return QSettings(self.path, QSettings.IniFormat)

    def test_defaults_come_from_config(self):
        d = load_break_settings(self.qs())
        self.assertEqual(d, default_break_settings())
        self.assertEqual(d.interval_min, config.BREAK_INTERVAL_MIN)

    def test_round_trip_survives_a_restart(self):
        save_break_settings(self.qs(), BreakSettings(False, 45.0, 7.5, 3.0))
        loaded = load_break_settings(self.qs())               # A fresh QSettings object: a new run.
        self.assertEqual(loaded, BreakSettings(False, 45.0, 7.5, 3.0))

    def test_values_are_clamped_to_the_allowed_range(self):
        save_break_settings(self.qs(), BreakSettings(True, 99999.0, 0.0, -4.0))
        loaded = load_break_settings(self.qs())
        self.assertEqual(loaded.interval_min, config.BREAK_INTERVAL_RANGE_MIN[1])
        self.assertEqual(loaded.duration_min, config.BREAK_DURATION_RANGE_MIN[0])
        self.assertEqual(loaded.snooze_min, config.BREAK_SNOOZE_RANGE_MIN[0])

    def test_a_damaged_file_falls_back_to_defaults(self):
        q = self.qs()
        q.beginGroup("breaks")
        q.setValue("interval_min", "not a number")
        q.setValue("duration_min", "nan")
        q.setValue("snooze_min", "inf")
        q.setValue("enabled", "maybe")
        q.endGroup()
        q.sync()
        loaded = load_break_settings(self.qs())
        self.assertEqual(loaded.interval_min, config.BREAK_INTERVAL_MIN)
        self.assertEqual(loaded.duration_min, config.BREAK_DURATION_MIN)
        self.assertEqual(loaded.snooze_min, config.BREAK_SNOOZE_MIN)
        self.assertEqual(loaded.enabled, config.BREAK_REMINDERS_ENABLED)

    def test_text_booleans_from_the_file_are_understood(self):
        for text, expected in (("true", True), ("false", False)):
            q = self.qs()
            q.beginGroup("breaks")
            q.setValue("enabled", text)
            q.endGroup()
            q.sync()
            self.assertEqual(load_break_settings(self.qs()).enabled, expected)

    def test_seconds_properties(self):
        s = BreakSettings(True, 30.0, 5.0, 2.0)
        self.assertEqual((s.interval_s, s.duration_s, s.snooze_s), (1800.0, 300.0, 120.0))


if __name__ == "__main__":
    unittest.main()

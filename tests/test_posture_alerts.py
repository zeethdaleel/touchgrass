"""Posture correction alerts: the state machine (virtual time), the window, and main-window wiring."""
import dataclasses
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import helpers  # noqa: F401
from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])
import config  # noqa: E402
import test_main_window_breaks as base  # noqa: E402
import ui.main_window as main_window_module  # noqa: E402
from app.settings import (  # noqa: E402
    PostureAlertSettings, load_posture_alert_settings, load_posture_baseline,
    save_posture_alert_settings, save_posture_baseline,
)
from posture.alerts import AlertEventKind as K, AlertState, HideReason, PostureAlertManager  # noqa: E402
from posture.status import PostureStatus  # noqa: E402
from posture.tracker import PostureReading, PostureState  # noqa: E402
from test_posture_ui import stamped  # noqa: E402
from ui.posture_alert_controller import PostureAlertController  # noqa: E402
from ui.posture_alert_window import PostureAlertWindow, PostureFigures  # noqa: E402
from ui.settings_dialog import SettingsDialog  # noqa: E402


def manager(**kw):
    args = dict(threshold=1.5, recover_threshold=0.8, sustain_s=6, recover_s=4, cooldown_s=300, snooze_s=600)
    args.update(kw)
    return PostureAlertManager(**args)


class Sim:
    """Drives a manager once a second in virtual time."""

    def __init__(self, m):
        self.m, self.t, self.events = m, 1000.0, []

    def run(self, seconds, deviation, usable=True, blocked=False):
        for _ in range(int(seconds)):
            self.t += 1.0
            self.events += self.m.update(self.t, deviation, usable, blocked)

    def kinds(self):
        return [(e.kind, e.reason) for e in self.events]


SHOWN = (K.SHOWN, "")


class ManagerTests(unittest.TestCase):
    def test_small_deviation_never_alerts(self):
        s = Sim(manager()); s.run(120, 1.3)
        self.assertEqual(s.events, [])

    def test_large_sustained_deviation_alerts_after_the_sustain_time(self):
        s = Sim(manager()); s.run(5, 2.2)
        self.assertEqual(s.events, [])
        s.run(2, 2.2)
        self.assertEqual(s.kinds(), [SHOWN])
        self.assertTrue(s.m.alerting)

    def test_brief_movement_is_ignored(self):
        s = Sim(manager())
        for _ in range(10):
            s.run(4, 2.5); s.run(2, 0.3)       # Out for 4 s, back for 2 s, repeatedly.
        self.assertEqual(s.events, [])

    def test_hysteresis_band_pauses_the_timer(self):
        s = Sim(manager()); s.run(4, 2.0); s.run(20, 1.0)     # Band time does not count...
        self.assertEqual(s.events, [])
        self.assertEqual(s.m.state, AlertState.SUSTAINING)
        s.run(3, 2.0)                                          # ...and does not reset: 3 + 2 s counted.
        self.assertEqual(s.events, [])
        s.run(1, 2.0)                                          # 6 s above the threshold.
        self.assertEqual(s.kinds(), [SHOWN])

    def test_one_spike_then_mild_leaning_does_not_alert(self):
        # Seen live: one reading at the threshold, then 15 s between 1.0 and 1.5.
        s = Sim(manager()); s.run(1, 1.55); s.run(60, 1.2)
        self.assertEqual(s.events, [])

    def test_gaps_between_readings_count_at_most_one_second(self):
        m = manager()
        m.update(0.0, 2.5, True); m.update(30.0, 2.5, True)
        self.assertFalse(m.alerting)
        self.assertLessEqual(m.sustained_s, 1.0)

    def test_flicker_around_threshold_does_not_alert(self):
        s = Sim(manager())
        for _ in range(40):
            s.run(1, 1.6); s.run(1, 0.5)        # Crosses below the recover level every other second.
        self.assertEqual(s.events, [])

    def test_missing_landmarks_never_alert_and_reset_the_timer(self):
        s = Sim(manager()); s.run(5, 2.5)
        s.run(30, None, usable=False)
        s.run(5, 2.5)
        self.assertEqual(s.events, [])
        s.run(5, 2.0, usable=False)
        self.assertEqual(s.events, [])

    def test_auto_dismiss_after_recovery_period(self):
        s = Sim(manager()); s.run(7, 2.5); s.run(3, 0.3)
        self.assertTrue(s.m.alerting)
        s.run(2, 0.3)
        self.assertEqual(s.kinds()[-1], (K.HIDDEN, HideReason.RECOVERED))
        self.assertFalse(s.m.alerting)

    def test_recovery_is_reset_by_moving_away_again(self):
        s = Sim(manager()); s.run(7, 2.5); s.run(3, 0.3); s.run(1, 1.0); s.run(3, 0.3)
        self.assertTrue(s.m.alerting)

    def test_no_repeat_while_the_same_deviation_continues(self):
        s = Sim(manager()); s.run(7, 2.5)
        s.run(10, 2.5); s.m.dismiss(s.t)
        s.events = []; s.run(1200, 2.5)
        self.assertEqual(s.events, [])

    def test_dismiss_then_recover_then_cooldown_then_new_alert(self):
        s = Sim(manager()); s.run(7, 2.5); s.events += s.m.dismiss(s.t)
        s.run(10, 0.3)                          # Genuinely recovered.
        s.events = []; s.run(100, 2.5)          # Slouch again inside the 300 s cooldown.
        self.assertEqual(s.events, [])
        s.run(220, 2.5)
        self.assertEqual(s.kinds(), [SHOWN])

    def test_cooldown_applies_after_auto_dismiss(self):
        s = Sim(manager()); s.run(7, 2.5); s.run(5, 0.3)
        s.events = []; s.run(200, 2.5)
        self.assertEqual(s.events, [])

    def test_snooze_then_alert_returns_if_still_poor(self):
        s = Sim(manager()); s.run(7, 2.5); s.events += s.m.snooze(s.t)
        self.assertEqual(s.kinds()[-1], (K.HIDDEN, HideReason.SNOOZED))
        s.events = []; s.run(590, 2.5)
        self.assertEqual(s.events, [])
        s.run(20, 2.5)
        self.assertEqual(s.kinds(), [SHOWN])

    def test_snooze_without_poor_posture_stays_quiet(self):
        s = Sim(manager()); s.run(7, 2.5); s.m.snooze(s.t)
        s.events = []; s.run(900, 0.3)
        self.assertEqual(s.events, [])

    def test_blocked_hides_the_alert_and_prevents_new_ones(self):
        s = Sim(manager()); s.run(7, 2.5); s.run(1, 2.5, blocked=True)
        self.assertEqual(s.kinds()[-1], (K.HIDDEN, HideReason.BLOCKED))
        s.events = []; s.run(60, 2.5, blocked=True)
        self.assertEqual(s.events, [])

    def test_losing_landmarks_closes_the_alert(self):
        s = Sim(manager()); s.run(7, 2.5); s.run(1, None, usable=False)
        self.assertEqual(s.kinds()[-1], (K.HIDDEN, HideReason.UNAVAILABLE))

    def test_disabled_never_alerts_and_disabling_closes(self):
        s = Sim(manager(enabled=False)); s.run(60, 3.0)
        self.assertEqual(s.events, [])
        s = Sim(manager()); s.run(7, 2.5)
        events = s.m.configure(1.5, 0.8, 6, 4, 300, 600, enabled=False)
        self.assertEqual([(e.kind, e.reason) for e in events], [(K.HIDDEN, HideReason.DISABLED)])

    def test_one_alert_event_only(self):
        s = Sim(manager()); s.run(60, 3.0)
        self.assertEqual(s.kinds().count(SHOWN), 1)

    def test_actions_when_not_alerting_do_nothing(self):
        m = manager()
        self.assertEqual(m.dismiss(1.0), [])
        self.assertEqual(m.snooze(1.0), [])


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.q = QSettings(os.path.join(self.tmp.name, "s.ini"), QSettings.IniFormat)

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_come_from_config(self):
        s = load_posture_alert_settings(self.q)
        self.assertEqual((s.enabled, s.threshold, s.sustain_s, s.recover_s),
                         (config.POSTURE_ALERT_ENABLED, config.POSTURE_ALERT_THRESHOLD,
                          config.POSTURE_ALERT_SUSTAIN_S, config.POSTURE_ALERT_RECOVER_S))
        self.assertTrue(5 <= s.sustain_s <= 8 and 3 <= s.recover_s <= 5)

    def test_round_trip_and_clamping(self):
        save_posture_alert_settings(self.q, PostureAlertSettings(False, 2.0, 7.0, 3.0, 2.0, 4.0))
        self.assertEqual(load_posture_alert_settings(self.q), PostureAlertSettings(False, 2.0, 7.0, 3.0, 2.0, 4.0))
        self.q.setValue("posture_alert/sustain_s", 9999)
        self.q.setValue("posture_alert/threshold", "junk")
        s = load_posture_alert_settings(self.q)
        self.assertEqual(s.sustain_s, config.POSTURE_ALERT_SUSTAIN_RANGE_S[1])
        self.assertEqual(s.threshold, config.POSTURE_ALERT_THRESHOLD)

    def test_settings_dialog_exposes_and_returns_alert_settings(self):
        want = PostureAlertSettings(True, 2.0, 8.0, 5.0, 3.0, 7.0)
        d = SettingsDialog(base.BreakSettings(), alerts=want)
        self.assertEqual(d.alert_settings(), want)
        d.alert_checkbox.setChecked(False)
        self.assertFalse(d.alert_settings().enabled)
        d.alert_sustain_spin.setValue(1)    # Below the minimum: clamped by the spin box.
        self.assertEqual(d.alert_settings().sustain_s, config.POSTURE_ALERT_SUSTAIN_RANGE_S[0])


def status(deviation=0.3, state=PostureState.GOOD, running=True, held=False, score=90.0):
    r = PostureReading(state, score, deviation, "", True, held=held)
    return PostureStatus(reading=r, running=running)


def poor(deviation=2.5):
    return status(deviation, PostureState.SHIFTED)


class ControllerCase(unittest.TestCase):
    def setUp(self):
        self.t = 5000.0
        self.blocked = False
        self.c = PostureAlertController(
            PostureAlertSettings(True, 1.5, 6.0, 4.0, 5.0, 10.0), clock=lambda: self.t,
            blocked=lambda: self.blocked,
        )
        self.c.set_monitoring(True)
        self.visibility = []
        self.c.visibility_changed.connect(self.visibility.append)

    def tearDown(self):
        self.c.shutdown()

    def feed(self, seconds, st):
        for _ in range(int(seconds)):
            self.t += 1.0
            self.c.on_posture(st)


class ControllerTests(ControllerCase):
    def test_alert_window_appears_covers_screens_and_is_one_instance(self):
        self.feed(8, poor())
        w = self.c.window
        self.assertTrue(self.c.alert_visible and w.card.isVisible())
        self.assertEqual(self.visibility, [True])
        screens = QApplication.screens()
        self.assertEqual(len(w.dim_layers), len(screens))
        for layer, screen in zip(w.dim_layers, screens):
            self.assertEqual(layer.geometry(), screen.geometry())
            self.assertTrue(layer.windowFlags() & Qt.WindowStaysOnTopHint)
            self.assertTrue(layer.windowFlags() & Qt.WindowTransparentForInput)
            self.assertTrue(layer.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        self.assertTrue(w.card.windowFlags() & Qt.WindowStaysOnTopHint)
        self.assertFalse(w.card.windowFlags() & Qt.WindowTransparentForInput)  # The card takes clicks...
        self.assertTrue(w.card.windowFlags() & Qt.WindowDoesNotAcceptFocus)     # ...but not keyboard focus.
        self.feed(30, poor())
        self.assertEqual(len(w.dim_layers), len(screens))
        self.assertEqual(self.visibility, [True])

    def test_texts_and_buttons(self):
        self.feed(8, poor())
        card = self.c.window.card
        self.assertEqual(card.title_label.text(), "Time to fix your posture")
        self.assertIn("Sit upright", card.body_label.text())
        self.assertEqual(card.dismiss_button.text(), "Dismiss")
        self.assertIn("Snooze", card.snooze_button.text())

    def test_auto_dismiss_when_upright_again(self):
        self.feed(8, poor()); self.feed(5, status(0.3))
        self.assertFalse(self.c.alert_visible)
        self.assertEqual(self.visibility, [True, False])
        self.assertEqual(self.c.window.dim_layers, [])

    def test_dismiss_button_hides_and_does_not_return_while_slouching(self):
        self.feed(8, poor())
        self.c.window.card.dismiss_button.click()
        self.assertFalse(self.c.alert_visible)
        self.feed(600, poor())
        self.assertFalse(self.c.alert_visible)
        self.assertEqual(self.visibility, [True, False])

    def test_snooze_button_hides_then_returns(self):
        self.feed(8, poor())
        self.c.window.card.snooze_button.click()
        self.assertFalse(self.c.alert_visible)
        self.feed(590, poor()); self.assertFalse(self.c.alert_visible)
        self.feed(30, poor()); self.assertTrue(self.c.alert_visible)

    def test_escape_and_close_dismiss(self):
        self.feed(8, poor())
        self.c.window.card.close()
        self.assertFalse(self.c.alert_visible)

    def test_low_confidence_inputs_never_alert(self):
        for st in (status(2.5, PostureState.UNAVAILABLE, score=None), status(None, PostureState.MEASURING, score=None),
                   status(2.5, PostureState.SHIFTED, held=True), status(2.5, PostureState.SHIFTED, running=False),
                   status(None, PostureState.NOT_CALIBRATED, score=None), status(None, PostureState.MISMATCH, score=None)):
            self.feed(30, st)
        self.assertEqual(self.visibility, [])

    def test_camera_loss_stale_data_closes_the_alert(self):
        self.feed(8, poor())
        self.t += config.POSTURE_ALERT_STALE_S + 1
        self.c.tick()
        self.assertFalse(self.c.alert_visible)

    def test_stopping_monitoring_closes_and_blocks(self):
        self.feed(8, poor())
        self.c.set_monitoring(False)
        self.assertFalse(self.c.alert_visible)
        self.feed(30, poor())
        self.assertFalse(self.c.alert_visible)

    def test_blocked_by_break_hides_and_suppresses(self):
        self.feed(8, poor())
        self.blocked = True
        self.c.tick()
        self.assertFalse(self.c.alert_visible)
        self.feed(30, poor()); self.assertFalse(self.c.alert_visible)

    def test_disabled_setting(self):
        self.c.apply_settings(PostureAlertSettings(False, 1.5, 6.0, 4.0, 5.0, 10.0))
        self.feed(60, poor())
        self.assertEqual(self.visibility, [])

    def test_threshold_setting_applies(self):
        self.c.apply_settings(PostureAlertSettings(True, 3.0, 6.0, 4.0, 5.0, 10.0))
        self.feed(30, poor(2.5)); self.assertFalse(self.c.alert_visible)
        self.feed(10, poor(3.5)); self.assertTrue(self.c.alert_visible)

    def test_shutdown_is_safe_and_repeatable(self):
        self.feed(8, poor())
        self.c.shutdown(); self.c.shutdown()
        self.assertFalse(self.c.alert_visible)
        self.c.tick(); self.c.on_posture(poor())

    def test_fallback_without_dim_layers_shows_only_the_card(self):
        self.c.window.shutdown()
        self.c._window = PostureAlertWindow(dim=False)
        self.c._window.dismiss_clicked.connect(self.c.dismiss)
        self.feed(8, poor())
        self.assertTrue(self.c.alert_visible)
        self.assertEqual(self.c.window.dim_layers, [])
        self.assertTrue(self.c.window.card.isVisible())


class FigureTests(unittest.TestCase):
    def test_slouched_figure_is_more_forward_and_lower_than_upright(self):
        bad, good = PostureFigures.figure_points(True), PostureFigures.figure_points(False)
        self.assertGreater(bad["head"].x(), good["head"].x() + 15)
        self.assertGreater(bad["head"].y(), good["head"].y())
        self.assertEqual(good["head"].x(), good["hip"].x())

    def test_card_renders_with_both_figures_and_is_not_clipped(self):
        w = PostureAlertWindow(dim=False)
        w.card.adjustSize()
        img = w.card.grab().toImage()
        self.assertGreater(img.width(), 600)
        # Both halves of the figure area contain pixels of the stick-figure colours.
        fig = w.card.figures
        pix = fig.grab().toImage()
        half = pix.width() // 2
        def has(x0, x1, rgb):
            return any(pix.pixelColor(x, y).name() == rgb for x in range(x0, x1) for y in range(pix.height()))
        self.assertTrue(has(0, half, "#c2761b"))
        self.assertTrue(has(half, pix.width(), "#3f8f2f"))
        self.assertGreaterEqual(w.card.sizeHint().height(), w.card.minimumSizeHint().height())
        w.shutdown()


class MainWindowAlertTests(base.BreakWindowCase):
    def setUp(self):
        super().setUp()
        self.a = self.w._alert_controller
        self.w.set_overlay_visible(True)

    def feed(self, seconds, st):
        for _ in range(int(seconds)):
            self.clock.t += 1.0
            self.worker.posture_changed.emit(st)
            self.c.tick()

    def test_overlay_hidden_during_alert_and_restored_after(self):
        self.start()
        if self.w._overlay is None:
            self.skipTest("overlay unsupported here")
        self.w._overlay.show()
        self.feed(8, poor())
        self.assertTrue(self.a.alert_visible)
        self.assertFalse(self.w._overlay.isVisible())
        self.assertTrue(self.w._overlay_checkbox.isChecked())     # The choice is untouched.
        self.feed(6, status(0.3))
        self.assertFalse(self.a.alert_visible)
        self.assertTrue(self.w._overlay.isVisible())

    def test_toggling_overlay_during_alert_waits(self):
        self.start(); self.feed(8, poor())
        self.w.set_overlay_visible(False); self.w.set_overlay_visible(True)
        self.assertFalse(self.w._overlay.isVisible())
        self.a.dismiss()
        self.assertTrue(self.w._overlay.isVisible())

    def test_break_reminder_closes_alert_and_blocks_new_ones(self):
        self.start(); self.feed(8, poor())
        self.assertTrue(self.a.alert_visible)
        self.run_for(self.INTERVAL * 60 + 1)
        self.assertEqual(self.d.mode, base.BreakDialog.MODE_REMINDER)
        self.assertFalse(self.a.alert_visible)
        self.feed(30, poor())
        self.assertFalse(self.a.alert_visible)
        self.assertEqual(self.d.mode, base.BreakDialog.MODE_REMINDER)   # The reminder is untouched.

    def test_break_countdown_is_not_interrupted(self):
        self.start(); self.run_for(self.INTERVAL * 60 + 1)
        self.c.start_break()
        self.feed(30, poor())
        self.assertFalse(self.a.alert_visible)
        self.assertEqual(self.d.mode, base.BreakDialog.MODE_BREAK)
        self.assertTrue(self.c.break_active)

    def test_alert_does_not_touch_wellness_or_calibration(self):
        self.w._posture_baseline = stamped()
        save_posture_baseline(self.qsettings, self.w._posture_baseline)
        self.start()
        self.worker.wellness_changed.emit(base.snapshot(growth=0.5))
        before = self.w._snapshot
        self.feed(8, poor())
        self.assertTrue(self.a.alert_visible)
        self.assertIs(self.w._snapshot, before)
        self.assertNotIn(("calibrate",), self.worker.posture_calls)
        self.assertEqual([c for c in self.worker.posture_calls if c[0] != "baseline"], [])
        self.assertEqual(load_posture_baseline(self.qsettings), self.w._posture_baseline)
        self.feed(6, status(0.3))
        self.assertEqual(load_posture_baseline(self.qsettings), self.w._posture_baseline)

    def test_posture_indicator_keeps_updating_during_alert(self):
        self.start(); self.feed(8, poor(2.5))
        self.assertTrue(self.a.alert_visible)
        self.worker.posture_changed.emit(status(0.3, PostureState.RECOVERING))
        self.assertIn("Returning to alignment", self.w._posture_panel.status_label.text())

    def test_camera_disconnect_closes_alert_and_overlay_returns(self):
        worker = self.start()
        self.w._overlay.show()
        self.feed(8, poor())
        worker.fail()
        self.assertFalse(self.a.alert_visible)
        self.assertTrue(self.w._overlay.isVisible())

    def test_stop_monitoring_and_shutdown_close_everything(self):
        self.start(); self.feed(8, poor())
        self.w.stop_monitoring()
        self.assertFalse(self.a.alert_visible)
        self.start(); self.feed(8, poor())
        self.assertTrue(self.a.alert_visible)
        self.w.shutdown()
        self.assertFalse(self.a.alert_visible)
        self.w.shutdown()

    def test_settings_saved_and_applied(self):
        new = PostureAlertSettings(False, 2.0, 7.0, 3.0, 2.0, 4.0)
        self.w.apply_posture_alert_settings(new)
        self.assertEqual(load_posture_alert_settings(self.qsettings), new)
        self.start(); self.feed(60, poor())
        self.assertFalse(self.a.alert_visible)


if __name__ == "__main__":
    unittest.main()

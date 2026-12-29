"""End-to-end wellness scenarios in virtual time (no camera, no Qt)."""

import unittest
from unittest import mock

import helpers
from helpers import FrameSim

import config
from wellness.monitor import WellnessMonitor


class Recorder:
    """Collects the growth and score at every frame."""

    def __init__(self, monitor):
        self.monitor = monitor
        self.growth = []
        self.score = []

    def __call__(self, _t):
        snap = self.monitor.snapshot()
        self.growth.append(snap.growth)
        self.score.append(snap.overall_score)

    def max_step(self, series=None):
        series = self.growth if series is None else series
        return max((abs(b - a) for a, b in zip(series, series[1:])), default=0.0)


def make(start=1000.0):
    monitor = WellnessMonitor(start)
    return monitor, FrameSim(monitor, start=start)


class ScenarioTests(unittest.TestCase):
    def test_fresh_session_starts_calibrating_with_only_session_data(self):
        monitor, sim = make()
        snap = monitor.snapshot()
        self.assertEqual(snap.session_elapsed_s, 0.0)
        self.assertEqual(snap.blink_state, "warming_up")
        sim.run(10, bpm=15)
        snap = monitor.snapshot()
        blink, session, posture = snap.indicators
        self.assertIsNone(posture.score)                     # Not calibrated: not counted.
        self.assertEqual(posture.weight, 0.0)
        self.assertIsNone(blink.score)
        self.assertIn("Calibrating", blink.status)
        self.assertIsNotNone(session.score)
        self.assertIn("Session duration only", snap.basis)
        self.assertEqual(snap.growth, 0.0)

    def test_healthy_blinking_keeps_grass_low(self):
        monitor, sim = make()
        rec = Recorder(monitor)
        sim.run(300, bpm=16, on_frame=rec)
        snap = monitor.snapshot()
        self.assertEqual(snap.blink_state, "normal")
        self.assertGreater(snap.overall_score, 90.0)
        self.assertLess(max(rec.growth), 0.02)
        self.assertEqual(snap.overall_label, "Good")

    def test_low_blink_rate_raises_grass_gradually(self):
        monitor, sim = make()
        sim.run(180, bpm=16)
        rec = Recorder(monitor)
        sim.run(300, bpm=4, on_frame=rec)
        self.assertEqual(monitor.snapshot().blink_state, "sustained_low")
        self.assertLess(rec.max_step(), 0.002)                  # Never jumps between frames.
        self.assertGreater(rec.growth[-1], 0.4)                 # Clearly visible grass...
        self.assertLess(rec.growth[-1], 0.95)                   # ...but not maxed by blinking alone.
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(rec.growth, rec.growth[1:])))  # Monotonic.

    def test_grass_recovers_after_blinking_returns_to_normal(self):
        monitor, sim = make()
        sim.run(180, bpm=16)
        sim.run(300, bpm=4)
        low_growth = monitor.snapshot().growth
        rec = Recorder(monitor)
        sim.run(420, bpm=18, on_frame=rec)
        snap = monitor.snapshot()
        self.assertEqual(snap.blink_state, "normal")
        self.assertLess(rec.max_step(), 0.002)
        self.assertLess(snap.growth, low_growth - 0.3)

    def test_one_missed_blink_does_not_move_the_grass(self):
        monitor, sim = make()
        sim.run(240, bpm=15)
        sim.skip_blink()
        rec = Recorder(monitor)
        sim.run(120, bpm=15, on_frame=rec)
        self.assertLess(max(rec.growth), 0.02)
        self.assertEqual(monitor.snapshot().blink_state, "normal")

    def test_a_long_pause_in_blinking_does_not_max_out_the_grass(self):
        monitor, sim = make()
        sim.run(240, bpm=15)
        rec = Recorder(monitor)
        sim.run(20, bpm=0.5)       # about 20 s without a blink
        sim.run(100, bpm=15, on_frame=rec)
        self.assertLess(max(rec.growth), 0.5)

    def test_temporary_tracking_failure_holds_the_state(self):
        monitor, sim = make()
        sim.run(240, bpm=15)
        before = monitor.snapshot()
        rec = Recorder(monitor)
        sim.run(8, face=False, on_frame=rec)       # Shorter than the hold time.
        snap = monitor.snapshot()
        blink = snap.indicators[0]
        self.assertTrue(blink.held)
        self.assertIsNotNone(blink.score)
        self.assertIn("holding", blink.status)
        self.assertLess(max(rec.growth), 0.02)
        self.assertAlmostEqual(snap.overall_score, before.overall_score, delta=1.0)
        sim.run(60, bpm=15)
        self.assertLess(monitor.snapshot().growth, 0.02)
        self.assertEqual(monitor.snapshot().blink_state, "normal")

    def test_longer_tracking_failure_marks_blink_data_unavailable_not_healthy(self):
        monitor, sim = make()
        sim.run(240, bpm=15)
        sim.run(config.BLINK_HOLD_S + 5, face=False)
        snap = monitor.snapshot()
        blink = snap.indicators[0]
        self.assertIsNone(blink.score)
        self.assertEqual(blink.status, "No face detected")
        self.assertIn("Session duration only", snap.basis)
        self.assertFalse(snap.face_present)

    def test_tracking_failure_while_in_a_bad_state_does_not_improve_the_score(self):
        monitor, sim = make()
        sim.run(180, bpm=16)
        sim.run(240, bpm=3)
        bad = monitor.snapshot()
        self.assertGreater(bad.growth, 0.3)
        rec = Recorder(monitor)
        sim.run(90, face=False, on_frame=rec)
        # Missing data must not read as an improvement.
        self.assertGreaterEqual(min(rec.growth), bad.growth - 0.01)
        self.assertLess(rec.max_step(), 0.002)

    def test_tracking_failure_does_not_cause_maximum_growth(self):
        monitor, sim = make()
        sim.run(180, bpm=16)
        rec = Recorder(monitor)
        sim.run(100, face=False, on_frame=rec)
        sim.run(120, bpm=16, on_frame=rec)
        self.assertLess(max(rec.growth), 0.1)

    def test_face_missing_from_the_start_never_reports_a_blink_rate(self):
        monitor, sim = make()
        sim.run(120, face=False)
        snap = monitor.snapshot()
        self.assertIsNone(snap.blink_rate)
        self.assertIsNone(snap.indicators[0].score)
        self.assertEqual(snap.indicators[0].status, "No face detected")
        self.assertEqual(snap.growth, 0.0)

    def test_prolonged_session_gradually_raises_growth(self):
        monitor, sim = make()
        rec = Recorder(monitor)
        # Healthy blinking for a long session: only the session indicator declines.
        sim.run(120 * 60, bpm=16, on_frame=rec)
        snap = monitor.snapshot()
        self.assertEqual(snap.indicators[1].status, "Long session")
        self.assertAlmostEqual(snap.indicators[1].score, 0.0)
        self.assertGreater(snap.growth, 0.2)
        self.assertLess(snap.growth, 0.6)       # The blink indicator is still good.
        self.assertLess(rec.max_step(), 0.0005)
        self.assertAlmostEqual(snap.session_elapsed_s, 120 * 60, delta=1)

    def test_a_break_resets_the_session_indicator(self):
        monitor, sim = make()
        sim.run(60 * 60, bpm=16)
        self.assertLess(monitor.snapshot().indicators[1].score, 60.0)
        sim.run(config.SESSION_BREAK_ABSENCE_S + 10, face=False)
        self.assertTrue(monitor.snapshot().on_break)
        sim.run(5, bpm=16)
        snap = monitor.snapshot()
        self.assertFalse(snap.on_break)
        self.assertEqual(snap.indicators[1].score, 100.0)
        self.assertLess(snap.uninterrupted_s, 10.0)
        self.assertGreater(snap.session_elapsed_s, 60 * 60)

    def test_new_monitor_after_a_restart_starts_clean(self):
        old, sim = make(start=1000.0)
        sim.run(400, bpm=3)
        self.assertGreater(old.snapshot().session_elapsed_s, 300)
        fresh = WellnessMonitor(2000.0)
        snap = fresh.snapshot()
        self.assertEqual(snap.session_elapsed_s, 0.0)
        self.assertEqual(snap.uninterrupted_s, 0.0)
        self.assertIsNone(snap.blink_rate)
        self.assertEqual(snap.blink_state, "warming_up")
        self.assertEqual(snap.growth, 0.0)

    def test_weights_and_thresholds_are_configurable(self):
        with mock.patch.object(config, "WELLNESS_WEIGHT_BLINK", 1.0), mock.patch.object(config, "WELLNESS_WEIGHT_SESSION", 0.0):
            monitor, sim = make()
            sim.run(240, bpm=3)
            snap = monitor.snapshot()
            self.assertEqual(snap.indicators[0].weight, 1.0)
            self.assertLess(snap.overall_score, 30.0)   # Session time no longer props the score up.

    def test_snapshot_values_are_plain_immutable_data(self):
        monitor, sim = make()
        sim.run(60, bpm=15)
        snap = monitor.snapshot()
        with self.assertRaises(Exception):
            snap.growth = 1.0
        self.assertIsInstance(snap.indicators, tuple)


if __name__ == "__main__":
    unittest.main()

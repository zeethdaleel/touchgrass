"""How a break affects the wellness assessment (virtual time, no camera, no Qt)."""

import unittest

import helpers
from helpers import FrameSim

import config
from wellness.monitor import WellnessMonitor
from wellness.session import SessionTracker


class Rec:
    def __init__(self, monitor):
        self.m, self.growth, self.score = monitor, [], []

    def __call__(self, _t):
        s = self.m.snapshot()
        self.growth.append(s.growth)
        self.score.append(s.overall_score)

    def max_step(self, series=None):
        series = self.growth if series is None else series
        return max((abs(b - a) for a, b in zip(series, series[1:])), default=0.0)


def make(start=1000.0):
    monitor = WellnessMonitor(start)
    return monitor, FrameSim(monitor, start=start)


def long_session(minutes=100, bpm=16):
    """A long, healthy-blinking session: only the session indicator is poor."""
    monitor, sim = make()
    sim.run(minutes * 60, bpm=bpm)
    return monitor, sim


class SessionTrackerBreakTests(unittest.TestCase):
    def test_pause_freezes_uninterrupted_time_and_resume_applies_credit(self):
        s = SessionTracker()
        s.start(0.0)
        s.update(600.0, True)
        s.pause(600.0)
        self.assertTrue(s.paused)
        self.assertAlmostEqual(s.uninterrupted_s(900.0), 600.0)   # A 5 minute break is not work.
        self.assertAlmostEqual(s.elapsed_s(900.0), 900.0)         # The session itself keeps running.
        s.resume(900.0, credit=0.5)
        self.assertFalse(s.paused)
        self.assertAlmostEqual(s.uninterrupted_s(900.0), 300.0)
        self.assertAlmostEqual(s.uninterrupted_s(960.0), 360.0)   # And counts up again from there.

    def test_full_credit_removes_the_uninterrupted_time(self):
        s = SessionTracker()
        s.start(0.0)
        s.pause(1200.0)
        s.resume(1500.0, credit=1.0)
        self.assertAlmostEqual(s.uninterrupted_s(1500.0), 0.0)

    def test_zero_credit_keeps_it_and_credit_is_clamped(self):
        s = SessionTracker()
        s.start(0.0)
        s.pause(1000.0)
        s.resume(1100.0, credit=-3)
        self.assertAlmostEqual(s.uninterrupted_s(1100.0), 1000.0)
        s.pause(1100.0)
        s.resume(1200.0, credit=9)
        self.assertAlmostEqual(s.uninterrupted_s(1200.0), 0.0)

    def test_pause_and_resume_are_safe_when_repeated_or_inactive(self):
        s = SessionTracker()
        s.pause(1.0)                       # No session: ignored.
        s.resume(2.0, 1.0)
        s.start(10.0)
        s.resume(20.0, 1.0)                # Not paused: ignored.
        self.assertAlmostEqual(s.uninterrupted_s(30.0), 20.0)
        s.pause(30.0)
        s.pause(40.0)                      # Second pause does not move the frozen value.
        self.assertAlmostEqual(s.uninterrupted_s(50.0), 20.0)

    def test_a_restarted_session_is_not_paused(self):
        s = SessionTracker()
        s.start(0.0)
        s.pause(10.0)
        s.start(100.0)
        self.assertFalse(s.paused)
        self.assertAlmostEqual(s.uninterrupted_s(130.0), 30.0)


class MonitorBreakTests(unittest.TestCase):
    def test_pause_holds_the_assessment_and_ignores_frames(self):
        monitor, sim = long_session(minutes=60)
        before = monitor.snapshot()
        monitor.pause(sim.t)
        blink_window = monitor._blink.observed_s
        sim.run(120, bpm=3)                 # Frames keep arriving (sparse blinking) during the break.
        held = monitor.snapshot()
        self.assertTrue(monitor.paused)
        self.assertTrue(held.paused)
        self.assertAlmostEqual(held.overall_score, before.overall_score, delta=0.01)
        self.assertAlmostEqual(held.growth, before.growth, delta=0.001)
        self.assertAlmostEqual(held.uninterrupted_s, before.uninterrupted_s, delta=1)
        self.assertEqual(monitor._blink.observed_s, blink_window)       # Blink data untouched.
        self.assertAlmostEqual(held.session_elapsed_s, before.session_elapsed_s + 120, delta=2)

    def test_break_time_does_not_count_as_work(self):
        monitor, sim = long_session(minutes=40)
        before = monitor.snapshot().uninterrupted_s
        monitor.pause(sim.t)
        sim.run(300, face=False)
        monitor.resume(sim.t, credit=0.0)
        sim.run(1, bpm=16)
        self.assertAlmostEqual(monitor.snapshot().uninterrupted_s, before, delta=3)

    def test_completed_break_clears_the_session_penalty_but_not_the_score_at_once(self):
        monitor, sim = long_session(minutes=100)
        poor = monitor.snapshot()
        self.assertEqual(poor.indicators[1].score, 0.0)
        self.assertGreater(poor.growth, 0.3)

        monitor.pause(sim.t)
        sim.run(300, face=False)            # A 5 minute break away from the screen.
        monitor.resume(sim.t, credit=1.0)
        monitor.update(sim.t + 1 / 30, True, False)
        snap = monitor.snapshot()
        self.assertFalse(snap.paused)
        self.assertLess(snap.uninterrupted_s, 0.1)                              # Cleared (one frame has passed).
        self.assertEqual(snap.indicators[1].score, 100.0)                       # The input improved at once...
        self.assertAlmostEqual(snap.overall_score, poor.overall_score, delta=1.0)   # ...the score did not jump.
        self.assertLess(snap.overall_score, 99.0)

    def test_grass_recovers_gradually_after_a_break(self):
        monitor, sim = long_session(minutes=100)
        start_growth = monitor.snapshot().growth
        monitor.pause(sim.t)
        sim.run(300, face=False)
        monitor.resume(sim.t, credit=1.0)
        rec = Rec(monitor)
        sim.run(600, bpm=16, on_frame=rec)
        self.assertLess(rec.max_step(), 0.002)                      # Never an abrupt change.
        self.assertGreater(rec.growth[0], start_growth - 0.01)      # It does not vanish at once.
        self.assertLess(rec.growth[-1], start_growth - 0.2)         # But it does recover.
        self.assertTrue(all(b <= a + 1e-9 for a, b in zip(rec.growth, rec.growth[1:])))

    def test_after_a_long_break_blink_data_must_return_before_the_score_rises(self):
        monitor, sim = long_session(minutes=100)
        before = monitor.snapshot().overall_score
        monitor.pause(sim.t)
        sim.run(300, face=False)
        monitor.resume(sim.t, credit=1.0)
        rec = Rec(monitor)
        sim.run(25, bpm=16, on_frame=rec)                            # Blink rate is calibrating again.
        snap = monitor.snapshot()
        self.assertIsNone(snap.indicators[0].score)
        self.assertIn("cannot rise yet", snap.basis)
        self.assertAlmostEqual(snap.overall_score, before, delta=0.5)   # Held: a gap in data is not an improvement.
        sim.run(120, bpm=16, on_frame=rec)
        self.assertGreater(monitor.snapshot().overall_score, before + 3)
        self.assertEqual(monitor.snapshot().blink_state, "normal")

    def test_a_short_break_keeps_blink_data_so_recovery_starts_sooner(self):
        monitor, sim = long_session(minutes=100)
        before = monitor.snapshot().overall_score
        monitor.pause(sim.t)
        sim.run(20, bpm=16)
        monitor.resume(sim.t, credit=1.0)
        sim.run(30, bpm=16)
        snap = monitor.snapshot()
        self.assertIsNotNone(snap.blink_rate)                         # The window was not lost.
        self.assertGreater(snap.overall_score, before + 3)

    def test_a_break_does_not_set_the_score_to_100_while_blinking_is_poor(self):
        monitor, sim = make()
        sim.run(180, bpm=16)
        sim.run(300, bpm=3)                                           # Sustained low blinking.
        poor = monitor.snapshot()
        self.assertEqual(poor.blink_state, "sustained_low")
        monitor.pause(sim.t)
        sim.run(300, face=False)
        monitor.resume(sim.t, credit=1.0)
        sim.run(240, bpm=3)                                           # Back at the screen, still poor.
        snap = monitor.snapshot()
        self.assertLess(snap.overall_score, 75.0)
        self.assertGreater(snap.growth, 0.25)                         # The blink problem still shows.
        self.assertEqual(snap.blink_state, "sustained_low")           # Blink assessment is unchanged.

    def test_partial_credit_halves_the_penalty(self):
        monitor, sim = long_session(minutes=60)
        before = monitor.snapshot().uninterrupted_s
        monitor.pause(sim.t)
        monitor.resume(sim.t + 100, credit=0.5)
        self.assertAlmostEqual(monitor.snapshot().uninterrupted_s, before / 2, delta=3)

    def test_pause_and_resume_are_idempotent(self):
        monitor, sim = long_session(minutes=30)
        monitor.resume(sim.t, 1.0)                                    # Not paused: nothing happens.
        self.assertGreater(monitor.snapshot().uninterrupted_s, 25 * 60)
        monitor.pause(sim.t)
        frozen = monitor.snapshot().uninterrupted_s
        monitor.pause(sim.t + 50)
        self.assertAlmostEqual(monitor.snapshot().uninterrupted_s, frozen, delta=1)

    def test_blink_rate_logic_is_unchanged_by_breaks(self):
        monitor, sim = make()
        sim.run(120, bpm=15)
        reference, rsim = make()
        rsim.run(120, bpm=15)
        monitor.pause(sim.t)
        monitor.resume(sim.t, 1.0)          # An instant break
        sim.run(120, bpm=15)
        rsim.run(120, bpm=15)
        self.assertAlmostEqual(monitor.snapshot().blink_rate, reference.snapshot().blink_rate, delta=0.6)

    def test_snapshots_are_marked_paused_only_during_the_break(self):
        monitor, sim = make()
        sim.run(10, bpm=15)
        self.assertFalse(monitor.snapshot().paused)
        monitor.pause(sim.t)
        sim.run(2, bpm=15)
        self.assertTrue(monitor.snapshot().paused)
        monitor.resume(sim.t, 1.0)
        self.assertFalse(monitor.snapshot().paused)


if __name__ == "__main__":
    unittest.main()

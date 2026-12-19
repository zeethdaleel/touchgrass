import unittest

import helpers
from helpers import FrameSim

import config
from wellness.blink_rate import BlinkRateTracker, BlinkState


class BlinkRateTests(unittest.TestCase):
    def setUp(self):
        self.tracker = BlinkRateTracker()
        self.sim = FrameSim(self.tracker)

    def test_steady_rate_is_measured_accurately(self):
        self.sim.run(120, bpm=15)
        self.assertAlmostEqual(self.tracker.raw_rate, 15.0, delta=0.5)
        self.assertAlmostEqual(self.tracker.rate, 15.0, delta=0.5)
        self.assertEqual(self.tracker.state, BlinkState.NORMAL)

    def test_other_steady_rates(self):
        for bpm in (6, 10, 20, 30):
            with self.subTest(bpm=bpm):
                tracker = BlinkRateTracker()
                FrameSim(tracker).run(150, bpm=bpm)
                self.assertAlmostEqual(tracker.rate, bpm, delta=bpm * 0.1 + 0.5)

    def test_no_rate_until_enough_tracked_time(self):
        self.sim.run(20, bpm=15)
        self.assertIsNone(self.tracker.rate)
        self.assertEqual(self.tracker.state, BlinkState.WARMING_UP)
        self.assertGreater(self.tracker.warmup_remaining_s, 5)
        self.sim.run(20, bpm=15)  # 40 s in: past the grace period and the minimum observed time
        self.assertIsNotNone(self.tracker.rate)
        self.assertEqual(self.tracker.warmup_remaining_s, 0.0)

    def test_blinks_during_the_grace_period_are_ignored(self):
        t = 1000.0
        self.tracker.update(t, True, False)
        # A burst of "blinks" right after the face is found (unstable landmarks).
        for i in range(1, 60):
            self.tracker.update(t + i * 0.033, True, blinked=(i % 5 == 0))
        self.assertEqual(self.tracker._blinks.__len__(), 0)
        self.assertAlmostEqual(self.tracker.observed_s, 0.0, delta=0.1)

    def test_tracking_gap_does_not_dilute_the_rate(self):
        self.sim.run(90, bpm=15)
        self.sim.run(10, face=False)
        self.sim.run(30, bpm=15)
        self.assertAlmostEqual(self.tracker.raw_rate, 15.0, delta=1.5)
        self.assertIsNotNone(self.tracker.rate)

    def test_long_absence_discards_old_data(self):
        self.sim.run(90, bpm=15)
        self.assertIsNotNone(self.tracker.rate)
        self.sim.run(config.BLINK_RESET_ABSENCE_S + 2, face=False)
        self.assertIsNone(self.tracker.rate)
        self.assertEqual(self.tracker.state, BlinkState.WARMING_UP)
        self.sim.run(10, bpm=15)  # Back in view: must calibrate again.
        self.assertIsNone(self.tracker.rate)

    def test_smoothing_keeps_one_missed_blink_small(self):
        self.sim.run(120, bpm=15)
        before = self.tracker.rate
        self.sim.skip_blink()
        worst = 0.0

        def watch(_t):
            nonlocal worst
            worst = max(worst, abs(self.tracker.rate - before))

        self.sim.run(30, bpm=15, on_frame=watch)
        self.assertLess(worst, 1.5)
        self.assertEqual(self.tracker.state, BlinkState.NORMAL)

    def test_smoothed_rate_changes_gradually_not_in_steps(self):
        self.sim.run(120, bpm=15)
        last = self.tracker.rate
        biggest_step = 0.0

        def watch(_t):
            nonlocal last, biggest_step
            biggest_step = max(biggest_step, abs(self.tracker.rate - last))
            last = self.tracker.rate

        self.sim.run(60, bpm=6, on_frame=watch)
        self.assertLess(biggest_step, 0.1)  # per frame

    def test_sustained_low_detected_after_the_configured_time(self):
        self.sim.run(120, bpm=15)
        t_low = t_sustained = None

        def watch(t):
            nonlocal t_low, t_sustained
            if t_low is None and self.tracker.state == BlinkState.LOW:
                t_low = t
            if t_sustained is None and self.tracker.state == BlinkState.SUSTAINED_LOW:
                t_sustained = t

        self.sim.run(240, bpm=4, on_frame=watch)
        self.assertIsNotNone(t_low, "low rate was never flagged")
        self.assertIsNotNone(t_sustained, "sustained low was never detected")
        self.assertGreaterEqual(t_sustained - t_low, config.BLINK_LOW_SUSTAIN_S - 0.5)
        self.assertEqual(self.tracker.state, BlinkState.SUSTAINED_LOW)

    def test_brief_dip_is_not_sustained(self):
        self.sim.run(120, bpm=15)
        states = set()
        # 15 s without any blink, inside a 60 s window, averages about 11 blinks/min: not low.
        self.sim.run(15, bpm=1, on_frame=lambda t: states.add(self.tracker.state))
        self.sim.run(120, bpm=15, on_frame=lambda t: states.add(self.tracker.state))
        self.assertNotIn(BlinkState.SUSTAINED_LOW, states)

    def test_recovery_needs_the_recover_threshold_for_long_enough(self):
        self.sim.run(120, bpm=15)
        self.sim.run(240, bpm=4)
        self.assertEqual(self.tracker.state, BlinkState.SUSTAINED_LOW)

        # Hovering between the low and recover thresholds does not end the sustained state.
        self.sim.run(90, bpm=10)
        self.assertGreater(self.tracker.rate, config.BLINK_LOW_THRESHOLD)
        self.assertLess(self.tracker.rate, config.BLINK_LOW_RECOVER_THRESHOLD)
        self.assertEqual(self.tracker.state, BlinkState.SUSTAINED_LOW)

        # A genuine recovery ends it, but not before the recover time has passed.
        t_above = t_normal = None

        def watch(t):
            nonlocal t_above, t_normal
            if t_above is None and self.tracker.rate >= config.BLINK_LOW_RECOVER_THRESHOLD:
                t_above = t
            if t_normal is None and self.tracker.state == BlinkState.NORMAL:
                t_normal = t

        self.sim.run(180, bpm=20, on_frame=watch)
        self.assertIsNotNone(t_normal, "never recovered")
        self.assertGreaterEqual(t_normal - t_above, config.BLINK_LOW_RECOVER_S - 0.5)

    def test_tracking_loss_pauses_the_sustained_timer(self):
        self.sim.run(120, bpm=15)
        # Drive the rate low, then stop part-way through the sustain period.
        for _ in range(300):
            self.sim.run(1, bpm=2)
            if self.tracker._low_accum >= 10.0:
                break
        self.assertEqual(self.tracker.state, BlinkState.LOW)
        accumulated = self.tracker._low_accum
        self.assertLess(accumulated, config.BLINK_LOW_SUSTAIN_S)
        # A short tracking loss must not advance the sustained timer.
        self.sim.run(15, face=False)
        self.assertEqual(self.tracker._low_accum, accumulated)
        self.assertEqual(self.tracker.state, BlinkState.LOW)

    def test_long_frame_gap_counts_for_at_most_the_maximum_gap(self):
        self.tracker.update(1000.0, True, False)
        self.tracker.update(1000.0 + config.BLINK_TRACKING_GRACE_S + 0.1, True, False)
        before = self.tracker.observed_s
        self.tracker.update(1000.0 + config.BLINK_TRACKING_GRACE_S + 20.1, True, False)  # a 20 s stall
        self.assertLessEqual(self.tracker.observed_s - before, config.BLINK_MAX_FRAME_GAP_S + 1e-9)

    def test_reset_starts_a_fresh_estimate(self):
        self.sim.run(90, bpm=15)
        self.tracker.reset()
        self.assertIsNone(self.tracker.rate)
        self.assertEqual(self.tracker.observed_s, 0.0)
        self.assertEqual(self.tracker.state, BlinkState.WARMING_UP)


if __name__ == "__main__":
    unittest.main()

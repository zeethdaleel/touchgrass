"""Posture as the third wellness indicator, in virtual time (no camera, no Qt)."""

import random
import unittest
from unittest import mock

import helpers  # noqa: F401
from helpers import FrameSim
from posture_synth import H, W, frame, jittered

import config
from posture.features import PostureBaseline, extract
from posture.tracker import PostureState, PostureTracker
from wellness.monitor import WellnessMonitor


def baseline():
    m = extract(frame())[0]
    return PostureBaseline(m.frame_width, m.frame_height, m.shoulder_tilt, m.head_lateral, m.head_height,
                           m.shoulder_mid_x, m.shoulder_mid_y, m.shoulder_width, samples=30)


SLUMPED = dict(head_height=0.55 - 0.24, mid_y=0.85 + 0.2 * 0.40 * W / H)


class Rig:
    """Blink frames at 30 fps (FrameSim) plus pose results at POSE_FPS into one monitor."""

    def __init__(self, calibrated=True, seed=0):
        self.monitor = WellnessMonitor(1000.0)
        self.tracker = PostureTracker(baseline() if calibrated else None)
        self.rng = random.Random(seed)
        self.posture = {}
        self.body_visible = True
        self.next_pose = 1000.0
        self.sim = FrameSim(self, start=1000.0)
        self.growth, self.scores, self.posture_scores = [], [], []

    def update(self, now, face, blinked):
        if now >= self.next_pose:
            self.next_pose = now + 1.0 / config.POSE_FPS
            m = extract(jittered(self.rng, **self.posture))[0] if self.body_visible else None
            self.tracker.update(now, m)
        self.monitor.update(now, face, blinked, posture=self.tracker.reading(now))
        snap = self.monitor.snapshot()
        self.growth.append(snap.growth)
        self.scores.append(snap.overall_score)
        self.posture_scores.append(snap.indicators[2].score)

    def run(self, seconds, bpm=16, **kwargs):
        self.sim.run(seconds, bpm=bpm, **kwargs)
        return self.monitor.snapshot()

    def max_step(self, series):
        values = [v for v in series if v is not None]
        return max((abs(b - a) for a, b in zip(values, values[1:])), default=0.0)


class WeightTests(unittest.TestCase):
    def test_all_three_indicators_use_48_32_20(self):
        rig = Rig()
        snap = rig.run(120)
        blink, session, posture = snap.indicators
        self.assertIsNotNone(posture.score)
        self.assertAlmostEqual(blink.weight, 0.48)
        self.assertAlmostEqual(session.weight, 0.32)
        self.assertAlmostEqual(posture.weight, 0.20)
        self.assertIn("posture", snap.basis)

    def test_without_calibration_posture_is_excluded_and_blink_session_keep_60_40(self):
        rig = Rig(calibrated=False)
        snap = rig.run(120)
        blink, session, posture = snap.indicators
        self.assertIsNone(posture.score)
        self.assertEqual(posture.status, "Not calibrated")
        self.assertEqual(posture.weight, 0.0)
        self.assertAlmostEqual(blink.weight, 0.6)
        self.assertAlmostEqual(session.weight, 0.4)
        self.assertEqual(snap.basis, "Blink behaviour and session duration")

    def test_without_any_posture_data_the_m4_behaviour_is_unchanged(self):
        monitor = WellnessMonitor(1000.0)
        FrameSim(monitor).run(120, bpm=16)          # update() called without a posture reading.
        snap = monitor.snapshot()
        self.assertIsNone(snap.indicators[2].score)
        self.assertAlmostEqual(snap.indicators[0].weight, 0.6)

    def test_posture_weight_is_configurable(self):
        with mock.patch.object(config, "WELLNESS_WEIGHT_POSTURE", 0.0):
            rig = Rig()
            snap = rig.run(120)
            self.assertEqual(snap.indicators[2].weight, 0.0)
            self.assertAlmostEqual(snap.indicators[0].weight, 0.6)


class EffectTests(unittest.TestCase):
    def test_good_posture_keeps_the_score_high(self):
        rig = Rig()
        snap = rig.run(300)
        self.assertEqual(snap.posture.state, PostureState.GOOD)
        self.assertAlmostEqual(snap.indicators[2].score, 100.0)
        self.assertGreater(snap.overall_score, 95)
        self.assertLess(max(rig.growth), 0.02)

    def test_a_brief_movement_barely_moves_the_score(self):
        rig = Rig()
        rig.run(180)
        before = rig.monitor.snapshot().overall_score
        rig.posture = SLUMPED
        rig.run(4)                                   # Leaning in to read something.
        rig.posture = {}
        rig.run(40)
        lowest = min(s for s in rig.scores[-44 * 30:])
        self.assertGreater(lowest, before - 1.5)
        self.assertLess(max(rig.growth), 0.02)

    def test_a_sustained_deviation_lowers_the_score_gradually(self):
        rig = Rig()
        rig.run(180)
        before = rig.monitor.snapshot().overall_score
        rig.posture = SLUMPED
        start = len(rig.scores)
        snap = rig.run(config.POSTURE_SUSTAIN_S + 60)
        self.assertEqual(snap.posture.state, PostureState.SUSTAINED)
        self.assertLess(snap.indicators[2].score, 50)
        self.assertLess(snap.overall_score, before - 8)
        self.assertLess(rig.max_step(rig.scores[start:]), 0.2)          # Per 1/30 s frame.
        self.assertLess(rig.max_step(rig.growth[start:]), 0.002)

    def test_posture_alone_cannot_max_out_the_grass(self):
        rig = Rig()
        rig.run(180)
        rig.posture = dict(head_height=0.05, mid_y=0.85 + 0.3 * 0.40 * W / H)   # Far off the baseline, still in view.
        snap = rig.run(config.POSTURE_SUSTAIN_S + 120)
        self.assertAlmostEqual(snap.indicators[2].score, 0.0)
        self.assertGreaterEqual(snap.overall_score, 79.0)                    # 100 - 20% at most.
        self.assertLessEqual(snap.growth, 0.1)

    def test_recovery_is_gradual(self):
        rig = Rig()
        rig.run(180)
        rig.posture = SLUMPED
        low = rig.run(config.POSTURE_SUSTAIN_S + 60).overall_score
        rig.posture = {}
        start = len(rig.scores)
        snap = rig.run(90)
        recovery = rig.scores[start:]
        self.assertLess(recovery[30], low + 2)                             # One second later: still low.
        self.assertGreater(snap.overall_score, low + 8)                   # But it does recover.
        self.assertLess(rig.max_step(recovery), 0.2)
        self.assertEqual(snap.posture.state, PostureState.GOOD)

    def test_tracking_loss_is_not_poor_posture(self):
        rig = Rig()
        rig.run(180)
        before = rig.monitor.snapshot()
        rig.body_visible = False
        snap = rig.run(config.POSTURE_HOLD_S + 10)
        self.assertEqual(snap.posture.state, PostureState.UNAVAILABLE)
        self.assertIsNone(snap.indicators[2].score)
        self.assertEqual(snap.indicators[2].weight, 0.0)
        self.assertGreaterEqual(snap.overall_score, before.overall_score - 0.5)   # Not counted against you.

    def test_losing_posture_while_it_was_poor_does_not_improve_the_score_at_once(self):
        rig = Rig()
        rig.run(180)
        rig.posture = SLUMPED
        poor = rig.run(config.POSTURE_SUSTAIN_S + 60).overall_score
        rig.body_visible = False
        snap = rig.run(30)
        self.assertIn("cannot rise yet", snap.basis)
        self.assertLessEqual(snap.overall_score, poor + 0.5)
        # After a limited time the hold is released, so the score is not frozen for good.
        snap = rig.run(config.POSTURE_MISSING_HOLD_S + 60)
        self.assertNotIn("cannot rise yet", snap.basis)
        self.assertGreater(snap.overall_score, poor + 3)

    def test_breaks_hold_the_posture_indicator_too(self):
        rig = Rig()
        rig.run(180)
        rig.posture = SLUMPED
        rig.run(config.POSTURE_SUSTAIN_S + 30)
        held = rig.monitor.snapshot()
        rig.monitor.pause(rig.sim.t)
        rig.posture = {}
        rig.run(60)
        self.assertTrue(rig.monitor.snapshot().paused)
        self.assertAlmostEqual(rig.monitor.snapshot().overall_score, held.overall_score, delta=0.01)


if __name__ == "__main__":
    unittest.main()

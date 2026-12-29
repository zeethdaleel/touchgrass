"""Posture measurement, calibration and live tracking with synthetic landmark sequences."""

import math
import random
import unittest
from unittest import mock

import helpers  # noqa: F401
from posture_synth import H, W, frame, jittered

import config
from posture.calibration import CalibrationOutcome, CalibrationSession
from posture.features import (
    LEFT_SHOULDER,
    PoseFrame,
    PostureBaseline,
    deviations,
    extract,
    normalised,
)
from posture.tracker import PostureState, PostureTracker

FPS = config.POSE_FPS


def measure(**kwargs):
    m, reason = extract(frame(**kwargs))
    assert m is not None, reason
    return m


def baseline(**kwargs):
    m = measure(**kwargs)
    return PostureBaseline(m.frame_width, m.frame_height, m.shoulder_tilt, m.head_lateral, m.head_height,
                           m.shoulder_mid_x, m.shoulder_mid_y, m.shoulder_width, samples=30)


class ExtractionTests(unittest.TestCase):
    def test_measures_are_recovered_exactly(self):
        m = measure(tilt=4.0, head_lateral=0.1, head_height=0.6, mid_x=0.45, mid_y=0.8, width=0.35)
        self.assertAlmostEqual(m.shoulder_tilt, 4.0, places=6)
        self.assertAlmostEqual(m.head_lateral, 0.1, places=6)
        self.assertAlmostEqual(m.head_height, 0.6, places=6)
        self.assertAlmostEqual(m.shoulder_mid_x, 0.45, places=6)
        self.assertAlmostEqual(m.shoulder_mid_y, 0.8, places=6)
        self.assertAlmostEqual(m.shoulder_width, 0.35, places=6)
        self.assertEqual((m.frame_width, m.frame_height), (W, H))

    def test_mirrored_and_unmirrored_frames_give_the_same_measures(self):
        a = measure(tilt=-3.0, head_lateral=-0.05, mirrored=True)
        b = measure(tilt=-3.0, head_lateral=-0.05, mirrored=False)
        for field in ("shoulder_tilt", "head_lateral", "head_height", "shoulder_width"):
            self.assertAlmostEqual(getattr(a, field), getattr(b, field), places=6)

    def test_head_height_is_relative_to_shoulder_width_so_distance_matters_less(self):
        near = measure(head_height=0.55, width=0.5)
        far = measure(head_height=0.55, width=0.3)
        self.assertAlmostEqual(near.head_height, far.head_height, places=6)

    def test_low_visibility_is_rejected(self):
        m, reason = extract(frame(visibility=0.3))
        self.assertIsNone(m)
        self.assertIn("visible", reason)
        m, _ = extract(frame(**{"vis_11": 0.2}))           # Just one shoulder poorly visible.
        self.assertIsNone(m)

    def test_missing_landmarks_are_rejected(self):
        f = frame()
        partial = PoseFrame(f.width, f.height, {k: v for k, v in f.landmarks.items() if k != LEFT_SHOULDER})
        self.assertEqual(extract(partial)[0], None)

    def test_shoulders_below_the_frame_are_rejected_but_the_bottom_edge_is_fine(self):
        self.assertIsNotNone(extract(frame(mid_y=1.0))[0])
        self.assertIsNone(extract(frame(mid_y=1.12))[0])

    def test_shoulders_too_narrow_are_rejected(self):
        m, reason = extract(frame(width=0.05))
        self.assertIsNone(m)
        self.assertIn("narrow", reason)

    def test_non_finite_values_are_rejected(self):
        f = frame()
        bad = dict(f.landmarks)
        bad[LEFT_SHOULDER] = (float("nan"), 0.5, 0.0, 0.9)
        self.assertIsNone(extract(PoseFrame(f.width, f.height, bad))[0])
        self.assertIsNone(extract(PoseFrame(0, 0, f.landmarks))[0])

    def test_deviations_from_a_baseline(self):
        b = baseline()
        d = deviations(measure(tilt=6.0, head_height=0.43, mid_y=0.85 + 0.08 * 0.4 * W / H, width=0.46), b)
        self.assertAlmostEqual(d["shoulder_tilt"], 6.0, places=5)
        self.assertAlmostEqual(d["head_height"], -0.12, places=5)
        self.assertAlmostEqual(d["torso_drop"], 0.08, places=5)
        self.assertAlmostEqual(d["torso_scale"], 0.15, places=5)
        units = normalised(d)
        self.assertAlmostEqual(units["shoulder_tilt"], 1.0, places=5)
        self.assertAlmostEqual(units["torso_scale"], 1.0, places=5)


def run_calibration(make, seconds=None, fps=FPS, start=100.0):
    session = CalibrationSession(start)
    seconds = config.POSTURE_CALIBRATION_S if seconds is None else seconds
    t = start
    for i in range(int(seconds * fps) + 1):
        t = start + i / fps
        f = make(i)
        session.add(t, None if f is None else extract(f)[0])
    return session, session.finish()


class CalibrationTests(unittest.TestCase):
    def test_a_steady_sitter_gets_a_median_baseline(self):
        rng = random.Random(1)
        session, result = run_calibration(lambda i: jittered(rng, tilt=2.0, head_height=0.6))
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.outcome, CalibrationOutcome.SUCCESS)
        self.assertAlmostEqual(result.baseline.shoulder_tilt, 2.0, delta=0.5)
        self.assertAlmostEqual(result.baseline.head_height, 0.6, delta=0.01)
        self.assertEqual(result.baseline.samples, result.valid_frames)
        self.assertGreaterEqual(result.valid_frames, config.POSTURE_CALIBRATION_MIN_FRAMES)
        self.assertTrue(result.baseline.created)

    def test_the_median_ignores_a_few_wild_frames(self):
        rng = random.Random(2)
        session, result = run_calibration(lambda i: frame(tilt=25.0) if i in (5, 17) else jittered(rng))
        self.assertTrue(result.ok, result.message)
        self.assertAlmostEqual(result.baseline.shoulder_tilt, 0.0, delta=0.6)

    def test_body_not_visible_is_rejected(self):
        session, result = run_calibration(lambda i: None)
        self.assertEqual(result.outcome, CalibrationOutcome.NOT_VISIBLE)
        self.assertIsNone(result.baseline)
        self.assertIn("shoulders", result.message)

    def test_too_few_usable_frames_is_rejected(self):
        rng = random.Random(3)
        session, result = run_calibration(lambda i: jittered(rng) if i % 3 == 0 else frame(visibility=0.2))
        self.assertEqual(result.outcome, CalibrationOutcome.NOT_VISIBLE)

    def test_a_slow_pose_rate_with_few_frames_is_rejected(self):
        rng = random.Random(4)
        session, result = run_calibration(lambda i: jittered(rng), fps=1.5)
        self.assertEqual(result.outcome, CalibrationOutcome.NOT_VISIBLE)

    def test_moving_during_calibration_is_rejected(self):
        rng = random.Random(5)
        session, result = run_calibration(lambda i: jittered(rng, amount=6.0))
        self.assertEqual(result.outcome, CalibrationOutcome.MOVED)
        self.assertIn("moved", result.message)

    def test_a_shift_halfway_through_is_rejected(self):
        rng = random.Random(6)
        session, result = run_calibration(lambda i: jittered(rng, head_height=0.55 if i < 15 else 0.35))
        self.assertEqual(result.outcome, CalibrationOutcome.MOVED)

    def test_progress_cancel_and_single_result(self):
        session = CalibrationSession(10.0)
        self.assertEqual(session.progress(10.0), 0.0)
        self.assertAlmostEqual(session.progress(10.0 + config.POSTURE_CALIBRATION_S / 2), 0.5)
        self.assertEqual(session.progress(1000.0), 1.0)
        result = session.cancel()
        self.assertEqual(result.outcome, CalibrationOutcome.CANCELLED)
        self.assertIs(session.finish(), result)              # A result is final.
        self.assertTrue(session.finished)
        self.assertEqual(CalibrationSession(0.0).cancel(interrupted=True).outcome, CalibrationOutcome.INTERRUPTED)

    def test_frames_after_the_capture_window_are_ignored(self):
        session = CalibrationSession(0.0)
        session.add(config.POSTURE_CALIBRATION_S + 1, extract(frame())[0])
        self.assertEqual(session.total_frames, 0)


class Sim:
    """Feeds a tracker at the pose rate."""

    def __init__(self, tracker, t=1000.0, seed=0):
        self.tracker, self.t, self.rng = tracker, t, random.Random(seed)
        self.readings = []

    def run(self, seconds, lost=False, **posture):
        for _ in range(int(round(seconds * FPS))):
            self.t += 1.0 / FPS
            m = None if lost else extract(jittered(self.rng, **posture))[0]
            self.tracker.update(self.t, m)
            self.readings.append(self.tracker.reading(self.t))
        return self.tracker.reading(self.t)


def slumped():
    """Head well down and shoulders lower: about 2 tolerance units from the default baseline."""
    return dict(head_height=0.55 - 0.24, mid_y=0.85 + 0.2 * 0.40 * W / H)


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tracker = PostureTracker(baseline())
        self.sim = Sim(self.tracker)

    def test_without_a_baseline_posture_is_not_calibrated_and_not_scored(self):
        tracker = PostureTracker(None)
        sim = Sim(tracker)
        reading = sim.run(10)
        self.assertEqual(reading.state, PostureState.NOT_CALIBRATED)
        self.assertIsNone(reading.score)
        self.assertFalse(reading.calibrated)

    def test_good_alignment(self):
        reading = self.sim.run(10)
        self.assertEqual(reading.state, PostureState.GOOD)
        self.assertAlmostEqual(reading.score, 100.0)
        self.assertLess(reading.deviation, config.POSTURE_DEVIATION_THRESHOLD)
        self.assertEqual(reading.detail, "Close to your baseline")

    def test_needs_a_few_samples_first(self):
        self.tracker.update(1.0, extract(frame())[0])
        self.assertEqual(self.tracker.reading(1.0).state, PostureState.MEASURING)
        self.assertIsNone(self.tracker.reading(1.0).score)

    def test_a_single_odd_frame_changes_nothing(self):
        self.sim.run(10)
        self.tracker.update(self.sim.t + 0.2, extract(frame(tilt=30, head_height=0.1))[0])
        reading = self.tracker.reading(self.sim.t + 0.2)
        self.assertEqual(reading.state, PostureState.GOOD)
        self.assertAlmostEqual(reading.score, 100.0)

    def test_a_brief_movement_costs_little_and_recovers(self):
        self.sim.run(10)
        shifted = self.sim.run(3, **slumped())
        self.assertIn(shifted.state, (PostureState.SHIFTED, PostureState.GOOD))
        self.assertGreater(min(r.score for r in self.sim.readings if r.score is not None), 90.0)       # A small, bounded cost.
        after = self.sim.run(15)
        self.assertEqual(after.state, PostureState.GOOD)
        self.assertAlmostEqual(after.score, 100.0)

    def test_a_short_deviation_is_not_sustained_and_its_cost_is_capped(self):
        self.sim.run(10)
        reading = self.sim.run(config.POSTURE_SUSTAIN_S - 8, **slumped())
        self.assertEqual(reading.state, PostureState.SHIFTED)
        self.assertGreaterEqual(min(r.score for r in self.sim.readings if r.score is not None), 100 - 30 - 1e-6)

    def test_sustained_deviation_is_detected_after_the_sustain_time(self):
        self.sim.run(10)
        start = len(self.sim.readings)
        reading = self.sim.run(config.POSTURE_SUSTAIN_S + 20, **slumped())
        self.assertEqual(reading.state, PostureState.SUSTAINED)
        states = [r.state for r in self.sim.readings[start:]]
        first = states.index(PostureState.SUSTAINED) / FPS
        self.assertGreaterEqual(first, config.POSTURE_SUSTAIN_S - 1)
        self.assertLess(reading.score, 50.0)
        self.assertIn("lower", reading.detail)

    def test_the_score_changes_gradually(self):
        self.sim.run(10)
        self.sim.run(config.POSTURE_SUSTAIN_S + 30, **slumped())
        self.sim.run(40)
        scores = [r.score for r in self.sim.readings if r.score is not None]
        steps = [abs(b - a) for a, b in zip(scores, scores[1:])]
        per_step_limit = 100.0 / min(config.POSTURE_SUSTAIN_S, config.POSTURE_RECOVER_S) / FPS
        self.assertLessEqual(max(steps), per_step_limit + 1e-6)

    def test_recovery_toward_the_baseline_is_gradual_and_complete(self):
        self.sim.run(10)
        low = self.sim.run(config.POSTURE_SUSTAIN_S + 30, **slumped()).score
        start = len(self.sim.readings)
        self.sim.run(config.POSTURE_RECOVER_S + 10)
        recovery = self.sim.readings[start:]
        self.assertIn(PostureState.RECOVERING, [r.state for r in recovery])
        self.assertEqual(recovery[-1].state, PostureState.GOOD)
        self.assertAlmostEqual(recovery[-1].score, 100.0)
        self.assertLess(recovery[5].score, 100.0)                    # Not an instant jump back.
        self.assertGreater(recovery[5].score, low)

    def test_ordinary_small_movement_stays_good(self):
        reading = self.sim.run(120)
        self.assertEqual(reading.state, PostureState.GOOD)
        self.assertGreater(min(r.score for r in self.sim.readings if r.score is not None), 99.0)

    def test_a_brief_tracking_loss_holds_the_reading(self):
        self.sim.run(config.POSTURE_SUSTAIN_S + 15, **slumped())
        before = self.tracker.reading(self.sim.t)
        held = self.sim.run(config.POSTURE_HOLD_S - 1, lost=True)
        self.assertEqual(held.state, before.state)
        self.assertAlmostEqual(held.score, before.score)
        self.assertTrue(held.held)

    def test_a_longer_loss_is_unavailable_not_poor(self):
        self.sim.run(10)
        reading = self.sim.run(config.POSTURE_HOLD_S + 3, lost=True)
        self.assertEqual(reading.state, PostureState.UNAVAILABLE)
        self.assertIsNone(reading.score)
        self.assertIsNone(reading.deviation)

    def test_tracking_loss_does_not_advance_the_sustained_timer(self):
        self.sim.run(10)
        self.sim.run(config.POSTURE_SUSTAIN_S - 10, **slumped())
        self.sim.run(config.POSTURE_HOLD_S + 20, lost=True)               # Long gap, below the reset time.
        reading = self.sim.run(3, **slumped())
        self.assertEqual(reading.state, PostureState.SHIFTED)             # 23 s out, not 50 s.

    def test_a_very_long_absence_starts_afresh(self):
        self.sim.run(config.POSTURE_SUSTAIN_S + 20, **slumped())
        self.sim.run(config.POSTURE_RESET_S + 5, lost=True)
        reading = self.sim.run(5)
        self.assertEqual(reading.state, PostureState.GOOD)
        self.assertAlmostEqual(reading.score, 100.0)

    def test_a_different_camera_resolution_needs_recalibration(self):
        tracker = PostureTracker(baseline())
        tracker.update(1.0, extract(frame(w=1280, h=720))[0])
        reading = tracker.reading(1.0)
        self.assertEqual(reading.state, PostureState.MISMATCH)
        self.assertIsNone(reading.score)

    def test_a_new_baseline_starts_afresh_and_clearing_it_stops_scoring(self):
        self.sim.run(config.POSTURE_SUSTAIN_S + 20, **slumped())
        self.tracker.set_baseline(baseline(**slumped()))                  # Recalibrated in the new position.
        reading = self.sim.run(5, **slumped())
        self.assertEqual(reading.state, PostureState.GOOD)
        self.tracker.set_baseline(None)
        self.assertEqual(self.tracker.reading(self.sim.t).state, PostureState.NOT_CALIBRATED)

    def test_disabled(self):
        tracker = PostureTracker(baseline(), enabled=False)
        self.assertEqual(Sim(tracker).run(5).state, PostureState.DISABLED)

    def test_each_kind_of_deviation_is_detected_and_described(self):
        cases = {
            "Shoulders tilted": dict(tilt=14.0),
            "Head leaning to one side": dict(head_lateral=0.3),
            "Leaning sideways": dict(mid_x=0.5 + 0.6 * 0.4),
            "Leaning closer to the screen": dict(width=0.40 * 1.4),
            "Leaning back from the screen": dict(width=0.40 * 0.65),
        }
        for words, posture in cases.items():
            with self.subTest(words):
                tracker = PostureTracker(baseline())
                reading = Sim(tracker).run(8, **posture)
                self.assertGreater(reading.deviation, config.POSTURE_DEVIATION_THRESHOLD)
                self.assertIn(words, reading.detail)

    def test_thresholds_are_configurable(self):
        with mock.patch.dict(config.POSTURE_TOLERANCE, {"head_height": 1.0, "torso_drop": 1.0}):
            tracker = PostureTracker(baseline())
            reading = Sim(tracker).run(config.POSTURE_SUSTAIN_S + 10, **slumped())
            self.assertEqual(reading.state, PostureState.GOOD)


if __name__ == "__main__":
    unittest.main()

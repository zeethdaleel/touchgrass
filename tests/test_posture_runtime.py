"""Pose thread, posture runtime and the camera worker, with a fake pose detector (no model needed)."""

import os
import random
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import helpers  # noqa: F401
from posture_synth import frame, jittered
from PyQt5.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])

import numpy as np  # noqa: E402

import config  # noqa: E402
import test_worker as worker_tests  # noqa: E402
from camera import camera_worker  # noqa: E402
from camera.camera_worker import CameraWorker  # noqa: E402
from camera.pose import PoseInitError, PoseThread  # noqa: E402
from camera.posture_runtime import PostureRuntime  # noqa: E402
from posture.calibration import CalibrationOutcome  # noqa: E402
from posture.tracker import PostureState  # noqa: E402

RGB = np.zeros((480, 640, 3), dtype=np.uint8)


class FakePoseDetector:
    """Returns synthetic landmarks. ``script(n)`` gives frame kwargs, or None for 'no person'."""

    instances = []

    def __init__(self, script=None, delay=0.0, seed=0):
        self.script = script or (lambda n: {})
        self.delay = delay
        self.rng = random.Random(seed)
        self.calls = 0
        self.closed = False
        self.thread = None
        FakePoseDetector.instances.append(self)

    def detect(self, rgb, timestamp_ms):
        self.thread = threading.current_thread().name
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        kwargs = self.script(self.calls)
        return None if kwargs is None else jittered(self.rng, **kwargs)

    def close(self):
        self.closed = True


def drive(runtime, seconds, fps=30.0, now=None):
    """Feed frames for ``seconds`` of real time. Returns calibration results seen."""
    finished = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        t = time.monotonic()
        runtime.on_frame(RGB, t)
        finished += runtime.poll(t)
        time.sleep(1.0 / fps)
    return finished


class PoseThreadTests(unittest.TestCase):
    def test_runs_at_the_configured_rate_on_its_own_thread(self):
        detector = FakePoseDetector()
        thread = PoseThread(lambda: detector, fps=5.0)
        thread.start()
        self.assertTrue(thread.wait_ready())
        submitted = 0
        end = time.monotonic() + 2.0
        while time.monotonic() < end:
            submitted += thread.submit(RGB, time.monotonic())
            time.sleep(1 / 30)
        time.sleep(0.2)
        results = thread.results()
        thread.stop()
        self.assertTrue(9 <= submitted <= 11, submitted)             # About 5 per second, not 30.
        self.assertEqual(len(results), detector.calls)
        self.assertEqual(detector.thread, "pose")
        self.assertTrue(detector.closed)
        self.assertTrue(all(r.measurement is not None for r in results))

    def test_frames_are_copied_so_the_worker_can_keep_drawing(self):
        seen = []

        class Grab(FakePoseDetector):
            def detect(self, rgb, ts):
                time.sleep(0.05)
                seen.append(int(rgb[0, 0, 0]))
                return super().detect(rgb, ts)

        thread = PoseThread(lambda: Grab(), fps=5.0)
        thread.start()
        thread.wait_ready()
        image = np.zeros((10, 10, 3), dtype=np.uint8)
        thread.submit(image, time.monotonic())
        image[0, 0, 0] = 255                                         # The worker draws on its frame.
        time.sleep(0.3)
        thread.stop()
        self.assertEqual(seen, [0])

    def test_a_missing_model_is_reported_not_raised(self):
        def broken():
            raise PoseInitError("Pose model not found. Run: python scripts/download_model.py")

        thread = PoseThread(broken)
        thread.start()
        self.assertFalse(thread.wait_ready())
        self.assertIn("Pose model not found", thread.error)
        self.assertFalse(thread.submit(RGB, time.monotonic()))
        thread.stop()

    def test_a_detector_error_on_one_frame_is_survived(self):
        class Flaky(FakePoseDetector):
            def detect(self, rgb, ts):
                if self.calls == 0:
                    self.calls += 1
                    raise RuntimeError("boom")
                return super().detect(rgb, ts)

        thread = PoseThread(lambda: Flaky(), fps=20.0)
        thread.start()
        thread.wait_ready()
        for _ in range(10):
            thread.submit(RGB, time.monotonic())
            time.sleep(0.06)
        results = thread.results()
        thread.stop()
        self.assertIn("pose error", results[0].reason)
        self.assertIsNotNone(results[-1].measurement)

    def test_the_real_pose_model_loads_and_runs_on_a_frame(self):
        if not config.POSE_LANDMARKER_MODEL_PATH.is_file():
            self.skipTest("pose model not downloaded")
        from camera.pose import PoseLandmarkDetector

        detector = PoseLandmarkDetector()
        try:
            self.assertIsNone(detector.detect(RGB, 0))                  # An empty frame: no person.
        finally:
            detector.close()


class RuntimeCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.duration = mock.patch.object(config, "POSTURE_CALIBRATION_S", 1.5)
        self.min_frames = mock.patch.object(config, "POSTURE_CALIBRATION_MIN_FRAMES", 5)
        self.fps = mock.patch.object(config, "POSE_FPS", 10.0)
        for patch in (self.duration, self.min_frames, self.fps):
            patch.start()

    def tearDown(self):
        for patch in (self.duration, self.min_frames, self.fps):
            patch.stop()

    def make(self, script=None):
        runtime = PostureRuntime(lambda: FakePoseDetector(script), enabled=True)
        runtime.start()
        runtime._thread.wait_ready()
        self.addCleanup(runtime.stop)
        return runtime

    def test_successful_calibration_sets_the_baseline_and_monitoring_starts(self):
        runtime = self.make()
        self.assertEqual(runtime.reading(time.monotonic()).state, PostureState.NOT_CALIBRATED)
        self.assertTrue(runtime.start_calibration(time.monotonic()))
        status = None
        finished = []
        end = time.monotonic() + 2.5
        while time.monotonic() < end and not finished:
            finished += drive(runtime, 0.2)
            if runtime.calibrating:
                status = runtime.status(time.monotonic())
        self.assertEqual(len(finished), 1)
        self.assertTrue(finished[0].ok, finished[0].message)
        self.assertGreater(status.calibration_progress, 0.0)
        self.assertTrue(status.calibrating)
        drive(runtime, 0.8)
        reading = runtime.reading(time.monotonic())
        self.assertEqual(reading.state, PostureState.GOOD)
        self.assertAlmostEqual(reading.score, 100.0)

    def test_calibration_with_the_body_out_of_view_is_rejected(self):
        runtime = self.make(script=lambda n: None)
        runtime.start_calibration(time.monotonic())
        finished = drive(runtime, 2.0)
        self.assertEqual(finished[0].outcome, CalibrationOutcome.NOT_VISIBLE)
        self.assertEqual(runtime.reading(time.monotonic()).state, PostureState.NOT_CALIBRATED)

    def test_calibration_with_movement_is_rejected_and_the_old_baseline_kept(self):
        runtime = self.make()
        runtime.start_calibration(time.monotonic())
        self.assertTrue(drive(runtime, 2.0)[0].ok)
        runtime._thread._factory = None                    # The running detector is replaced below.
        runtime._thread.stop()
        runtime._thread = PoseThread(lambda: FakePoseDetector(lambda n: {"head_height": 0.55 if n % 2 else 0.25}))
        runtime._thread.start()
        runtime._thread.wait_ready()
        runtime.start_calibration(time.monotonic())
        result = drive(runtime, 2.0)[0]
        self.assertEqual(result.outcome, CalibrationOutcome.MOVED)
        self.assertIsNotNone(runtime._tracker.baseline)    # The earlier calibration is still used.

    def test_a_second_request_does_not_restart_a_running_calibration(self):
        runtime = self.make()
        runtime.start_calibration(time.monotonic())
        first = runtime._calibration
        drive(runtime, 0.5)
        self.assertTrue(runtime.start_calibration(time.monotonic()))
        self.assertIs(runtime._calibration, first)
        self.assertTrue(drive(runtime, 1.5)[0].ok)

    def test_cancel_and_stop_during_calibration(self):
        runtime = self.make()
        runtime.start_calibration(time.monotonic())
        drive(runtime, 0.3)
        self.assertEqual(runtime.cancel_calibration().outcome, CalibrationOutcome.CANCELLED)
        self.assertFalse(runtime.calibrating)
        self.assertIsNone(runtime.cancel_calibration())
        runtime.start_calibration(time.monotonic())
        self.assertEqual(runtime.stop().outcome, CalibrationOutcome.INTERRUPTED)

    def test_calibration_is_refused_when_pose_is_unavailable(self):
        runtime = PostureRuntime(lambda: (_ for _ in ()).throw(PoseInitError("Pose model not found.")), enabled=True)
        runtime.start()
        runtime._thread.wait_ready()
        self.addCleanup(runtime.stop)
        self.assertFalse(runtime.start_calibration(time.monotonic()))
        status = runtime.status(time.monotonic())
        self.assertIn("Pose model not found", status.problem)
        self.assertFalse(status.running)
        self.assertEqual(runtime.reading(time.monotonic()).state, PostureState.DISABLED)

    def test_disabled_in_config_starts_no_thread(self):
        runtime = PostureRuntime(lambda: FakePoseDetector(), enabled=False)
        runtime.start()
        self.assertIsNone(runtime._thread)
        self.assertEqual(runtime.reading(0.0).state, PostureState.DISABLED)


def run_worker(capture, pose_factory, face=None, worker=None, before_start=None):
    worker = worker or CameraWorker()
    worker.pose_detector_factory = pose_factory
    out = {"frames": [], "snapshots": [], "statuses": [], "posture": [], "calibration": []}
    worker.frame_ready.connect(out["frames"].append)
    worker.wellness_changed.connect(out["snapshots"].append)
    worker.posture_changed.connect(out["posture"].append)
    worker.calibration_finished.connect(out["calibration"].append)
    worker.status_changed.connect(lambda s, d: out["statuses"].append((s, d)))
    if before_start:
        before_start(worker)
    detector = face or worker_tests.FakeDetector(lambda n: 0.30)
    with mock.patch.object(camera_worker, "FaceLandmarkDetector", return_value=detector), \
            mock.patch.object(CameraWorker, "_open_camera", return_value=capture), \
            mock.patch.object(config, "CAMERA_MAX_READ_FAILURES", 5):
        worker.run()
    _app.processEvents()
    return out


class WorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        patches = [mock.patch.object(config, "POSTURE_CALIBRATION_S", 1.5),
                   mock.patch.object(config, "POSTURE_CALIBRATION_MIN_FRAMES", 5)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_calibration_through_the_worker_and_posture_reaches_the_snapshot(self):
        out = run_worker(worker_tests.FakeCapture(frames=120), lambda: FakePoseDetector(),
                         before_start=lambda w: w.request_posture_calibration())
        self.assertEqual(len(out["calibration"]), 1)
        self.assertTrue(out["calibration"][0].ok, out["calibration"][0].message)
        self.assertTrue(any(s.calibrating for s in out["posture"]))
        last = out["snapshots"][-1]
        self.assertEqual(last.posture.state, PostureState.GOOD)
        self.assertEqual(last.indicators[2].key, "posture")
        self.assertAlmostEqual(last.indicators[2].score, 100.0)

    def test_a_saved_baseline_is_used_from_the_start(self):
        from test_posture_wellness import baseline

        out = run_worker(worker_tests.FakeCapture(frames=60), lambda: FakePoseDetector(),
                         before_start=lambda w: w.set_posture_baseline(baseline()))
        self.assertEqual(out["snapshots"][-1].posture.state, PostureState.GOOD)
        self.assertEqual(out["calibration"], [])

    def test_stopping_mid_calibration_reports_an_interruption(self):
        # The stop comes after 20 frames. A long calibration window guarantees it is still running then,
        # however slowly the machine delivers frames (the macOS runner is slower than a laptop).
        patch = mock.patch.object(config, "POSTURE_CALIBRATION_S", 60.0)
        patch.start()
        self.addCleanup(patch.stop)
        worker = CameraWorker()
        capture = worker_tests.FakeCapture(frames=10_000, on_frame=lambda n: worker.request_stop() if n == 20 else None)
        out = run_worker(capture, lambda: FakePoseDetector(), worker=worker,
                         before_start=lambda w: w.request_posture_calibration())
        self.assertEqual(out["calibration"][-1].outcome, CalibrationOutcome.INTERRUPTED)

    def test_a_missing_pose_model_leaves_blink_monitoring_working(self):
        def broken():
            raise PoseInitError("Pose model not found. Run: python scripts/download_model.py")

        out = run_worker(worker_tests.FakeCapture(frames=60), broken,
                         before_start=lambda w: w.request_posture_calibration())
        self.assertGreaterEqual(len(out["frames"]), 50)
        self.assertAlmostEqual(out["frames"][-1].ear, 0.30, places=2)
        self.assertIn("Pose model not found", out["posture"][-1].problem)
        self.assertIn("unavailable", out["calibration"][0].message)
        self.assertIsNone(out["snapshots"][-1].indicators[2].score)

    def test_a_slow_pose_model_does_not_slow_the_blink_loop(self):
        def loop_fps(factory):
            out = run_worker(worker_tests.FakeCapture(frames=90), factory)
            return len(out["frames"])

        baseline_frames = loop_fps(lambda: FakePoseDetector())
        slow_frames = loop_fps(lambda: FakePoseDetector(delay=0.15))   # 150 ms per pose inference.
        self.assertGreaterEqual(slow_frames, baseline_frames - 3)

    def test_blinks_are_still_counted_with_posture_running(self):
        def ear(n):
            return 0.08 if n % 25 in (10, 11, 12, 13, 14) else 0.30

        out = run_worker(worker_tests.FakeCapture(frames=120), lambda: FakePoseDetector(),
                         face=worker_tests.FakeDetector(ear))
        self.assertGreaterEqual(out["frames"][-1].blink_count, 3)


if __name__ == "__main__":
    unittest.main()

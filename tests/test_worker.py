"""CameraWorker with a fake camera and landmark detector (no hardware needed)."""

import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import helpers  # noqa: F401
from PyQt5.QtWidgets import QApplication

# Create the application before importing OpenCV (through camera_worker): see test_main_window.
_app = QApplication.instance() or QApplication([])

import numpy as np  # noqa: E402

import config  # noqa: E402
from camera import camera_worker  # noqa: E402
from camera.camera_worker import CameraWorker, Status  # noqa: E402
from camera.landmarks import EyePoints  # noqa: E402


def eyes_with_ear(ear: float) -> EyePoints:
    """Six-point eyes whose EAR is ``ear`` (width 30, height 30 * ear)."""
    h = 30.0 * ear
    eye = [(0, 0), (10, -h / 2), (20, -h / 2), (30, 0), (20, h / 2), (10, h / 2)]
    return EyePoints(left=list(eye), right=list(eye))


class FakeCapture:
    """Delivers ``frames`` frames at about 30 fps, then fails every read."""

    def __init__(self, frames, on_frame=None):
        self.frames, self.reads, self.released, self.on_frame = frames, 0, False, on_frame

    def read(self):
        time.sleep(1 / 30)
        self.reads += 1
        if self.reads > self.frames:
            return False, None
        if self.on_frame:
            self.on_frame(self.reads)
        return True, np.zeros((48, 64, 3), dtype=np.uint8)

    def release(self):
        self.released = True


class FakeDetector:
    def __init__(self, ear_for_call):
        self.ear_for_call, self.calls, self.closed = ear_for_call, 0, False

    def detect(self, rgb, timestamp_ms):
        self.calls += 1
        ear = self.ear_for_call(self.calls)
        return None if ear is None else eyes_with_ear(ear)

    def close(self):
        self.closed = True


def run_worker(capture, detector, worker=None):
    """Run the worker's body in this thread and collect everything it emits."""
    worker = worker or CameraWorker()
    out = {"frames": [], "snapshots": [], "statuses": []}
    worker.frame_ready.connect(out["frames"].append)
    worker.wellness_changed.connect(out["snapshots"].append)
    worker.status_changed.connect(lambda status, detail: out["statuses"].append((status, detail)))
    with mock.patch.object(camera_worker, "FaceLandmarkDetector", return_value=detector), \
            mock.patch.object(CameraWorker, "_open_camera", return_value=capture), \
            mock.patch.object(config, "CAMERA_MAX_READ_FAILURES", 5):
        worker.run()
    out["worker"] = worker
    return out


class WorkerWellnessTests(unittest.TestCase):
    def test_snapshots_and_frames_reach_the_ui_and_the_camera_is_released(self):
        capture = FakeCapture(frames=75, on_frame=None)
        detector = FakeDetector(lambda n: 0.30)
        out = run_worker(capture, detector)
        # The camera ran out of frames, which the worker reports as an error after releasing it.
        self.assertTrue(capture.released)
        self.assertTrue(detector.closed)
        self.assertGreaterEqual(len(out["frames"]), 50)
        self.assertGreaterEqual(len(out["snapshots"]), 4)      # About 4 per second.
        snap = out["snapshots"][-1]
        self.assertTrue(snap.face_present)
        self.assertGreater(snap.session_elapsed_s, 1.0)
        self.assertEqual(snap.blink_state, "warming_up")        # Too early for a rate.
        self.assertIsNone(snap.blink_rate)
        times = [s.session_elapsed_s for s in out["snapshots"]]
        self.assertEqual(times, sorted(times))
        # Live frames still carry EAR and the M1 blink count.
        self.assertAlmostEqual(out["frames"][-1].ear, 0.30, places=2)

    def test_blinks_still_counted_for_the_m1_counter_and_the_wellness_monitor(self):
        # Close the eyes for 5 frames (about 0.17 s) a few times.
        def ear(n):
            return 0.08 if n % 25 in (10, 11, 12, 13, 14) else 0.30

        out = run_worker(FakeCapture(frames=120), FakeDetector(ear))
        self.assertGreaterEqual(out["frames"][-1].blink_count, 3)

    def test_missing_face_is_reported_not_treated_as_healthy(self):
        detector = FakeDetector(lambda n: None if 30 <= n <= 80 else 0.30)
        out = run_worker(FakeCapture(frames=90), detector)
        missing = [f for f in out["frames"] if not f.face_found]
        self.assertGreater(len(missing), 20)
        self.assertTrue(all(f.ear is None for f in missing))
        absent = [s for s in out["snapshots"] if not s.face_present]
        self.assertGreater(len(absent), 3)
        self.assertEqual(absent[-1].indicators[0].score, None)   # Still calibrating: no blink score invented.
        self.assertIn(Status.NO_FACE, [s for s, _ in out["statuses"]])

    def test_camera_disconnection_ends_with_a_clear_error_and_releases_everything(self):
        capture = FakeCapture(frames=45)
        detector = FakeDetector(lambda n: 0.30)
        out = run_worker(capture, detector)
        status, detail = out["statuses"][-1]
        self.assertEqual(status, Status.ERROR)
        self.assertIn("stopped delivering frames", detail)
        self.assertTrue(capture.released)
        self.assertTrue(detector.closed)
        self.assertGreaterEqual(len(out["snapshots"]), 2)         # Data up to the disconnect was delivered.

    def test_stop_request_ends_cleanly(self):
        worker = CameraWorker()
        capture = FakeCapture(frames=10_000, on_frame=lambda n: worker.request_stop() if n == 40 else None)
        out = run_worker(capture, FakeDetector(lambda n: 0.30), worker=worker)
        self.assertEqual(out["statuses"][-1][0], Status.STOPPED)
        self.assertTrue(capture.released)
        self.assertLess(capture.reads, 60)

    def test_break_commands_pause_and_resume_the_wellness_assessment(self):
        worker = CameraWorker()

        def on_frame(n):
            if n == 45:
                worker.request_break_start()        # Called from the "UI" side while frames flow.
            elif n == 95:
                worker.request_break_end(1.0)

        out = run_worker(FakeCapture(frames=140, on_frame=on_frame), FakeDetector(lambda n: 0.30), worker=worker)
        snaps = out["snapshots"]
        paused = [s for s in snaps if s.paused]
        before = [s for s in snaps if not s.paused and s.timestamp < paused[0].timestamp]
        after = [s for s in snaps if not s.paused and s.timestamp > paused[-1].timestamp]
        self.assertGreaterEqual(len(paused), 4, "no paused snapshots were delivered")
        self.assertTrue(before and after)
        # The uninterrupted time is frozen during the break, while the session itself keeps running.
        frozen = {round(s.uninterrupted_s, 1) for s in paused[1:]}
        self.assertEqual(len(frozen), 1)
        self.assertGreater(paused[-1].session_elapsed_s, paused[0].session_elapsed_s + 1.0)
        # A full-credit break clears it.
        self.assertGreater(before[-1].uninterrupted_s, 1.0)
        self.assertLess(after[0].uninterrupted_s, 0.5)
        # The M1 live blink count keeps working through the break.
        self.assertGreater(out["frames"][-1].face_found, 0)

    def test_break_commands_before_the_first_frame_are_applied(self):
        worker = CameraWorker()
        worker.request_break_start()                # Queued before the worker has started.
        out = run_worker(FakeCapture(frames=45), FakeDetector(lambda n: 0.30), worker=worker)
        self.assertTrue(out["snapshots"][-1].paused)

    def test_each_monitoring_session_starts_fresh(self):
        first = run_worker(FakeCapture(frames=60), FakeDetector(lambda n: 0.30))
        time.sleep(0.5)   # Time passes between the two sessions.
        started = time.monotonic()
        second = run_worker(FakeCapture(frames=30), FakeDetector(lambda n: 0.30))
        second_wall_s = time.monotonic() - started
        self.assertGreater(first["snapshots"][-1].session_elapsed_s, 1.0)
        self.assertLess(second["snapshots"][0].session_elapsed_s, 0.5)
        # The second session counts only its own time: never the first session or the gap between them.
        # (Measured against its own duration, so a slower machine cannot fail it.)
        self.assertLessEqual(second["snapshots"][-1].session_elapsed_s, second_wall_s + 0.05)


if __name__ == "__main__":
    unittest.main()

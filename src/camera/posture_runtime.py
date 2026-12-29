"""Posture monitoring inside the camera worker: the pose thread, the tracker and calibration.

Runs in the camera worker's thread (except the pose inference itself, which has its own thread).
It has no Qt dependency. The worker hands it every processed frame and asks it for a reading.
"""

import time
from collections import deque
from typing import Callable, Deque, List, Optional

import config
from camera.pose import PoseLandmarkDetector, PoseThread
from posture.calibration import CalibrationResult, CalibrationSession
from posture.features import PostureBaseline
from posture.status import PostureStatus
from posture.tracker import PostureReading, PostureTracker

DetectorFactory = Callable[[], object]


class PostureRuntime:
    def __init__(self, detector_factory: Optional[DetectorFactory] = None, enabled: Optional[bool] = None) -> None:
        self._enabled = config.POSTURE_ENABLED if enabled is None else enabled
        self._factory = detector_factory or PoseLandmarkDetector
        self._thread: Optional[PoseThread] = None
        self._tracker = PostureTracker(None, enabled=self._enabled)
        self._calibration: Optional[CalibrationSession] = None
        self._problem = "" if self._enabled else "Posture monitoring is turned off in config.py."
        self._last_reason = ""
        self._result_times: Deque[float] = deque(maxlen=50)
        self._last_inference_ms: Optional[float] = None

    # --- Lifecycle -----------------------------------------------------------
    def start(self) -> None:
        if not self._enabled or self._thread is not None:
            return
        self._thread = PoseThread(self._factory)
        self._thread.start()

    def stop(self) -> Optional[CalibrationResult]:
        """Stop the pose thread. Returns an 'interrupted' result if a calibration was running."""
        result = None
        if self._calibration is not None:
            result = self._calibration.cancel(interrupted=True)
            self._calibration = None
        if self._thread is not None:
            self._thread.stop()
            self._thread = None
        return result

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.error is None and self._enabled

    # --- Commands from the UI --------------------------------------------------
    def set_baseline(self, baseline: Optional[PostureBaseline]) -> None:
        self._tracker.set_baseline(baseline)

    def start_calibration(self, now: float) -> bool:
        """Begin capturing a new baseline. Refused if pose inference is not running."""
        self._check_thread()
        if not self.running:
            return False
        if self._calibration is None:          # A repeated request does not restart a running capture.
            self._calibration = CalibrationSession(now)
        return True

    def cancel_calibration(self) -> Optional[CalibrationResult]:
        if self._calibration is None:
            return None
        result = self._calibration.cancel()
        self._calibration = None
        return result

    @property
    def calibrating(self) -> bool:
        return self._calibration is not None

    # --- Frames ----------------------------------------------------------------
    def on_frame(self, frame_rgb, now: float) -> None:
        if self._thread is not None and self._thread.error is None:
            self._thread.submit(frame_rgb, now)

    def poll(self, now: float) -> List[CalibrationResult]:
        """Feed finished pose results to the tracker and calibration. Returns finished calibrations."""
        self._check_thread()
        finished: List[CalibrationResult] = []
        if self._thread is not None:
            for result in self._thread.results():
                self._result_times.append(result.timestamp)
                self._last_inference_ms = result.inference_ms
                self._last_reason = result.reason
                self._tracker.update(result.timestamp, result.measurement)
                if self._calibration is not None:
                    self._calibration.add(result.timestamp, result.measurement)
        if self._calibration is not None and self._calibration.due(now):
            outcome = self._calibration.finish()
            self._calibration = None
            if outcome.ok:
                self._tracker.set_baseline(outcome.baseline)
            finished.append(outcome)
        return finished

    def _check_thread(self) -> None:
        if self._thread is not None and self._thread.error is not None:
            self._problem = self._thread.error
            self._tracker.set_enabled(False)

    # --- Output --------------------------------------------------------------
    def reading(self, now: float) -> PostureReading:
        return self._tracker.reading(now)

    def status(self, now: float) -> PostureStatus:
        times = [t for t in self._result_times if now - t <= 5.0]
        fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) >= 2 and times[-1] > times[0] else 0.0
        calibration = self._calibration
        return PostureStatus(
            reading=self.reading(now),
            running=self.running,
            problem=self._problem,
            last_reason=self._last_reason,
            calibrating=calibration is not None,
            calibration_progress=calibration.progress(now) if calibration else 0.0,
            calibration_valid_frames=calibration.valid_frames if calibration else 0,
            calibration_total_frames=calibration.total_frames if calibration else 0,
            pose_fps=fps,
            inference_ms=self._last_inference_ms,
        )

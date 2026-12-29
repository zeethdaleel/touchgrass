"""Pose landmarks for posture monitoring, on frames the camera worker already captured.

``PoseLandmarkDetector`` wraps the MediaPipe Pose Landmarker (lite model, CPU, local).
``PoseThread`` runs it on a background thread at a lower rate (``POSE_FPS``) than blink
detection. The camera worker hands it a copy of a frame now and then and collects results, so a
slow pose inference never delays the blink loop. No second camera stream is opened.
"""

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, List, Optional

import config
from posture.features import REQUIRED, PoseFrame, PostureMeasurement, extract


class PoseInitError(RuntimeError):
    """The pose model could not be loaded."""


class PoseLandmarkDetector:
    """Detects one person and returns the landmarks posture needs."""

    def __init__(self) -> None:
        model_path = config.POSE_LANDMARKER_MODEL_PATH
        if not model_path.is_file():
            raise PoseInitError("Pose model not found. Run: python scripts/download_model.py")
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
        except ImportError as exc:
            raise PoseInitError(f"MediaPipe is not installed: {exc}") from exc
        self._mp = mp
        try:
            options = vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=1,
                min_pose_detection_confidence=config.POSE_MIN_DETECTION_CONFIDENCE,
                min_pose_presence_confidence=config.POSE_MIN_PRESENCE_CONFIDENCE,
                min_tracking_confidence=config.POSE_MIN_TRACKING_CONFIDENCE,
                output_segmentation_masks=False,
            )
            self._landmarker = vision.PoseLandmarker.create_from_options(options)
        except Exception as exc:
            raise PoseInitError(f"Could not start the pose model: {exc}") from exc
        self._last_ms = -1

    def detect(self, frame_rgb, timestamp_ms: int) -> Optional[PoseFrame]:
        if timestamp_ms <= self._last_ms:          # VIDEO mode needs increasing timestamps.
            timestamp_ms = self._last_ms + 1
        self._last_ms = timestamp_ms
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=frame_rgb)
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.pose_landmarks:
            return None
        landmarks = result.pose_landmarks[0]
        height, width = frame_rgb.shape[:2]
        try:
            points = {i: (landmarks[i].x, landmarks[i].y, landmarks[i].z, landmarks[i].visibility) for i in REQUIRED}
        except (IndexError, AttributeError):
            return None
        return PoseFrame(width, height, points)

    def close(self) -> None:
        landmarker = getattr(self, "_landmarker", None)
        if landmarker is not None:
            landmarker.close()
            self._landmarker = None


@dataclass(frozen=True)
class PoseResult:
    """One pose inference. ``measurement`` is None when posture could not be measured."""

    timestamp: float            # Monotonic time of the frame it came from.
    measurement: Optional[PostureMeasurement]
    reason: str                 # Why it could not be measured ("" when it could).
    inference_ms: float


class PoseThread(threading.Thread):
    """Runs pose inference on the latest submitted frame, at most ``fps`` times a second."""

    def __init__(self, detector_factory: Callable[[], object] = PoseLandmarkDetector,
                 fps: Optional[float] = None) -> None:
        super().__init__(name="pose", daemon=True)
        self._factory = detector_factory
        self._interval = 1.0 / max(fps if fps is not None else config.POSE_FPS, 0.1)
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop_requested = threading.Event()
        self._pending = None                     # (rgb copy, timestamp) or None
        self._next_submit = 0.0
        self._results: Deque[PoseResult] = deque(maxlen=64)
        self._ready = threading.Event()
        self.error: Optional[str] = None         # Set if the model failed to load.
        self.inferences = 0

    # --- Called from the camera worker ---------------------------------------
    def submit(self, frame_rgb, timestamp: float) -> bool:
        """Offer a frame. Copied only when it is time for the next inference. Returns True if taken."""
        if self.error is not None or timestamp < self._next_submit:
            return False
        # Step the schedule by the interval, not from this frame's time, so frame spacing does not
        # round the rate down (at 15 fps a "timestamp + 0.2 s" rule gives only about 4 per second).
        self._next_submit += self._interval
        if self._next_submit < timestamp - self._interval:        # First frame, or after a stall.
            self._next_submit = timestamp + self._interval
        with self._lock:
            self._pending = (frame_rgb.copy(), timestamp)   # The worker keeps drawing on its own copy.
        self._wake.set()
        return True

    def results(self) -> List[PoseResult]:
        with self._lock:
            items = list(self._results)
            self._results.clear()
        return items

    def wait_ready(self, timeout: float = 10.0) -> bool:
        """Wait until the model has loaded (or failed). Returns True if it is usable."""
        self._ready.wait(timeout)
        return self.error is None and self._ready.is_set()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_requested.set()
        self._wake.set()
        if self.is_alive():
            self.join(timeout)

    # --- Pose thread ---------------------------------------------------------
    def run(self) -> None:
        detector = None
        try:
            detector = self._factory()
        except Exception as exc:                  # Posture is optional: never take the camera down.
            self.error = str(exc) or type(exc).__name__
            self._ready.set()
            return
        self._ready.set()
        start = time.monotonic()
        try:
            while not self._stop_requested.is_set():
                self._wake.wait(0.25)
                self._wake.clear()
                with self._lock:
                    job, self._pending = self._pending, None
                if job is None:
                    continue
                rgb, timestamp = job
                began = time.perf_counter()
                try:
                    pose = detector.detect(rgb, int((timestamp - start) * 1000))
                except Exception as exc:
                    pose, reason = None, f"pose error: {type(exc).__name__}"
                else:
                    reason = "" if pose is not None else "no person detected"
                measurement = None
                if pose is not None:
                    measurement, reason = extract(pose)
                elapsed = (time.perf_counter() - began) * 1000.0
                self.inferences += 1
                with self._lock:
                    self._results.append(PoseResult(timestamp, measurement, reason, elapsed))
        finally:
            close = getattr(detector, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:
                    pass

"""Background worker that owns the webcam and runs landmark detection.

The worker never touches Qt widgets. It reports results to the UI through
signals only, so inference cannot block the interface thread (NFR-007).
"""

import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Optional

import cv2
from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtGui import QImage

import config
from camera.blink import BlinkDetector, mean_ear
from camera.landmarks import EyePoints, FaceLandmarkDetector, LandmarkerInitError
from wellness.monitor import WellnessMonitor


class Status:
    """Monitoring states reported to the UI."""

    STOPPED = "stopped"
    STARTING = "starting"
    TRACKING = "tracking"
    NO_FACE = "no_face"
    ERROR = "error"


class CameraError(RuntimeError):
    """Raised when the webcam cannot be opened or stops delivering frames."""


@dataclass
class FrameResult:
    """One processed frame. ``ear`` is None when no face was measured."""

    image: QImage
    ear: Optional[float]
    blink_count: int
    face_found: bool


class CameraWorker(QThread):
    frame_ready = pyqtSignal(object)           # FrameResult
    status_changed = pyqtSignal(str, str)      # Status value, human-readable detail
    wellness_changed = pyqtSignal(object)      # wellness.models.WellnessSnapshot (immutable)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._reset_event = threading.Event()
        # Commands from the UI thread for the wellness monitor, applied in the worker thread.
        self._break_commands: "queue.SimpleQueue" = queue.SimpleQueue()

    # --- Called from the UI thread -------------------------------------------
    def request_stop(self) -> None:
        self._stop_event.set()

    def request_reset_counter(self) -> None:
        self._reset_event.set()

    def request_break_start(self) -> None:
        """A break started: hold the wellness assessment until the break ends."""
        self._break_commands.put(("pause", 0.0))

    def request_break_end(self, credit: float) -> None:
        """A break ended. ``credit`` (0..1) is the share of it that was taken."""
        self._break_commands.put(("resume", credit))

    # --- Worker thread -------------------------------------------------------
    def run(self) -> None:
        capture = None
        detector = None
        self._last_status = None
        try:
            self._emit_status(Status.STARTING, "Starting camera...")
            detector = FaceLandmarkDetector()
            capture = self._open_camera()
            self._process_frames(capture, detector)
            self._emit_status(Status.STOPPED, "Monitoring stopped.")
        except (CameraError, LandmarkerInitError) as exc:
            self._emit_status(Status.ERROR, str(exc))
        except Exception as exc:  # Keep the UI alive and informative on unexpected faults.
            self._emit_status(Status.ERROR, f"Unexpected error: {exc}")
        finally:
            if capture is not None:
                capture.release()
            if detector is not None:
                detector.close()

    def _emit_status(self, status: str, detail: str) -> None:
        # Avoid flooding the UI with identical status updates.
        if (status, detail) != self._last_status:
            self._last_status = (status, detail)
            self.status_changed.emit(status, detail)

    def _open_camera(self) -> "cv2.VideoCapture":
        index = config.CAMERA_INDEX
        if sys.platform.startswith("linux"):
            capture = cv2.VideoCapture(index, cv2.CAP_V4L2)
        else:
            capture = cv2.VideoCapture(index)
        if not capture.isOpened():
            capture.release()
            raise CameraError(
                f"Could not open camera {index}. Check that a webcam is connected, "
                "that no other application is using it, and that you have permission "
                "to access /dev/video*."
            )

        capture.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_WIDTH)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)
        capture.set(cv2.CAP_PROP_FPS, config.CAMERA_REQUEST_FPS)

        deadline = time.monotonic() + config.CAMERA_OPEN_TIMEOUT_S
        while time.monotonic() < deadline and not self._stop_event.is_set():
            ok, frame = capture.read()
            if ok and frame is not None:
                return capture
            time.sleep(0.05)
        capture.release()
        if self._stop_event.is_set():
            raise CameraError("Camera start was cancelled.")
        raise CameraError(f"Camera {index} opened but delivered no frames.")

    def _process_frames(self, capture, detector: FaceLandmarkDetector) -> None:
        blinks = BlinkDetector()
        min_interval = 1.0 / max(config.PROCESSING_FPS, 1)
        wellness_interval = 1.0 / max(config.WELLNESS_UPDATE_HZ, 0.1)
        failures = 0
        start = time.monotonic()
        next_frame_time = start
        # One monitor per monitoring session: stopping and restarting begins a fresh session.
        wellness = WellnessMonitor(start)
        next_wellness_time = start

        while not self._stop_event.is_set():
            if self._reset_event.is_set():
                self._reset_event.clear()
                blinks.reset()
            self._apply_break_commands(wellness)

            ok, frame = capture.read()
            if not ok or frame is None:
                failures += 1
                if failures >= config.CAMERA_MAX_READ_FAILURES:
                    raise CameraError("The camera stopped delivering frames.")
                time.sleep(0.02)
                continue
            failures = 0

            # Limit processing rate to manage CPU use (NFR-009).
            now = time.monotonic()
            if now < next_frame_time:
                continue
            next_frame_time = now + min_interval

            if config.MIRROR_PREVIEW:
                frame = cv2.flip(frame, 1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            eyes = detector.detect(rgb, int((now - start) * 1000))
            ear = mean_ear(eyes.left, eyes.right) if eyes is not None else None
            blinked = blinks.update(ear, now)
            wellness.update(now, ear is not None, blinked)
            if now >= next_wellness_time:
                next_wellness_time = now + wellness_interval
                self.wellness_changed.emit(wellness.snapshot())

            if ear is None:
                self._emit_status(Status.NO_FACE, "No face detected. Face the camera.")
            else:
                self._emit_status(Status.TRACKING, "Tracking face.")

            if eyes is not None and config.DRAW_EYE_LANDMARKS:
                self._draw_eyes(rgb, eyes)

            height, width = rgb.shape[:2]
            image = QImage(rgb.data, width, height, 3 * width, QImage.Format_RGB888).copy()
            self.frame_ready.emit(FrameResult(image, ear, blinks.blink_count, ear is not None))

    def _apply_break_commands(self, wellness: WellnessMonitor) -> None:
        while True:
            try:
                command, credit = self._break_commands.get_nowait()
            except queue.Empty:
                return
            now = time.monotonic()
            if command == "pause":
                wellness.pause(now)
            elif command == "resume":
                wellness.resume(now, credit)

    @staticmethod
    def _draw_eyes(rgb, eyes: EyePoints) -> None:
        colour = tuple(reversed(config.EYE_LANDMARK_COLOUR_BGR))  # frame is RGB here
        for point in eyes.left + eyes.right:
            cv2.circle(rgb, (int(point[0]), int(point[1])), 2, colour, -1)

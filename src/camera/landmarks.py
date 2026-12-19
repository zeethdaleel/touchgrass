"""Face landmark detection using the MediaPipe Face Landmarker (Tasks API).

All inference runs locally on the CPU. The model file is read from disk; no
frames leave the machine.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

import config

Point = Tuple[float, float]


class LandmarkerInitError(RuntimeError):
    """Raised when the face landmarker cannot be initialised."""


@dataclass
class EyePoints:
    """Eye landmarks in pixel coordinates, each ordered p1..p6 for EAR."""

    left: List[Point]
    right: List[Point]


class FaceLandmarkDetector:
    """Detects one face and returns its eye landmarks."""

    def __init__(self) -> None:
        model_path = config.FACE_LANDMARKER_MODEL_PATH
        if not model_path.is_file():
            raise LandmarkerInitError(
                f"Face landmark model not found at {model_path}.\n"
                "Download it with: python scripts/download_model.py"
            )
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
        except ImportError as exc:
            raise LandmarkerInitError(f"MediaPipe is not installed: {exc}") from exc

        self._mp = mp
        try:
            options = vision.FaceLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
                min_face_detection_confidence=config.FACE_MIN_DETECTION_CONFIDENCE,
                min_face_presence_confidence=config.FACE_MIN_PRESENCE_CONFIDENCE,
                min_tracking_confidence=config.FACE_MIN_TRACKING_CONFIDENCE,
                output_face_blendshapes=False,
                output_facial_transformation_matrixes=False,
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
        except Exception as exc:  # MediaPipe raises a variety of runtime errors.
            raise LandmarkerInitError(f"Could not start MediaPipe face landmarker: {exc}") from exc

        self._last_timestamp_ms = -1

    def detect(self, frame_rgb, timestamp_ms: int) -> Optional[EyePoints]:
        """Return eye points for the first face in an RGB frame, or None if no face."""
        # The VIDEO running mode requires strictly increasing timestamps.
        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms

        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=frame_rgb)
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.face_landmarks:
            return None

        landmarks = result.face_landmarks[0]
        height, width = frame_rgb.shape[:2]

        def points(indices) -> List[Point]:
            return [(landmarks[i].x * width, landmarks[i].y * height) for i in indices]

        try:
            return EyePoints(
                left=points(config.LEFT_EYE_LANDMARKS),
                right=points(config.RIGHT_EYE_LANDMARKS),
            )
        except IndexError:
            return None

    def close(self) -> None:
        landmarker = getattr(self, "_landmarker", None)
        if landmarker is not None:
            landmarker.close()
            self._landmarker = None

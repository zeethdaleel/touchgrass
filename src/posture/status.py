"""What the camera worker reports about posture to the UI. Immutable, safe to send across threads."""

from dataclasses import dataclass
from typing import Optional

from posture.tracker import PostureReading


@dataclass(frozen=True)
class PostureStatus:
    reading: PostureReading
    running: bool                     # Pose inference is active.
    problem: str = ""                 # Why posture is unavailable as a feature (model missing...).
    last_reason: str = ""             # Why the latest frame could not be measured, if it could not.
    calibrating: bool = False
    calibration_progress: float = 0.0
    calibration_valid_frames: int = 0
    calibration_total_frames: int = 0
    pose_fps: float = 0.0             # Measured pose inferences per second.
    inference_ms: Optional[float] = None

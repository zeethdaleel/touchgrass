"""Posture measurements from pose landmarks. Pure Python: no MediaPipe, Qt or OpenCV.

These are camera-visible alignment cues for the head and shoulders, compared with your own
calibrated position. They are approximate. They do not measure spinal curvature and are not a
medical or ergonomic assessment. A laptop camera usually cannot see the hips, so the torso is
judged from the shoulders only.

Landmark depth (z) from a single webcam proved too noisy to use (see the README), so leaning
towards or away from the screen is estimated from 2D cues: how wide the shoulders appear and
how high the head sits above them.
"""

import math
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Sequence, Tuple

import config

# MediaPipe Pose landmark indices.
LEFT_EAR, RIGHT_EAR = 7, 8
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
REQUIRED = (LEFT_EAR, RIGHT_EAR, LEFT_SHOULDER, RIGHT_SHOULDER)

# (x, y, z, visibility). x and y are normalised to the frame (0..1, may slightly exceed it).
Landmark = Tuple[float, float, float, float]

MEASURES = ("shoulder_tilt", "head_lateral", "head_height", "torso_lateral", "torso_drop", "torso_scale")


@dataclass(frozen=True)
class PoseFrame:
    """The landmarks the posture code needs, from one camera frame."""

    width: int
    height: int
    landmarks: Mapping[int, Landmark]


@dataclass(frozen=True)
class PostureMeasurement:
    """Alignment cues from one frame. Ratios are in shoulder widths, so distance matters less."""

    frame_width: int
    frame_height: int
    shoulder_tilt: float      # Degrees. 0 = level shoulders.
    head_lateral: float       # Ear midpoint offset from the shoulder midpoint, sideways.
    head_height: float        # Ear midpoint height above the shoulder midpoint.
    shoulder_mid_x: float     # Normalised frame coordinates of the shoulder midpoint.
    shoulder_mid_y: float
    shoulder_width: float     # As a fraction of the frame width.


@dataclass(frozen=True)
class PostureBaseline:
    """Your calibrated position: the median of each measure over the calibration frames."""

    frame_width: int
    frame_height: int
    shoulder_tilt: float
    head_lateral: float
    head_height: float
    shoulder_mid_x: float
    shoulder_mid_y: float
    shoulder_width: float
    samples: int = 0
    created: str = ""         # ISO timestamp, for display only.

    def matches(self, measurement: PostureMeasurement) -> bool:
        """A baseline is only valid for the same camera resolution."""
        return (self.frame_width, self.frame_height) == (measurement.frame_width, measurement.frame_height)


def extract(frame: PoseFrame) -> Tuple[Optional[PostureMeasurement], str]:
    """Measurement for one frame, or (None, reason) when it cannot be measured reliably."""
    width, height = frame.width, frame.height
    if width <= 0 or height <= 0:
        return None, "invalid frame"
    points = {}
    for index in REQUIRED:
        landmark = frame.landmarks.get(index)
        if landmark is None:
            return None, "landmarks missing"
        x, y, _z, visibility = landmark
        if not all(math.isfinite(v) for v in (x, y, visibility)):
            return None, "landmarks invalid"
        if visibility < config.POSTURE_MIN_VISIBILITY:
            return None, "shoulders or head not clearly visible"
        points[index] = (x, y)

    for index in (LEFT_SHOULDER, RIGHT_SHOULDER):
        x, y = points[index]
        if y > config.POSTURE_MAX_SHOULDER_Y or not (-0.05 <= x <= 1.05):
            return None, "shoulders outside the frame"

    # Work in pixels so angles are true angles.
    def px(index):
        x, y = points[index]
        return x * width, y * height

    left_s, right_s = sorted((px(LEFT_SHOULDER), px(RIGHT_SHOULDER)))   # Ordered by x: works mirrored or not.
    shoulder_px = math.hypot(right_s[0] - left_s[0], right_s[1] - left_s[1])
    if shoulder_px < config.POSTURE_MIN_SHOULDER_WIDTH * width:
        return None, "shoulders too narrow (turned sideways or too far away)"

    ear_a, ear_b = px(LEFT_EAR), px(RIGHT_EAR)
    mid_sx, mid_sy = (left_s[0] + right_s[0]) / 2, (left_s[1] + right_s[1]) / 2
    mid_ex, mid_ey = (ear_a[0] + ear_b[0]) / 2, (ear_a[1] + ear_b[1]) / 2

    tilt = math.degrees(math.atan2(right_s[1] - left_s[1], right_s[0] - left_s[0]))
    return (
        PostureMeasurement(
            frame_width=width,
            frame_height=height,
            shoulder_tilt=tilt,
            head_lateral=(mid_ex - mid_sx) / shoulder_px,
            head_height=(mid_sy - mid_ey) / shoulder_px,     # Image y grows downwards.
            shoulder_mid_x=mid_sx / width,
            shoulder_mid_y=mid_sy / height,
            shoulder_width=shoulder_px / width,
        ),
        "",
    )


def deviations(m: PostureMeasurement, b: PostureBaseline) -> Dict[str, float]:
    """Signed differences from the baseline, in each measure's own units (see POSTURE_TOLERANCE)."""
    base_width_px = b.shoulder_width * b.frame_width
    return {
        "shoulder_tilt": m.shoulder_tilt - b.shoulder_tilt,
        "head_lateral": m.head_lateral - b.head_lateral,
        "head_height": m.head_height - b.head_height,
        "torso_lateral": (m.shoulder_mid_x - b.shoulder_mid_x) * m.frame_width / base_width_px,
        "torso_drop": (m.shoulder_mid_y - b.shoulder_mid_y) * m.frame_height / base_width_px,
        "torso_scale": m.shoulder_width / b.shoulder_width - 1.0,
    }


def normalised(delta: Mapping[str, float]) -> Dict[str, float]:
    """Each difference in tolerance units (1.0 = one tolerance away from the baseline)."""
    tolerance = config.POSTURE_TOLERANCE
    return {key: abs(value) / tolerance[key] for key, value in delta.items()}


def describe(key: str, signed: float) -> str:
    """Plain wording for the measure that differs most."""
    if key == "shoulder_tilt":
        return "Shoulders tilted"
    if key == "head_lateral":
        return "Head leaning to one side"
    if key == "head_height":
        return "Head lower than your baseline (leaning forward or slumping)" if signed < 0 else "Head higher than your baseline"
    if key == "torso_lateral":
        return "Leaning sideways"
    if key == "torso_drop":
        return "Sitting lower than your baseline (slumping)" if signed > 0 else "Sitting higher than your baseline"
    if key == "torso_scale":
        return "Leaning closer to the screen" if signed > 0 else "Leaning back from the screen"
    return "Different from your baseline"


def median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        raise ValueError("median of nothing")
    mid = n // 2
    return ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0


def median_measurement(items: Sequence[PostureMeasurement]) -> PostureMeasurement:
    """Measure-by-measure median of several measurements (same frame size)."""
    first = items[0]
    return PostureMeasurement(
        frame_width=first.frame_width,
        frame_height=first.frame_height,
        shoulder_tilt=median([i.shoulder_tilt for i in items]),
        head_lateral=median([i.head_lateral for i in items]),
        head_height=median([i.head_height for i in items]),
        shoulder_mid_x=median([i.shoulder_mid_x for i in items]),
        shoulder_mid_y=median([i.shoulder_mid_y for i in items]),
        shoulder_width=median([i.shoulder_width for i in items]),
    )

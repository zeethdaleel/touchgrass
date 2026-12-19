"""Eye Aspect Ratio (EAR) calculation and blink detection.

This module has no dependency on OpenCV, MediaPipe or Qt, so it can be tested
with plain numbers.
"""

import math
from typing import Optional, Sequence, Tuple

import config

Point = Tuple[float, float]


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def eye_aspect_ratio(eye: Sequence[Point]) -> Optional[float]:
    """Return the EAR for six eye points ordered p1..p6, or None if degenerate.

    EAR = (|p2-p6| + |p3-p5|) / (2 * |p1-p4|)
    """
    if len(eye) != 6:
        raise ValueError("eye_aspect_ratio expects exactly six points")
    p1, p2, p3, p4, p5, p6 = eye
    horizontal = _distance(p1, p4)
    if horizontal < 1e-6:
        return None
    return (_distance(p2, p6) + _distance(p3, p5)) / (2.0 * horizontal)


def mean_ear(left_eye: Sequence[Point], right_eye: Sequence[Point]) -> Optional[float]:
    """Average EAR of both eyes, or None if either eye cannot be measured."""
    left = eye_aspect_ratio(left_eye)
    right = eye_aspect_ratio(right_eye)
    if left is None or right is None:
        return None
    return (left + right) / 2.0


class BlinkDetector:
    """Counts blinks from a stream of timestamped EAR values.

    A blink is a closure (EAR below the close threshold) followed by a reopening
    (EAR above the open threshold) whose duration lies within the configured
    limits. Using two thresholds avoids double counting when EAR hovers near a
    single cut-off. Time is supplied by the caller (monotonic seconds).
    """

    def __init__(
        self,
        close_threshold: float = config.EAR_CLOSE_THRESHOLD,
        open_threshold: float = config.EAR_OPEN_THRESHOLD,
        min_duration_s: float = config.BLINK_MIN_DURATION_S,
        max_duration_s: float = config.BLINK_MAX_DURATION_S,
    ) -> None:
        self.close_threshold = close_threshold
        self.open_threshold = open_threshold
        self.min_duration_s = min_duration_s
        self.max_duration_s = max_duration_s
        self.blink_count = 0
        self._closed_since: Optional[float] = None

    @property
    def eyes_closed(self) -> bool:
        return self._closed_since is not None

    def update(self, ear: Optional[float], timestamp_s: float) -> bool:
        """Feed one measurement. Returns True if this sample completed a blink.

        Pass ``ear=None`` when no valid measurement exists (for example the face
        was lost). A closure in progress is then discarded, not counted.
        """
        if ear is None:
            self._closed_since = None
            return False

        if self._closed_since is None:
            if ear < self.close_threshold:
                self._closed_since = timestamp_s
            return False

        if ear > self.open_threshold:
            duration = timestamp_s - self._closed_since
            self._closed_since = None
            if self.min_duration_s <= duration <= self.max_duration_s:
                self.blink_count += 1
                return True
        return False

    def reset(self) -> None:
        self.blink_count = 0
        self._closed_since = None

"""Personal posture calibration: a baseline from a few seconds of usable frames.

The user sits in their normal upright position. Every pose result in the capture period is
offered, usable or not. The baseline is the median of each measure. Calibration is refused if
too few frames were usable (body not visible, poor light) or if the user moved too much.
Time is supplied by the caller (monotonic seconds).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import config
from posture.features import (
    MEASURES,
    PostureBaseline,
    PostureMeasurement,
    deviations,
    median,
    median_measurement,
)


class CalibrationOutcome:
    SUCCESS = "success"
    NOT_VISIBLE = "not_visible"      # Too few usable frames.
    MOVED = "moved"                  # Too much movement.
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"      # The camera stopped.


MESSAGES = {
    CalibrationOutcome.SUCCESS: "Calibration complete. Your posture is now compared with this position.",
    CalibrationOutcome.NOT_VISIBLE: (
        "Calibration failed: your head and both shoulders were not clearly visible. "
        "Sit back a little or tilt the screen so they are in view, then try again."
    ),
    CalibrationOutcome.MOVED: "Calibration failed: you moved too much. Sit still in your usual position and try again.",
    CalibrationOutcome.CANCELLED: "Calibration cancelled. The previous calibration, if any, is still in use.",
    CalibrationOutcome.INTERRUPTED: "Calibration stopped because the camera stopped.",
}


@dataclass(frozen=True)
class CalibrationResult:
    outcome: str
    baseline: Optional[PostureBaseline]
    valid_frames: int
    total_frames: int
    message: str

    @property
    def ok(self) -> bool:
        return self.outcome == CalibrationOutcome.SUCCESS and self.baseline is not None


def _robust_spread(values: List[float]) -> float:
    """Median absolute deviation scaled to match a standard deviation for normal data."""
    centre = median(values)
    return 1.4826 * median([abs(v - centre) for v in values])


class CalibrationSession:
    def __init__(self, start: float, duration_s: Optional[float] = None) -> None:
        self.start = start
        self.duration_s = config.POSTURE_CALIBRATION_S if duration_s is None else duration_s
        self._valid: List[PostureMeasurement] = []
        self._total = 0
        self._result: Optional[CalibrationResult] = None

    # --- Progress ------------------------------------------------------------
    def progress(self, now: float) -> float:
        if self.duration_s <= 0:
            return 1.0
        return max(0.0, min(1.0, (now - self.start) / self.duration_s))

    def due(self, now: float) -> bool:
        return now - self.start >= self.duration_s

    @property
    def finished(self) -> bool:
        return self._result is not None

    @property
    def valid_frames(self) -> int:
        return len(self._valid)

    @property
    def total_frames(self) -> int:
        return self._total

    # --- Input ---------------------------------------------------------------
    def add(self, now: float, measurement: Optional[PostureMeasurement]) -> None:
        """Offer one pose result (None when that frame could not be measured)."""
        if self._result is not None or now < self.start or self.due(now):
            return
        self._total += 1
        if measurement is not None:
            self._valid.append(measurement)

    # --- Ending --------------------------------------------------------------
    def cancel(self, interrupted: bool = False) -> CalibrationResult:
        outcome = CalibrationOutcome.INTERRUPTED if interrupted else CalibrationOutcome.CANCELLED
        return self._finish(outcome, None)

    def finish(self) -> CalibrationResult:
        """Evaluate the captured frames. Call once the capture time has passed."""
        if self._result is not None:
            return self._result
        valid, total = self._valid, max(self._total, 1)
        expected = self.duration_s * config.POSE_FPS
        enough = len(valid) >= config.POSTURE_CALIBRATION_MIN_FRAMES
        share = len(valid) / max(total, expected * 0.5)
        sizes = {(m.frame_width, m.frame_height) for m in valid}
        if not enough or share < config.POSTURE_CALIBRATION_MIN_VALID or len(sizes) != 1:
            return self._finish(CalibrationOutcome.NOT_VISIBLE, None)

        centre = median_measurement(valid)
        provisional = PostureBaseline(
            centre.frame_width, centre.frame_height, centre.shoulder_tilt, centre.head_lateral,
            centre.head_height, centre.shoulder_mid_x, centre.shoulder_mid_y, centre.shoulder_width,
        )
        # Movement: the robust spread of each measure, in tolerance units, must stay small.
        tolerance = config.POSTURE_TOLERANCE
        per_measure = {key: [] for key in MEASURES}
        for m in valid:
            for key, value in deviations(m, provisional).items():
                per_measure[key].append(value)
        for key, values in per_measure.items():
            if _robust_spread(values) / tolerance[key] > config.POSTURE_CALIBRATION_MAX_SPREAD:
                return self._finish(CalibrationOutcome.MOVED, None)
        # And most frames must sit close to the median, so one long shift is caught too.
        far = sum(
            1 for i in range(len(valid))
            if max(abs(per_measure[k][i]) / tolerance[k] for k in MEASURES) > 1.0
        )
        if far > 0.2 * len(valid):
            return self._finish(CalibrationOutcome.MOVED, None)

        baseline = PostureBaseline(
            provisional.frame_width, provisional.frame_height, provisional.shoulder_tilt,
            provisional.head_lateral, provisional.head_height, provisional.shoulder_mid_x,
            provisional.shoulder_mid_y, provisional.shoulder_width,
            samples=len(valid), created=datetime.now().isoformat(timespec="seconds"),
        )
        return self._finish(CalibrationOutcome.SUCCESS, baseline)

    def _finish(self, outcome: str, baseline: Optional[PostureBaseline]) -> CalibrationResult:
        if self._result is None:
            self._result = CalibrationResult(outcome, baseline, len(self._valid), self._total, MESSAGES[outcome])
        return self._result

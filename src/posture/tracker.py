"""Live posture tracking against the personal baseline. Pure Python, caller-supplied time.

Each measure is smoothed with a rolling median over a few seconds, so single frames do not
count. The overall deviation is the largest smoothed difference, in tolerance units.

The posture score moves gradually:

  * while you are out of alignment, a penalty builds up at a limited rate, and until the
    deviation has lasted POSTURE_SUSTAIN_S it is capped, so a brief movement costs little;
  * once the deviation is sustained the full penalty can apply;
  * back in alignment, the penalty drains away over POSTURE_RECOVER_S.

Missing landmarks are never treated as poor posture. The last reading is kept briefly, then
posture is reported as unavailable and left out of the wellness score.
"""

from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional, Tuple

import config
from posture.features import (
    PostureBaseline,
    PostureMeasurement,
    describe,
    deviations,
    median_measurement,
    normalised,
)

_MAX_STEP_S = 1.0          # Longest time step counted between two usable samples.
_MIN_WINDOW_SAMPLES = 3
_UNSUSTAINED_MAX_PENALTY = 30.0   # Points: the most a not-yet-sustained deviation can cost.


class PostureState:
    DISABLED = "disabled"                 # Feature off or pose model unavailable.
    NOT_CALIBRATED = "not_calibrated"
    MISMATCH = "mismatch"                 # Calibrated at a different camera resolution.
    MEASURING = "measuring"               # Calibrated, waiting for enough samples.
    UNAVAILABLE = "unavailable"           # Landmarks lost.
    GOOD = "good"
    SHIFTED = "shifted"                   # Out of alignment, not (yet) sustained.
    SUSTAINED = "sustained"               # Out of alignment for a sustained period.
    RECOVERING = "recovering"             # Back in alignment, penalty draining away.


STATUS_TEXT = {
    PostureState.DISABLED: "Posture monitoring is off",
    PostureState.NOT_CALIBRATED: "Not calibrated",
    PostureState.MISMATCH: "Calibration is for a different camera setting. Recalibrate.",
    PostureState.MEASURING: "Measuring...",
    PostureState.UNAVAILABLE: "Unavailable: head and shoulders not visible",
    PostureState.GOOD: "Good alignment",
    PostureState.SHIFTED: "Temporary shift",
    PostureState.SUSTAINED: "Sustained deviation",
    PostureState.RECOVERING: "Returning to alignment",
}

SCORED_STATES = (PostureState.GOOD, PostureState.SHIFTED, PostureState.SUSTAINED, PostureState.RECOVERING)


@dataclass(frozen=True)
class PostureReading:
    """The posture indicator at one moment. ``score`` is None when posture cannot be scored."""

    state: str
    score: Optional[float]
    deviation: Optional[float]      # Smoothed deviation in tolerance units (1.0 = at the threshold).
    detail: str
    calibrated: bool
    held: bool = False              # Showing the last reading during a brief tracking loss.

    @property
    def status(self) -> str:
        return STATUS_TEXT.get(self.state, self.state)

    @property
    def available(self) -> bool:
        return self.score is not None


def _ramp_score(deviation: float) -> float:
    """100 at the threshold or below, 0 at POSTURE_DEVIATION_POOR, linear in between."""
    low, high = config.POSTURE_DEVIATION_THRESHOLD, config.POSTURE_DEVIATION_POOR
    if deviation <= low:
        return 100.0
    if deviation >= high:
        return 0.0
    return 100.0 * (high - deviation) / (high - low)


class PostureTracker:
    def __init__(self, baseline: Optional[PostureBaseline] = None, enabled: bool = True) -> None:
        self._enabled = enabled
        self.set_baseline(baseline)

    # --- Configuration -------------------------------------------------------
    @property
    def baseline(self) -> Optional[PostureBaseline]:
        return self._baseline

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def set_baseline(self, baseline: Optional[PostureBaseline]) -> None:
        """A new baseline (or None) starts tracking afresh."""
        self._baseline = baseline
        self._window: Deque[Tuple[float, PostureMeasurement]] = deque()
        self._last_valid_t: Optional[float] = None
        self._mismatch = False
        self._deviation: Optional[float] = None
        self._worst: Tuple[str, float] = ("", 0.0)
        self._penalty = 0.0
        self._out_s = 0.0          # Time out of alignment (reset when back in alignment).
        self._in_s = 0.0           # Time back in alignment while sustained.
        self._sustained = False

    # --- Input ---------------------------------------------------------------
    def update(self, now: float, measurement: Optional[PostureMeasurement]) -> None:
        if self._baseline is None or not self._enabled:
            return
        if measurement is None:
            if self._last_valid_t is not None and now - self._last_valid_t >= config.POSTURE_RESET_S:
                self._clear_tracking()
            return
        if not self._baseline.matches(measurement):
            self._mismatch = True
            return
        self._mismatch = False

        dt = 0.0 if self._last_valid_t is None else max(0.0, min(now - self._last_valid_t, _MAX_STEP_S))
        self._last_valid_t = now
        self._window.append((now, measurement))
        cutoff = now - config.POSTURE_WINDOW_S
        while self._window and self._window[0][0] < cutoff:
            self._window.popleft()
        if len(self._window) < _MIN_WINDOW_SAMPLES:
            return

        smoothed = median_measurement([m for _, m in self._window])
        signed = deviations(smoothed, self._baseline)
        units = normalised(signed)
        key = max(units, key=units.get)
        self._deviation = units[key]
        self._worst = (key, signed[key])
        self._advance(dt)

    def _advance(self, dt: float) -> None:
        d = self._deviation
        threshold, recover = config.POSTURE_DEVIATION_THRESHOLD, config.POSTURE_RECOVER_THRESHOLD
        if d > threshold:
            self._out_s += dt
            self._in_s = 0.0
            if self._out_s >= config.POSTURE_SUSTAIN_S:
                self._sustained = True
            target = 100.0 - _ramp_score(d)
        elif d < recover:
            self._out_s = 0.0
            self._in_s += dt
            if self._sustained and self._in_s >= config.POSTURE_RECOVER_S:
                self._sustained = False
            target = 0.0
        else:
            target = self._penalty        # In the hysteresis band: hold.

        if not self._sustained:
            target = min(target, _UNSUSTAINED_MAX_PENALTY)
        rise = 100.0 / max(config.POSTURE_SUSTAIN_S, 1e-6) * dt
        fall = 100.0 / max(config.POSTURE_RECOVER_S, 1e-6) * dt
        if target > self._penalty:
            self._penalty = min(target, self._penalty + rise)
        else:
            self._penalty = max(target, self._penalty - fall)

    def _clear_tracking(self) -> None:
        """After a long absence, old measurements and the penalty no longer describe you."""
        self._window.clear()
        self._last_valid_t = None
        self._deviation = None
        self._penalty = 0.0
        self._out_s = self._in_s = 0.0
        self._sustained = False

    # --- Output --------------------------------------------------------------
    def reading(self, now: float) -> PostureReading:
        calibrated = self._baseline is not None
        if not self._enabled:
            return PostureReading(PostureState.DISABLED, None, None, "", calibrated)
        if not calibrated:
            return PostureReading(PostureState.NOT_CALIBRATED, None, None, "Calibrate to start posture monitoring", False)
        if self._mismatch:
            return PostureReading(PostureState.MISMATCH, None, None, "", True)
        lost_for = None if self._last_valid_t is None else now - self._last_valid_t
        if self._deviation is None:
            if lost_for is not None and lost_for > config.POSTURE_HOLD_S:
                return PostureReading(PostureState.UNAVAILABLE, None, None, "", True)
            state = PostureState.MEASURING if self._last_valid_t is not None else PostureState.UNAVAILABLE
            return PostureReading(state, None, None, "", True)
        if lost_for is not None and lost_for > config.POSTURE_HOLD_S:
            return PostureReading(PostureState.UNAVAILABLE, None, None, "", True)

        d = self._deviation
        if self._sustained:
            state = PostureState.SUSTAINED if d >= config.POSTURE_RECOVER_THRESHOLD else PostureState.RECOVERING
        elif d > config.POSTURE_DEVIATION_THRESHOLD:
            state = PostureState.SHIFTED
        elif self._penalty > 0.5:
            state = PostureState.RECOVERING
        else:
            state = PostureState.GOOD
        key, signed = self._worst
        detail = describe(key, signed) if d > config.POSTURE_RECOVER_THRESHOLD else "Close to your baseline"
        held = lost_for is not None and lost_for > 1.0
        return PostureReading(state, 100.0 - self._penalty, d, detail, True, held=held)

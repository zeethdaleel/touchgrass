"""Rolling blink-rate estimate and sustained-low-rate detection.

Time is supplied by the caller (monotonic seconds), so the logic can be tested
with synthetic timestamps. Only time with a tracked face counts toward the
rate, so tracking gaps do not dilute it.

Settings are read from ``config`` when a tracker is created.
"""

import math
from collections import deque
from typing import Deque, Optional, Tuple

import config


class BlinkState:
    WARMING_UP = "warming_up"        # Not enough tracked time for a reliable rate.
    NORMAL = "normal"
    LOW = "low"                      # Rate below the low threshold, not yet sustained.
    SUSTAINED_LOW = "sustained_low"  # Low for long enough to count as a sustained period.


class BlinkRateTracker:
    """Blinks per minute over a rolling window, with smoothing."""

    def __init__(self) -> None:
        self._window_s = config.BLINK_RATE_WINDOW_S
        self._min_observed_s = config.BLINK_RATE_MIN_OBSERVED_S
        self._grace_s = config.BLINK_TRACKING_GRACE_S
        self._max_gap_s = config.BLINK_MAX_FRAME_GAP_S
        self._reset_absence_s = config.BLINK_RESET_ABSENCE_S
        self._smoothing_s = config.BLINK_RATE_SMOOTHING_S
        self._low_threshold = config.BLINK_LOW_THRESHOLD
        self._recover_threshold = config.BLINK_LOW_RECOVER_THRESHOLD
        self._sustain_s = config.BLINK_LOW_SUSTAIN_S
        self._recover_s = config.BLINK_LOW_RECOVER_S
        self.reset()

    def reset(self) -> None:
        """Forget everything, as at the start of a monitoring session."""
        self._blinks: Deque[float] = deque()
        self._observed: Deque[Tuple[float, float]] = deque()  # (timestamp, tracked seconds)
        self._observed_total = 0.0
        self._last_t: Optional[float] = None
        self._face_prev = False
        self._stable_since: Optional[float] = None
        self._absent_since: Optional[float] = None
        self._smoothed: Optional[float] = None
        self._raw: Optional[float] = None
        self._low_accum = 0.0
        self._ok_accum = 0.0
        self._sustained = False

    # --- Properties ----------------------------------------------------------
    @property
    def rate(self) -> Optional[float]:
        """Smoothed blinks per minute, or None while calibrating."""
        return self._smoothed

    @property
    def raw_rate(self) -> Optional[float]:
        """Unsmoothed window rate, or None while calibrating."""
        return self._raw

    @property
    def observed_s(self) -> float:
        """Tracked seconds currently inside the window."""
        return self._observed_total

    @property
    def warmup_remaining_s(self) -> float:
        return max(0.0, self._min_observed_s - self._observed_total)

    @property
    def state(self) -> str:
        if self._smoothed is None:
            return BlinkState.WARMING_UP
        if self._sustained:
            return BlinkState.SUSTAINED_LOW
        if self._smoothed < self._low_threshold:
            return BlinkState.LOW
        return BlinkState.NORMAL

    def absent_for(self, now: float) -> float:
        """Seconds the face has been missing, or 0 while it is present."""
        return 0.0 if self._absent_since is None else max(0.0, now - self._absent_since)

    # --- Updates -------------------------------------------------------------
    def update(self, now: float, face_present: bool, blinked: bool = False) -> None:
        """Feed one frame. ``blinked`` is True when this frame completed a blink."""
        previous_t = self._last_t
        self._last_t = now
        counted_step = 0.0

        if face_present:
            if not self._face_prev:
                self._stable_since = now  # Face (re)acquired: wait out the grace period.
            self._absent_since = None
            counting = now - self._stable_since >= self._grace_s
            if counting:
                if previous_t is not None and self._face_prev:
                    counted_step = min(max(0.0, now - previous_t), self._max_gap_s)
                    self._observed.append((now, counted_step))
                    self._observed_total += counted_step
                if blinked:
                    self._blinks.append(now)
        else:
            self._stable_since = None
            if self._absent_since is None:
                self._absent_since = now
            if now - self._absent_since >= self._reset_absence_s and (
                self._observed or self._blinks or self._smoothed is not None
            ):
                self._clear_window()

        self._face_prev = face_present
        self._prune(now)
        self._update_rate(counted_step)

    def expire(self, now: float) -> None:
        """Drop readings that have aged out of the window as of ``now``, without adding time.

        Used after a pause (a break): no frames were processed meanwhile, so nothing else would
        remove old readings, and they must not be reported as current.
        """
        self._last_t = now if self._last_t is not None else None
        self._prune(now)
        self._update_rate(0.0)

    def _clear_window(self) -> None:
        """Drop stale data after a long absence, but keep the absence timer running."""
        absent_since = self._absent_since
        self.reset()
        self._absent_since = absent_since

    def _prune(self, now: float) -> None:
        cutoff = now - self._window_s
        while self._blinks and self._blinks[0] < cutoff:
            self._blinks.popleft()
        while self._observed and self._observed[0][0] < cutoff:
            _, step = self._observed.popleft()
            self._observed_total -= step
        if not self._observed:
            self._observed_total = 0.0  # Avoid accumulated floating-point drift.

    def _update_rate(self, step: float) -> None:
        if self._observed_total < self._min_observed_s:
            self._raw = None
            self._smoothed = None
            self._sustained = False
            self._low_accum = 0.0
            self._ok_accum = 0.0
            return

        self._raw = len(self._blinks) / self._observed_total * 60.0
        if self._smoothed is None:
            self._smoothed = self._raw
        elif step > 0.0:
            # Smooth only while tracking, so a lost face freezes the estimate.
            alpha = 1.0 - math.exp(-step / self._smoothing_s) if self._smoothing_s > 0 else 1.0
            self._smoothed += (self._raw - self._smoothed) * alpha

        if step > 0.0:
            self._update_sustained(step)

    def _update_sustained(self, step: float) -> None:
        """Track sustained low blinking with hysteresis, in tracked (not wall-clock) time."""
        rate = self._smoothed
        if not self._sustained:
            self._low_accum = self._low_accum + step if rate < self._low_threshold else 0.0
            if self._low_accum >= self._sustain_s:
                self._sustained = True
                self._ok_accum = 0.0
        else:
            self._ok_accum = self._ok_accum + step if rate >= self._recover_threshold else 0.0
            if self._ok_accum >= self._recover_s:
                self._sustained = False
                self._low_accum = 0.0

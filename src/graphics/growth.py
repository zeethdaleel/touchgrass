"""Eases a grass growth level toward a target. No Qt dependency."""

import math
from typing import Optional

import config


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


class GrowthSmoother:
    """Exponential easing of a 0..1 growth level."""

    def __init__(self, tau_s: Optional[float] = None, value: float = 0.0) -> None:
        self._tau_s = config.GRASS_GROWTH_SMOOTHING_S if tau_s is None else tau_s
        self._value = _clamp01(value)
        self._target = self._value

    @property
    def value(self) -> float:
        return self._value

    @property
    def target(self) -> float:
        return self._target

    def set_target(self, target: float) -> None:
        self._target = _clamp01(target)

    def set_value(self, value: float) -> None:
        """Jump to a level with no easing. The target moves with it."""
        self._value = self._target = _clamp01(value)

    def advance(self, dt: float) -> float:
        """Move toward the target by ``dt`` seconds of easing and return the new level."""
        if self._tau_s <= 0.0:
            self._value = self._target
        else:
            self._value += (self._target - self._value) * (1.0 - math.exp(-max(dt, 0.0) / self._tau_s))
            if abs(self._target - self._value) < 1e-4:
                self._value = self._target
        return self._value

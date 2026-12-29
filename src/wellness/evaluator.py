"""Wellness scoring. A transparent, heuristic 0-100 score.

Each indicator is mapped to 0..100 with a linear ramp between two configured
points. The overall score is the weighted mean of the indicators that have a
valid measurement, then smoothed over time. Unavailable indicators are left out
and never counted as healthy.

This is an approximate digital wellness indicator, not a medical assessment.
Settings are read from ``config`` when an evaluator is created.
"""

import math
from typing import Mapping, Optional, Tuple

import config

OVERALL_UNAVAILABLE = "Unavailable"


def ramp(value: float, zero_at: float, full_at: float) -> float:
    """Linear 0..100 ramp: 0 at ``zero_at`` and 100 at ``full_at`` (either order)."""
    if full_at == zero_at:
        return 100.0 if value >= full_at else 0.0
    fraction = (value - zero_at) / (full_at - zero_at)
    return 100.0 * max(0.0, min(1.0, fraction))


def blink_score(rate: float, sustained_low: bool = False) -> float:
    """Blink indicator from blinks/min. Capped while a sustained low rate is detected."""
    score = ramp(rate, config.BLINK_RATE_POOR, config.BLINK_RATE_GOOD)
    if sustained_low:
        score = min(score, config.BLINK_SUSTAINED_LOW_SCORE_CAP)
    return score


def session_score(uninterrupted_s: float) -> float:
    """Session indicator from uninterrupted monitoring time: falls gradually as it grows."""
    minutes = max(0.0, uninterrupted_s) / 60.0
    return ramp(minutes, config.SESSION_ZERO_SCORE_MIN, config.SESSION_FULL_SCORE_MIN)


def growth_from_score(score: Optional[float]) -> float:
    """Grass growth 0..1 from an overall score: none when good, full when poor.

    With no score there is nothing to show, so growth is 0.
    """
    if score is None:
        return 0.0
    return ramp(score, config.WELLNESS_GRASS_NONE_ABOVE, config.WELLNESS_GRASS_FULL_BELOW) / 100.0


def label_for(score: Optional[float]) -> str:
    if score is None:
        return OVERALL_UNAVAILABLE
    if score >= config.WELLNESS_LABEL_GOOD:
        return "Good"
    if score >= config.WELLNESS_LABEL_FAIR:
        return "Fair"
    return "Low"


def configured_weights() -> Mapping[str, float]:
    """Indicator weights from config, normalised to sum to 1."""
    raw = {
        "blink": max(0.0, config.WELLNESS_WEIGHT_BLINK),
        "session": max(0.0, config.WELLNESS_WEIGHT_SESSION),
        "posture": max(0.0, config.WELLNESS_WEIGHT_POSTURE),
    }
    total = sum(raw.values())
    if total <= 0.0:
        return {key: 1.0 / len(raw) for key in raw}
    return {key: value / total for key, value in raw.items()}


class WellnessEvaluator:
    """Combines indicator scores into a smoothed overall score."""

    def __init__(self) -> None:
        self._weights = dict(configured_weights())
        self._fall_tau_s = config.WELLNESS_FALL_TAU_S
        self._rise_tau_s = config.WELLNESS_RISE_TAU_S
        self._max_step_s = config.WELLNESS_MAX_STEP_S
        self._score: Optional[float] = None
        self._last_t: Optional[float] = None
        self._target: Optional[float] = None
        self._basis: Tuple[str, ...] = ()

    @property
    def weights(self) -> Mapping[str, float]:
        return self._weights

    def effective_weights(self, scores: Mapping[str, Optional[float]]) -> Mapping[str, float]:
        """Each indicator's share of the overall score, with unavailable indicators left out
        and the others renormalised (so their ratio is unchanged). Unavailable ones get 0."""
        used = {k for k, v in scores.items() if v is not None and self._weights.get(k, 0.0) > 0.0}
        total = sum(self._weights[k] for k in used)
        return {k: (self._weights.get(k, 0.0) / total if k in used and total > 0 else 0.0) for k in scores}

    @property
    def score(self) -> Optional[float]:
        """Smoothed overall score, or None until at least one indicator was available."""
        return self._score

    @property
    def target(self) -> Optional[float]:
        """Unsmoothed weighted mean of the available indicators on the last update."""
        return self._target

    @property
    def basis(self) -> Tuple[str, ...]:
        """Keys of the indicators used on the last update."""
        return self._basis

    def update(
        self,
        now: float,
        scores: Mapping[str, Optional[float]],
        hold_up: bool = False,
    ) -> Optional[float]:
        """Update with indicator scores (None = unavailable) and return the overall score.

        With ``hold_up`` the score may still fall but cannot rise. The monitor sets it
        while an indicator that was available is missing, so a tracking loss cannot
        make the score look better than it was.
        """
        used = {k: v for k, v in scores.items() if v is not None and self._weights.get(k, 0.0) > 0.0}
        self._basis = tuple(used)
        if used:
            total_weight = sum(self._weights[k] for k in used)
            self._target = sum(self._weights[k] * used[k] for k in used) / total_weight
        else:
            self._target = None

        dt = 0.0 if self._last_t is None else max(0.0, min(now - self._last_t, self._max_step_s))
        self._last_t = now

        if self._target is None:
            return self._score  # Nothing to score: hold the last value instead of guessing.
        if self._score is None:
            self._score = self._target
            return self._score

        if hold_up and self._target > self._score:
            return self._score
        tau = self._fall_tau_s if self._target < self._score else self._rise_tau_s
        alpha = 1.0 if tau <= 0.0 else 1.0 - math.exp(-dt / tau)
        self._score += (self._target - self._score) * alpha
        return self._score

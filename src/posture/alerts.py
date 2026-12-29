"""When to show a posture correction alert. Pure Python, caller-supplied time.

Input on every update: the tracker's smoothed deviation (a rolling median, so single frames and
quick movements are already filtered out), whether that reading can be trusted, and whether
alerts are blocked right now (monitoring paused, a break, a break reminder).

States
  IDLE        watching; posture is acceptable or the alert is disabled/blocked
  SUSTAINING  deviation above the threshold; the sustain timer is running
  ALERTING    the alert is on screen
  (RECOVERING is a flag while ALERTING: back near the baseline, the recovery timer is running)

Rules
  * Only time with the deviation above ``threshold`` counts toward ``sustain_s``. Between
    ``recover`` and ``threshold`` (the hysteresis band) the timer pauses: it neither counts nor
    resets, so mild leaning after one spike never alerts. Below ``recover`` it resets, so a brief
    movement that returns to your baseline never alerts. Each step counts at most ``_MAX_STEP_S``.
  * Unusable readings (landmarks missing, low confidence, not calibrated) never count as poor.
    They stop and reset the sustain timer, and close a visible alert.
  * The alert closes by itself after ``recover_s`` seconds continuously below ``recover``.
  * Dismiss closes it now. Because you are still slouching it does not return until you have
    genuinely recovered (``recover_s`` below ``recover``) and the cooldown has passed.
  * Snooze closes it and silences alerts for ``snooze_s``. After that, if the deviation is still
    sustained, a new alert follows.
"""
from dataclasses import dataclass
from typing import List, Optional

_MAX_STEP_S = 1.0   # Longest gap between two readings that is counted as poor time.


class AlertState:
    IDLE = "idle"
    SUSTAINING = "sustaining"
    ALERTING = "alerting"


class AlertEventKind:
    SHOWN = "shown"
    HIDDEN = "hidden"


class HideReason:
    RECOVERED = "recovered"
    DISMISSED = "dismissed"
    SNOOZED = "snoozed"
    BLOCKED = "blocked"          # Paused, a break or break reminder started.
    UNAVAILABLE = "unavailable"  # Landmarks or camera lost.
    DISABLED = "disabled"
    RESET = "reset"


@dataclass(frozen=True)
class AlertEvent:
    kind: str
    reason: str = ""


class PostureAlertManager:
    def __init__(
        self,
        threshold: float,
        recover_threshold: float,
        sustain_s: float,
        recover_s: float,
        cooldown_s: float,
        snooze_s: float,
        enabled: bool = True,
    ) -> None:
        self.configure(threshold, recover_threshold, sustain_s, recover_s, cooldown_s, snooze_s, enabled)
        self._state = AlertState.IDLE
        self._poor_s = 0.0               # Time above the threshold (the sustain timer).
        self._last_poor_t: Optional[float] = None
        self._recovering_since: Optional[float] = None
        self._latched = False            # An alert was shown for a deviation that has not genuinely ended.
        self._quiet_until = 0.0          # Cooldown or snooze: no alert before this time.
        self._snoozed = False
        self._last_now: Optional[float] = None

    # --- Configuration -------------------------------------------------------
    def configure(self, threshold, recover_threshold, sustain_s, recover_s, cooldown_s, snooze_s, enabled=True) -> List[AlertEvent]:
        self.threshold = float(threshold)
        self.recover_threshold = min(float(recover_threshold), self.threshold)
        self.sustain_s = float(sustain_s)
        self.recover_s = float(recover_s)
        self.cooldown_s = float(cooldown_s)
        self.snooze_s = float(snooze_s)
        was_enabled = getattr(self, "enabled", enabled)
        self.enabled = bool(enabled)
        if was_enabled and not self.enabled and getattr(self, "_state", None) is not None:
            return self.reset(HideReason.DISABLED)
        return []

    # --- Read-only state -----------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    @property
    def alerting(self) -> bool:
        return self._state == AlertState.ALERTING

    @property
    def recovering(self) -> bool:
        return self.alerting and self._recovering_since is not None

    @property
    def latched(self) -> bool:
        return self._latched

    @property
    def snoozed(self) -> bool:
        return self._snoozed and self._last_now is not None and self._last_now < self._quiet_until

    def quiet_remaining_s(self, now: float) -> float:
        return max(0.0, self._quiet_until - now)

    # --- Input ---------------------------------------------------------------
    def update(self, now: float, deviation: Optional[float], usable: bool, blocked: bool = False) -> List[AlertEvent]:
        """Advance with one reading. ``deviation`` is None or ``usable`` False when posture is unknown."""
        self._last_now = now
        if not self.enabled:
            return []
        if blocked:
            return self.reset(HideReason.BLOCKED)
        if not usable or deviation is None:
            return self.reset(HideReason.UNAVAILABLE)
        if deviation < self.recover_threshold:
            return self._on_good(now)
        self._recovering_since = None
        if deviation > self.threshold:
            return self._on_poor(now)
        # Hysteresis band: the sustain timer pauses, a visible alert stays.
        self._last_poor_t = None
        return []

    def _on_good(self, now: float) -> List[AlertEvent]:
        self._clear_timer()
        if self._state == AlertState.SUSTAINING:
            self._state = AlertState.IDLE
        if self._recovering_since is None:
            self._recovering_since = now
        if now - self._recovering_since >= self.recover_s:
            self._latched = False        # Genuinely recovered: the next deviation may alert again.
            if self.alerting:
                return self._hide(now, HideReason.RECOVERED, cooldown=True)
        return []

    def _on_poor(self, now: float) -> List[AlertEvent]:
        if self.alerting or self._latched:
            return []
        if now < self._quiet_until:
            self._clear_timer()   # The sustain timer runs only when alerts are allowed.
            self._state = AlertState.IDLE
            return []
        if self._last_poor_t is not None:
            self._poor_s += max(0.0, min(now - self._last_poor_t, _MAX_STEP_S))
        self._last_poor_t = now
        self._state = AlertState.SUSTAINING
        if self._poor_s >= self.sustain_s:
            self._state = AlertState.ALERTING
            self._latched = True
            self._snoozed = False
            self._clear_timer()
            self._recovering_since = None
            return [AlertEvent(AlertEventKind.SHOWN)]
        return []

    # --- Actions -------------------------------------------------------------
    def dismiss(self, now: float) -> List[AlertEvent]:
        """The user closed the alert. It stays latched until the posture genuinely recovers."""
        self._last_now = now
        if not self.alerting:
            return []
        return self._hide(now, HideReason.DISMISSED, cooldown=True)

    def snooze(self, now: float) -> List[AlertEvent]:
        """Silence alerts for ``snooze_s``. A deviation that is still there alerts again afterwards."""
        self._last_now = now
        if not self.alerting:
            return []
        events = self._hide(now, HideReason.SNOOZED, cooldown=False)
        self._quiet_until = now + self.snooze_s
        self._snoozed = True
        self._latched = False
        return events

    def reset(self, reason: str = HideReason.RESET) -> List[AlertEvent]:
        """Forget progress (monitoring stopped, blocked, readings lost). Cooldown and snooze stay."""
        was_alerting = self.alerting
        self._state = AlertState.IDLE
        self._clear_timer()
        self._recovering_since = None
        self._latched = False
        return [AlertEvent(AlertEventKind.HIDDEN, reason)] if was_alerting else []

    def _clear_timer(self) -> None:
        self._poor_s = 0.0
        self._last_poor_t = None

    @property
    def sustained_s(self) -> float:
        """Time counted toward the alert so far."""
        return self._poor_s

    def _hide(self, now: float, reason: str, cooldown: bool) -> List[AlertEvent]:
        self._state = AlertState.IDLE
        self._recovering_since = None
        self._clear_timer()
        if cooldown:
            self._quiet_until = max(self._quiet_until, now + self.cooldown_s)
        return [AlertEvent(AlertEventKind.HIDDEN, reason)]

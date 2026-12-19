"""Ties blink-rate tracking, session timing and scoring into one wellness assessment.

The worker thread feeds it one observation per frame and periodically reads a
snapshot. It has no Qt, OpenCV or MediaPipe dependency and owns no threads.
"""

import dataclasses
import math
from typing import Optional

import config
from wellness.blink_rate import BlinkRateTracker, BlinkState
from wellness.evaluator import (
    WellnessEvaluator,
    blink_score,
    growth_from_score,
    label_for,
    session_score,
)
from wellness.models import Indicator, WellnessSnapshot
from wellness.session import SessionTracker

_BLINK_LABEL = "Blink behaviour"
_SESSION_LABEL = "Session duration"


def format_minutes(seconds: float) -> str:
    """Short duration such as '45 s' or '12 min'."""
    if seconds < 60:
        return f"{int(seconds)} s"
    return f"{int(seconds // 60)} min"


class WellnessMonitor:
    """One monitoring session's wellness state. Create a new one for each session."""

    def __init__(self, now: float) -> None:
        self._blink = BlinkRateTracker()
        self._session = SessionTracker()
        self._evaluator = WellnessEvaluator()
        self._hold_s = config.BLINK_HOLD_S
        self._last_blink_score: Optional[float] = None
        self._blink_seen = False  # True once a blink score has been available in this session.
        self._paused = False
        self._face_present = False
        self._session.start(now)
        self._snapshot = self._build_snapshot(now, face_present=False)

    @property
    def paused(self) -> bool:
        return self._paused

    def pause(self, now: float) -> None:
        """A break started. Scores, blink data and the uninterrupted time are held until resume."""
        if self._paused:
            return
        self._paused = True
        self._session.pause(now)
        self._snapshot = self._paused_snapshot(now, self._face_present)

    def resume(self, now: float, credit: float = 0.0) -> None:
        """The break ended. ``credit`` (0..1) is the share of the break that was taken.

        Only the session indicator's input changes, by the credit. The overall score is not set:
        it keeps its value and moves toward the new target at the normal recovery speed. The
        blink rate is rebuilt from new frames, and old readings age out of its window as usual.
        """
        if not self._paused:
            return
        self._paused = False
        self._session.resume(now, credit)
        self._blink.expire(now)  # Readings from before the break may be stale now.
        self._snapshot = self._build_snapshot(now, self._face_present)

    def update(self, now: float, face_present: bool, blinked: bool = False) -> None:
        """Process one frame. ``blinked`` is True when this frame completed a blink."""
        self._face_present = face_present
        if self._paused:
            # Frames taken during a break are not screen-use data: only refresh the clock.
            self._snapshot = self._paused_snapshot(now, face_present)
            return
        self._blink.update(now, face_present, blinked)
        self._session.update(now, face_present)
        self._snapshot = self._build_snapshot(now, face_present)

    def snapshot(self) -> WellnessSnapshot:
        """The assessment as of the last update."""
        return self._snapshot

    def _paused_snapshot(self, now: float, face_present: bool) -> WellnessSnapshot:
        return dataclasses.replace(
            self._snapshot,
            timestamp=now,
            face_present=face_present,
            session_elapsed_s=self._session.elapsed_s(now),
            uninterrupted_s=self._session.uninterrupted_s(now),
            paused=True,
        )

    # --- Indicators ----------------------------------------------------------
    def _blink_indicator(self, now: float, face_present: bool, weight: float) -> Indicator:
        tracker = self._blink
        rate = tracker.rate
        if rate is None:
            if face_present:
                status = f"Calibrating ({math.ceil(tracker.warmup_remaining_s)} s left)"
            else:
                status = "No face detected"
            return Indicator("blink", _BLINK_LABEL, weight, None, status, "Not enough data yet")

        state = tracker.state
        live = blink_score(rate, state == BlinkState.SUSTAINED_LOW)
        detail = f"{rate:.1f} blinks/min"
        if face_present:
            self._last_blink_score = live
            status = {
                BlinkState.NORMAL: "Normal",
                BlinkState.LOW: "Low blink rate",
                BlinkState.SUSTAINED_LOW: "Sustained low blink rate",
            }[state]
            return Indicator("blink", _BLINK_LABEL, weight, live, status, detail)

        # Tracking lost: keep the last reading briefly, then report unavailable.
        if tracker.absent_for(now) <= self._hold_s:
            held = self._last_blink_score if self._last_blink_score is not None else live
            return Indicator(
                "blink", _BLINK_LABEL, weight, held, "No face (holding last reading)", detail, held=True
            )
        return Indicator("blink", _BLINK_LABEL, weight, None, "No face detected", "Last rate is out of date")

    def _session_indicator(self, now: float, weight: float) -> Indicator:
        uninterrupted = self._session.uninterrupted_s(now)
        score = session_score(uninterrupted)
        if self._session.on_break:
            status = "Break detected"
        elif uninterrupted < config.SESSION_FULL_SCORE_MIN * 60:
            status = "Comfortable"
        elif uninterrupted < config.SESSION_ZERO_SCORE_MIN * 60:
            status = "Getting long"
        else:
            status = "Long session"
        detail = f"Uninterrupted: {format_minutes(uninterrupted)}"
        return Indicator("session", _SESSION_LABEL, weight, score, status, detail)

    # --- Snapshot ------------------------------------------------------------
    def _build_snapshot(self, now: float, face_present: bool) -> WellnessSnapshot:
        weights = self._evaluator.weights
        blink = self._blink_indicator(now, face_present, weights["blink"])
        session = self._session_indicator(now, weights["session"])
        if blink.score is not None:
            self._blink_seen = True
        # Missing blink data after it was available must not make the score look better.
        hold_up = blink.score is None and self._blink_seen
        overall = self._evaluator.update(
            now, {"blink": blink.score, "session": session.score}, hold_up=hold_up
        )

        used = set(self._evaluator.basis)
        if used == {"blink", "session"}:
            basis = "Blink behaviour and session duration"
        elif used == {"session"}:
            basis = "Session duration only (blink data unavailable)"
            if hold_up:
                basis = "Session duration only (blink data unavailable; the score cannot rise yet)"
        elif used == {"blink"}:
            basis = "Blink behaviour only"
        else:
            basis = "No data"

        return WellnessSnapshot(
            timestamp=now,
            face_present=face_present,
            overall_score=overall,
            overall_label=label_for(overall),
            growth=growth_from_score(overall),
            basis=basis,
            blink_rate=self._blink.rate,
            blink_state=self._blink.state,
            blink_status=blink.status,
            session_elapsed_s=self._session.elapsed_s(now),
            uninterrupted_s=self._session.uninterrupted_s(now),
            on_break=self._session.on_break,
            indicators=(blink, session),
        )

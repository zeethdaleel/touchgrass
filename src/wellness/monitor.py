"""Ties blink-rate tracking, session timing, posture and scoring into one wellness assessment.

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
from posture.tracker import PostureReading, PostureState
_BLINK_LABEL = "Blink behaviour"
_SESSION_LABEL = "Session duration"
_POSTURE_LABEL = "Posture alignment"
_LABELS = {"blink": "blink behaviour", "session": "session duration", "posture": "posture"}
# Posture states in which the user is calibrated but cannot be measured at the moment.
_POSTURE_MISSING = (PostureState.UNAVAILABLE, PostureState.MEASURING)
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
        self._posture: Optional[PostureReading] = None
        self._posture_seen_at: Optional[float] = None   # Last time posture had a score.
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

    def update(
        self,
        now: float,
        face_present: bool,
        blinked: bool = False,
        posture: Optional[PostureReading] = None,
    ) -> None:
        """Process one frame. ``blinked`` is True when this frame completed a blink.

        ``posture`` is the latest posture reading, or None if posture is not being measured.
        """
        self._face_present = face_present
        self._posture = posture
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

    def _posture_indicator(self, weight: float) -> Indicator:
        reading = self._posture
        if reading is None:
            return Indicator("posture", _POSTURE_LABEL, weight, None, "Not calibrated", "Calibrate to include posture")
        if reading.score is None:
            return Indicator("posture", _POSTURE_LABEL, weight, None, reading.status, "")
        deviation = reading.deviation if reading.deviation is not None else 0.0
        detail = f"Deviation {deviation:.1f}x tolerance"
        return Indicator("posture", _POSTURE_LABEL, weight, reading.score, reading.status, detail, held=reading.held)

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
        posture = self._posture_indicator(weights["posture"])
        if blink.score is not None:
            self._blink_seen = True
        if posture.score is not None:
            self._posture_seen_at = now
        # Missing data after it was available must not make the score look better. For posture
        # this lasts a limited time, so a camera that cannot see your shoulders does not freeze
        # the score for the rest of the session.
        posture_gap = (
            posture.score is None
            and self._posture is not None
            and self._posture.state in _POSTURE_MISSING
            and self._posture_seen_at is not None
            and now - self._posture_seen_at < config.POSTURE_MISSING_HOLD_S
        )
        blink_gap = blink.score is None and self._blink_seen
        hold_up = blink_gap or posture_gap
        scores = {"blink": blink.score, "session": session.score, "posture": posture.score}
        overall = self._evaluator.update(now, scores, hold_up=hold_up)
        shares = self._evaluator.effective_weights(scores)
        blink, session, posture = (
            dataclasses.replace(ind, weight=shares[ind.key]) for ind in (blink, session, posture)
        )
        basis = self._basis(set(self._evaluator.basis), hold_up)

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
            indicators=(blink, session, posture),
            posture=self._posture,
        )

    @staticmethod
    def _basis(used: set, hold_up: bool) -> str:
        """Which indicators the overall score is built from, in plain words."""
        if not used:
            return "No data"
        names = [_LABELS[k] for k in ("blink", "session", "posture") if k in used]
        if len(names) == 1:
            text = f"{names[0].capitalize()} only"
        else:
            text = (", ".join(names[:-1]) + " and " + names[-1]).capitalize()
        notes = []
        if "blink" not in used:
            notes.append("blink data unavailable")
        if hold_up:
            notes.append("the score cannot rise yet")
        return f"{text} ({'; '.join(notes)})" if notes else text

"""Immutable data passed from the monitoring worker to the interface.

The classes hold only plain values, so a snapshot can cross threads safely
through a Qt signal. This module has no Qt, OpenCV or MediaPipe dependency.
"""

from dataclasses import dataclass
from typing import Any, Optional, Tuple


@dataclass(frozen=True)
class Indicator:
    """One part of the wellness assessment."""

    key: str                  # "blink", "session" or "posture"
    label: str                # Human-readable name.
    weight: float             # Share of the overall score right now, 0..1 (0 when not counted).
    score: Optional[float]    # 0..100, or None when no valid measurement exists.
    status: str               # Short text, so state is never shown by colour alone.
    detail: str               # For example "12.4 blinks/min".
    held: bool = False        # True when showing the last reading during a brief tracking loss.


@dataclass(frozen=True)
class WellnessSnapshot:
    """The wellness assessment at one moment of a monitoring session."""

    timestamp: float                  # Monotonic seconds, the same clock the worker uses.
    face_present: bool
    overall_score: Optional[float]    # Smoothed 0..100, or None when nothing could be scored.
    overall_label: str                # "Good", "Fair", "Low" or "Unavailable".
    growth: float                     # Grass growth 0..1 derived from the overall score.
    basis: str                        # Which indicators the overall score is built from.
    blink_rate: Optional[float]       # Smoothed blinks/min, or None while calibrating or after a reset.
    blink_state: str                  # A BlinkState value.
    blink_status: str                 # Human-readable blink monitoring status.
    session_elapsed_s: float          # Time since this monitoring session started.
    uninterrupted_s: float            # Time since the session started or a detected break.
    on_break: bool                    # True while the face has been absent long enough to count as a break.
    indicators: Tuple[Indicator, ...]
    paused: bool = False              # True during a break the user started: the assessment is held.
    posture: Any = None               # posture.tracker.PostureReading, or None when not provided.

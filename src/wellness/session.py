"""Monitoring-session timing.

This measures the TouchGrass monitoring session only. It is not system-wide
screen time. A long absence of the face counts as a break and restarts the
"uninterrupted" timer. Time is supplied by the caller (monotonic seconds).
"""

from typing import Optional

import config


class SessionTracker:
    def __init__(self) -> None:
        self._break_after_s = config.SESSION_BREAK_ABSENCE_S
        self._start: Optional[float] = None
        self._uninterrupted_start: Optional[float] = None
        self._absent_since: Optional[float] = None
        self._on_break = False

    @property
    def active(self) -> bool:
        return self._start is not None

    @property
    def on_break(self) -> bool:
        return self._on_break

    def start(self, now: float) -> None:
        """Begin a new session. Any earlier session state is discarded."""
        self._start = now
        self._uninterrupted_start = now
        self._absent_since = None
        self._on_break = False

    def stop(self) -> None:
        self._start = None
        self._uninterrupted_start = None
        self._absent_since = None
        self._on_break = False

    def update(self, now: float, face_present: bool) -> None:
        if not self.active:
            return
        if face_present:
            if self._on_break:
                # The user came back after a break: the uninterrupted timer restarts now.
                self._on_break = False
                self._uninterrupted_start = now
            self._absent_since = None
            return
        if self._absent_since is None:
            self._absent_since = now
        if not self._on_break and now - self._absent_since >= self._break_after_s:
            self._on_break = True

    def elapsed_s(self, now: float) -> float:
        """Seconds since the session started (0 when no session is active)."""
        return 0.0 if self._start is None else max(0.0, now - self._start)

    def uninterrupted_s(self, now: float) -> float:
        """Seconds since the session started or the last detected break (0 during a break)."""
        if self._uninterrupted_start is None or self._on_break:
            return 0.0
        return max(0.0, now - self._uninterrupted_start)

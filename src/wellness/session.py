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
        self._paused = False
        self._frozen_uninterrupted_s = 0.0

    @property
    def paused(self) -> bool:
        return self._paused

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
        self._paused = False
        self._frozen_uninterrupted_s = 0.0

    def stop(self) -> None:
        self._start = None
        self._uninterrupted_start = None
        self._absent_since = None
        self._on_break = False
        self._paused = False
        self._frozen_uninterrupted_s = 0.0

    def pause(self, now: float) -> None:
        """A break started: freeze the uninterrupted time so the break does not count as work."""
        if not self.active or self._paused:
            return
        self._frozen_uninterrupted_s = self.uninterrupted_s(now)
        self._paused = True

    def resume(self, now: float, credit: float = 0.0) -> None:
        """The break ended. ``credit`` (0..1) is the share of the break that was taken.

        A full break (credit 1) removes all the uninterrupted time. A part-taken break removes
        the same share, so the session penalty falls gradually and never jumps on its own.
        """
        if not self.active or not self._paused:
            return
        credit = max(0.0, min(1.0, credit))
        remaining = self._frozen_uninterrupted_s * (1.0 - credit)
        self._uninterrupted_start = now - remaining
        self._paused = False
        # Time spent paused is not time away from the camera.
        self._absent_since = None
        self._on_break = False

    def update(self, now: float, face_present: bool) -> None:
        if not self.active or self._paused:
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
        if self._paused:
            return self._frozen_uninterrupted_s
        if self._uninterrupted_start is None or self._on_break:
            return 0.0
        return max(0.0, now - self._uninterrupted_start)

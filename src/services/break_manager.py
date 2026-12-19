"""Break reminders and the break countdown. Pure logic with no Qt dependency.

The manager owns the work timer, the snooze period and the break countdown. The caller
supplies real (monotonic) time. Internally everything runs on a simulated clock that
advances ``time_scale`` times faster than real time, which is how demo mode accelerates
the whole workflow. Durations are in simulated seconds.

States:

    IDLE      no monitoring session
    WORKING   a session is running and the work timer is counting
    REMINDER  a reminder is showing and waits for the user
    BREAK     the user started a break and the countdown is running

Every method that changes state returns a list of events, so a caller can react without
polling. Methods called in the wrong state do nothing and return no events, which is what
prevents duplicate reminders and duplicate break timers.
"""

from dataclasses import dataclass
from typing import List, Optional


class BreakState:
    IDLE = "idle"
    WORKING = "working"
    REMINDER = "reminder"
    BREAK = "break"


class BreakEventKind:
    REMINDER_DUE = "reminder_due"
    REMINDER_CANCELLED = "reminder_cancelled"    # The reminder was withdrawn without a user choice.
    SNOOZED = "snoozed"
    BREAK_STARTED = "break_started"
    BREAK_COMPLETED = "break_completed"
    BREAK_ENDED_EARLY = "break_ended_early"


@dataclass(frozen=True)
class BreakEvent:
    kind: str
    credit: float = 0.0       # Share of the break that counted, 0..1 (break events only).
    planned_s: float = 0.0    # Planned break length, simulated seconds.
    elapsed_s: float = 0.0    # Break time that passed, simulated seconds.
    work_s: float = 0.0       # Work time at the moment of the event, simulated seconds.


class BreakManager:
    def __init__(
        self,
        interval_s: float,
        duration_s: float,
        snooze_s: float,
        enabled: bool = True,
        time_scale: float = 1.0,
    ) -> None:
        self._interval_s = interval_s
        self._duration_s = duration_s
        self._snooze_s = snooze_s
        self._enabled = enabled
        self._scale = max(time_scale, 1e-6)

        self._state = BreakState.IDLE
        self._session_active = False
        self._last_real: Optional[float] = None
        self._work_s = 0.0
        self._snooze_left_s = 0.0
        self._break_planned_s = 0.0
        self._break_elapsed_s = 0.0

    # --- Read-only state -----------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    @property
    def session_active(self) -> bool:
        return self._session_active

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def interval_s(self) -> float:
        return self._interval_s

    @property
    def duration_s(self) -> float:
        return self._duration_s

    @property
    def snooze_s(self) -> float:
        return self._snooze_s

    @property
    def time_scale(self) -> float:
        return self._scale

    @property
    def work_s(self) -> float:
        """Work time since the session started or the last break (simulated seconds)."""
        return self._work_s

    @property
    def snooze_remaining_s(self) -> float:
        return self._snooze_left_s

    @property
    def break_planned_s(self) -> float:
        return self._break_planned_s

    @property
    def break_remaining_s(self) -> float:
        """Countdown of the active break, simulated seconds (0 when no break is active)."""
        if self._state != BreakState.BREAK:
            return 0.0
        return max(0.0, self._break_planned_s - self._break_elapsed_s)

    @property
    def break_active(self) -> bool:
        return self._state == BreakState.BREAK

    @property
    def can_start_break(self) -> bool:
        return self._session_active and self._state in (BreakState.WORKING, BreakState.REMINDER)

    def time_to_reminder_s(self) -> Optional[float]:
        """Simulated seconds until the next reminder, or None when none is expected."""
        if self._state != BreakState.WORKING or not self._enabled:
            return None
        return max(self._interval_s - self._work_s, self._snooze_left_s, 0.0)

    # --- Time ----------------------------------------------------------------
    def _advance(self, now: float) -> List[BreakEvent]:
        """Move the simulated clock to ``now`` and return what happened on the way."""
        if self._last_real is None:
            self._last_real = now
            return []
        dt = max(0.0, now - self._last_real) * self._scale
        self._last_real = now
        if dt <= 0.0:
            return []

        if self._state == BreakState.WORKING:
            self._work_s += dt
            self._snooze_left_s = max(0.0, self._snooze_left_s - dt)
            if self._enabled and self._work_s >= self._interval_s and self._snooze_left_s <= 0.0:
                self._state = BreakState.REMINDER
                return [BreakEvent(BreakEventKind.REMINDER_DUE, work_s=self._work_s)]
        elif self._state == BreakState.REMINDER:
            self._work_s += dt  # The user is still working while the reminder waits.
        elif self._state == BreakState.BREAK:
            self._break_elapsed_s += dt
            if self._break_elapsed_s >= self._break_planned_s:
                return [self._finish_break(completed=True)]
        return []

    def update(self, now: float) -> List[BreakEvent]:
        """Advance time. Call this regularly (every few hundred milliseconds)."""
        return self._advance(now)

    def set_time_scale(self, now: float, scale: float) -> List[BreakEvent]:
        """Change the clock speed from now on (demo mode). Time already passed is unaffected."""
        events = self._advance(now)
        self._scale = max(scale, 1e-6)
        return events

    # --- Settings ------------------------------------------------------------
    def configure(
        self,
        interval_s: Optional[float] = None,
        duration_s: Optional[float] = None,
        snooze_s: Optional[float] = None,
        enabled: Optional[bool] = None,
    ) -> List[BreakEvent]:
        """Apply new settings. A break in progress keeps the length it started with."""
        if interval_s is not None:
            self._interval_s = interval_s
        if duration_s is not None:
            self._duration_s = duration_s
        if snooze_s is not None:
            self._snooze_s = snooze_s
        events: List[BreakEvent] = []
        if enabled is not None:
            self._enabled = enabled
            if not enabled and self._state == BreakState.REMINDER:
                self._state = BreakState.WORKING
                events.append(BreakEvent(BreakEventKind.REMINDER_CANCELLED, work_s=self._work_s))
        return events

    # --- Session -------------------------------------------------------------
    def start_session(self, now: float) -> bool:
        """Begin a monitoring session. Refused while a break is running or a session is active."""
        if self._session_active or self._state == BreakState.BREAK:
            return False
        self._session_active = True
        self._state = BreakState.WORKING
        self._work_s = 0.0
        self._snooze_left_s = 0.0
        self._last_real = now
        return True

    def stop_session(self, now: float) -> List[BreakEvent]:
        """End the session (monitoring stopped or the camera failed).

        A pending reminder is cancelled and the work timer is discarded. A break that is
        already running is the user's own time, so it keeps counting down.
        """
        events = self._advance(now)
        if not self._session_active:
            return events
        self._session_active = False
        self._work_s = 0.0
        self._snooze_left_s = 0.0
        if self._state == BreakState.REMINDER:
            events.append(BreakEvent(BreakEventKind.REMINDER_CANCELLED))
        if self._state != BreakState.BREAK:
            self._state = BreakState.IDLE
        return events

    def note_away_break(self, now: float) -> List[BreakEvent]:
        """The wellness monitor saw the user away long enough to count as a break."""
        events = self._advance(now)
        if self._state not in (BreakState.WORKING, BreakState.REMINDER):
            return events
        self._work_s = 0.0
        self._snooze_left_s = 0.0
        if self._state == BreakState.REMINDER:
            self._state = BreakState.WORKING
            events.append(BreakEvent(BreakEventKind.REMINDER_CANCELLED))
        return events

    # --- User actions --------------------------------------------------------
    def start_break(self, now: float) -> List[BreakEvent]:
        """Start the countdown. Allowed from WORKING (manual break) or REMINDER."""
        events = self._advance(now)
        if not self.can_start_break:
            return events
        self._state = BreakState.BREAK
        self._break_planned_s = self._duration_s
        self._break_elapsed_s = 0.0
        events.append(
            BreakEvent(BreakEventKind.BREAK_STARTED, planned_s=self._break_planned_s, work_s=self._work_s)
        )
        return events

    def snooze(self, now: float) -> List[BreakEvent]:
        """Remind Me Later: hide the reminder and wait for the snooze period."""
        events = self._advance(now)
        if self._state != BreakState.REMINDER:
            return events
        self._state = BreakState.WORKING
        self._snooze_left_s = self._snooze_s
        events.append(BreakEvent(BreakEventKind.SNOOZED, work_s=self._work_s))
        return events

    def end_break_early(self, now: float) -> List[BreakEvent]:
        """End the countdown before it finishes. Only the part that passed counts."""
        events = self._advance(now)
        if self._state != BreakState.BREAK:
            return events
        events.append(self._finish_break(completed=False))
        return events

    # --- Internals -----------------------------------------------------------
    def _finish_break(self, completed: bool) -> BreakEvent:
        planned = self._break_planned_s
        elapsed = min(self._break_elapsed_s, planned)
        credit = 1.0 if completed or planned <= 0 else max(0.0, min(1.0, elapsed / planned))
        work_before = self._work_s
        # The work timer follows the same rule the wellness session uses: a break removes the
        # credited share of the uninterrupted work time.
        self._work_s = work_before * (1.0 - credit)
        self._state = BreakState.WORKING if self._session_active else BreakState.IDLE
        # After an early end the reminder returns only after the snooze period.
        self._snooze_left_s = 0.0 if completed else self._snooze_s
        self._break_elapsed_s = 0.0
        self._break_planned_s = 0.0
        kind = BreakEventKind.BREAK_COMPLETED if completed else BreakEventKind.BREAK_ENDED_EARLY
        return BreakEvent(kind, credit=credit, planned_s=planned, elapsed_s=elapsed, work_s=work_before)

"""Connects the BreakManager (logic) to the reminder window and a Qt timer.

It owns the one reminder window and the one timer, so reminders and countdowns cannot be
duplicated. The rest of the application talks to it through signals:

    break_started()                    a break began: pause the wellness assessment
    break_finished(credit, completed)  a break ended: resume it with this share of credit
    state_changed(state)               a BreakState value changed
    status_changed(text)               one line for the main window
"""

import math
import time
from typing import Callable, Iterable, List, Optional

from PyQt5.QtCore import QObject, QTimer, Qt, pyqtSignal

import config
from app.settings import BreakSettings
from services.break_manager import BreakEvent, BreakEventKind as K, BreakManager, BreakState
from ui.break_dialog import BreakDialog, format_countdown


class BreakController(QObject):
    break_started = pyqtSignal()
    break_finished = pyqtSignal(float, bool)
    state_changed = pyqtSignal(str)
    status_changed = pyqtSignal(str)

    def __init__(
        self,
        settings: BreakSettings,
        clock: Optional[Callable[[], float]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._clock = clock or time.monotonic
        self._settings = settings.validated()
        self._demo = False
        self._manager = BreakManager(
            self._settings.interval_s,
            self._settings.duration_s,
            self._settings.snooze_s,
            self._settings.enabled,
        )
        self._last_state = self._manager.state
        self._last_status = ""

        self._dialog = BreakDialog()
        self._dialog.start_break_clicked.connect(self.start_break)
        self._dialog.snooze_clicked.connect(self.snooze)
        self._dialog.end_early_clicked.connect(self.end_break_early)
        self._dialog.done_clicked.connect(self.acknowledge_completion)

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.CoarseTimer)
        self._timer.setInterval(max(20, int(config.BREAK_TICK_MS)))
        self._timer.timeout.connect(self.tick)
        self._timer.start()

    # --- Read-only state -----------------------------------------------------
    @property
    def dialog(self) -> BreakDialog:
        return self._dialog

    @property
    def manager(self) -> BreakManager:
        return self._manager

    @property
    def state(self) -> str:
        return self._manager.state

    @property
    def break_active(self) -> bool:
        return self._manager.break_active

    @property
    def can_start_break(self) -> bool:
        return self._manager.can_start_break

    @property
    def settings(self) -> BreakSettings:
        return self._settings

    @property
    def demo(self) -> bool:
        return self._demo

    @property
    def status_text(self) -> str:
        return self._status_text()

    # --- Session -------------------------------------------------------------
    def start_session(self) -> bool:
        """A monitoring session started. Refused while a break is running."""
        started = self._manager.start_session(self._clock())
        self._refresh()
        return started

    def stop_session(self) -> None:
        """Monitoring stopped or the camera failed: cancel a pending reminder."""
        self._handle(self._manager.stop_session(self._clock()))
        self._refresh()

    def note_away_break(self) -> None:
        """The wellness monitor saw you away long enough to count as a break."""
        self._handle(self._manager.note_away_break(self._clock()))
        self._refresh()

    # --- Settings and demo mode -----------------------------------------------
    def apply_settings(self, settings: BreakSettings) -> None:
        self._settings = settings.validated()
        self._handle(
            self._manager.configure(
                interval_s=self._settings.interval_s,
                duration_s=self._settings.duration_s,
                snooze_s=self._settings.snooze_s,
                enabled=self._settings.enabled,
            )
        )
        self._refresh()

    def set_demo(self, enabled: bool) -> None:
        """Demo mode runs every break timer faster (simulated time) and says so."""
        self._demo = enabled
        scale = config.BREAK_DEMO_TIME_SCALE if enabled else 1.0
        self._handle(self._manager.set_time_scale(self._clock(), scale))
        self._dialog.set_demo(enabled, scale)
        self._refresh()

    # --- Actions (the window's buttons and the main window call these) --------
    def start_break(self) -> None:
        self._handle(self._manager.start_break(self._clock()))
        self._refresh()

    def snooze(self) -> None:
        self._handle(self._manager.snooze(self._clock()))
        self._refresh()

    def end_break_early(self) -> None:
        self._handle(self._manager.end_break_early(self._clock()))
        self._refresh()

    def acknowledge_completion(self) -> None:
        if self._dialog.mode == BreakDialog.MODE_COMPLETE:
            self._dialog.hide_dialog()

    def tick(self) -> None:
        """Advance the timers. Runs from the Qt timer; tests call it directly with a fake clock."""
        self._handle(self._manager.update(self._clock()))
        self._refresh()

    # --- Events --------------------------------------------------------------
    def _handle(self, events: Iterable[BreakEvent]) -> None:
        for event in events:
            kind = event.kind
            if kind == K.REMINDER_DUE:
                self._dialog.show_reminder(
                    int(round(event.work_s / 60.0)), self._settings.duration_min, self._settings.snooze_min
                )
                self._dialog.present()
            elif kind in (K.SNOOZED, K.REMINDER_CANCELLED):
                if self._dialog.mode == BreakDialog.MODE_REMINDER:
                    self._dialog.hide_dialog()
            elif kind == K.BREAK_STARTED:
                self._dialog.show_break(event.planned_s, event.planned_s)
                self._dialog.present()
                self.break_started.emit()
            elif kind in (K.BREAK_COMPLETED, K.BREAK_ENDED_EARLY):
                completed = kind == K.BREAK_COMPLETED
                self._dialog.show_completion(completed, event.credit)
                self._dialog.present()
                self.break_finished.emit(event.credit, completed)

    def _refresh(self) -> None:
        """Update the countdown, the one-line status and the state signal."""
        manager = self._manager
        if manager.break_active:
            self._dialog.update_countdown(manager.break_remaining_s, manager.break_planned_s)
        status = self._status_text()
        if status != self._last_status:
            self._last_status = status
            self.status_changed.emit(status)
        if manager.state != self._last_state:
            self._last_state = manager.state
            self.state_changed.emit(manager.state)

    def _status_text(self) -> str:
        manager = self._manager
        suffix = f" (simulated {config.BREAK_DEMO_TIME_SCALE:g}x)" if self._demo else ""
        if manager.break_active:
            return f"Break in progress: {format_countdown(manager.break_remaining_s)} left{suffix}"
        if manager.state == BreakState.REMINDER:
            return "Break reminder is waiting"
        if manager.state == BreakState.WORKING:
            if not manager.enabled:
                return "Break reminders are off"
            seconds = manager.time_to_reminder_s() or 0.0
            snoozed = manager.snooze_remaining_s > 0 and manager.work_s >= manager.interval_s
            span = f"{math.ceil(seconds / 60.0)} min" if seconds >= 90 else f"{int(math.ceil(seconds))} s"
            prefix = "Reminder snoozed, back in" if snoozed else "Next break reminder in"
            return f"{prefix} {span}{suffix}"
        return "Break reminders start with monitoring"

    # --- Shutdown ------------------------------------------------------------
    def shutdown(self) -> None:
        """Stop the timer and close the window. Safe to call more than once."""
        self._timer.stop()
        self._dialog.hide_dialog()
        self._dialog.close()

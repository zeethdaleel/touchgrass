"""Connects the PostureAlertManager (logic) to the alert window and a Qt timer.

It owns the one alert window, so alerts cannot be duplicated. It only reads posture; it never
changes the wellness score or the calibration baseline.
    visibility_changed(bool)   the alert appeared or went away (the main window hides the grass overlay)
    status_changed(str)        a short line about alerts for the settings or status area
"""
import time
from typing import Callable, Iterable, Optional

from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal

import config
from app.settings import PostureAlertSettings
from posture.alerts import AlertEvent, AlertEventKind, PostureAlertManager
from posture.tracker import SCORED_STATES
from ui.posture_alert_window import PostureAlertWindow


class PostureAlertController(QObject):
    visibility_changed = pyqtSignal(bool)
    shown = pyqtSignal()
    hidden = pyqtSignal(str)

    def __init__(
        self,
        settings: PostureAlertSettings,
        clock: Optional[Callable[[], float]] = None,
        blocked: Optional[Callable[[], bool]] = None,
        parent: Optional[QObject] = None,
        window: Optional[PostureAlertWindow] = None,
    ) -> None:
        super().__init__(parent)
        self._clock = clock or time.monotonic
        self._blocked = blocked or (lambda: False)
        self._settings = settings.validated()
        self._manager = PostureAlertManager(**self._manager_args(self._settings))
        self._window = window or PostureAlertWindow()
        self._window.set_snooze_minutes(self._settings.snooze_min)
        self._window.dismiss_clicked.connect(self.dismiss)
        self._window.snooze_clicked.connect(self.snooze)
        self._deviation: Optional[float] = None
        self._usable = False
        self._stamp: Optional[float] = None
        self._monitoring = False
        self._closed = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.CoarseTimer)
        self._timer.setInterval(max(20, int(config.POSTURE_ALERT_TICK_MS)))
        self._timer.timeout.connect(self.tick)
        self._timer.start()

    @staticmethod
    def _manager_args(s: PostureAlertSettings) -> dict:
        return dict(
            threshold=s.threshold,
            recover_threshold=config.POSTURE_RECOVER_THRESHOLD,
            sustain_s=s.sustain_s,
            recover_s=s.recover_s,
            cooldown_s=s.cooldown_s,
            snooze_s=s.snooze_s,
            enabled=s.enabled,
        )

    # --- Read-only state -----------------------------------------------------
    @property
    def manager(self) -> PostureAlertManager:
        return self._manager

    @property
    def window(self) -> PostureAlertWindow:
        return self._window

    @property
    def settings(self) -> PostureAlertSettings:
        return self._settings

    @property
    def alert_visible(self) -> bool:
        return self._window.is_shown

    # --- Input ---------------------------------------------------------------
    def set_monitoring(self, monitoring: bool) -> None:
        """Monitoring started or stopped (including camera failure): drop the data and any alert."""
        self._monitoring = monitoring
        if not monitoring:
            self._deviation, self._usable, self._stamp = None, False, None
            self._handle(self._manager.reset("reset"))

    def on_posture(self, status) -> None:
        """A PostureStatus from the worker. Readings are trusted only when the tracker has a fresh,
        scored, not-held measurement from a running pose model."""
        reading = status.reading
        self._stamp = self._clock()
        self._usable = bool(
            status.running and reading.available and not reading.held and reading.state in SCORED_STATES
        )
        self._deviation = reading.deviation if self._usable else None
        self.tick()

    def tick(self) -> None:
        """Advance the timers. Runs from the Qt timer; tests call it directly with a fake clock."""
        if self._closed:
            return
        now = self._clock()
        fresh = self._stamp is not None and now - self._stamp <= config.POSTURE_ALERT_STALE_S
        usable = self._monitoring and self._usable and fresh
        blocked = (not self._monitoring) or bool(self._blocked())
        self._handle(self._manager.update(now, self._deviation if usable else None, usable, blocked))

    # --- Actions -------------------------------------------------------------
    def dismiss(self) -> None:
        self._handle(self._manager.dismiss(self._clock()))

    def snooze(self) -> None:
        self._handle(self._manager.snooze(self._clock()))

    def apply_settings(self, settings: PostureAlertSettings) -> None:
        self._settings = settings.validated()
        self._window.set_snooze_minutes(self._settings.snooze_min)
        self._handle(self._manager.configure(**self._manager_args(self._settings)))

    # --- Events --------------------------------------------------------------
    def _handle(self, events: Iterable[AlertEvent]) -> None:
        for event in events:
            if event.kind == AlertEventKind.SHOWN:
                if not self._window.is_shown:
                    self._window.present()
                    self.visibility_changed.emit(True)
                    self.shown.emit()
            elif event.kind == AlertEventKind.HIDDEN:
                if self._window.is_shown:
                    self._window.dismiss_window()
                    self.visibility_changed.emit(False)
                    self.hidden.emit(event.reason)

    def shutdown(self) -> None:
        """Stop the timer and close the window. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        self._timer.stop()
        was_shown = self._window.is_shown
        self._window.shutdown()
        if was_shown:
            self.visibility_changed.emit(False)

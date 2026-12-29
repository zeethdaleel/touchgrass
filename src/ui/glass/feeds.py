"""What the glass pages read: the latest wellness assessment, its blink-rate history and the break log.

``WellnessFeed`` has the same four calls the main window already makes on its wellness panel
(``set_demo``, ``clear``, ``show_simulated``, ``show_snapshot``), so the window logic is unchanged.
Everything stored here comes from real snapshots. Nothing is saved to disk (see ``BreakLog``).
"""
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional, Tuple

from PyQt5.QtCore import QObject, pyqtSignal

from wellness.models import WellnessSnapshot

_HISTORY_STEP_S = 5.0        # At most one chart point per this many seconds.
_HISTORY_MAX = 400


class WellnessFeed(QObject):
    updated = pyqtSignal()

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__()
        self._clock = clock
        self.demo = False
        self.snapshot: Optional[WellnessSnapshot] = None
        self.simulated_score: Optional[float] = None
        self.message = "Monitoring is stopped. Start monitoring for an assessment."
        self.history: List[Tuple[float, float]] = []     # (snapshot time, blinks per minute)
        self._last_elapsed = 0.0

    # --- The wellness panel interface used by MainWindow ----------------------
    def set_demo(self, enabled: bool) -> None:
        self.demo = enabled
        self.updated.emit()

    def clear(self, message: str) -> None:
        """No live assessment (stopped or not started). The chart keeps the last session until a new one starts."""
        self.snapshot = None
        self.simulated_score = None
        self.message = message
        self.updated.emit()

    def show_simulated(self, score: float) -> None:
        self.snapshot = None
        self.simulated_score = score
        self.message = "Simulated value (demo mode). No live wellness data."
        self.updated.emit()

    def show_snapshot(self, snapshot: WellnessSnapshot, simulated_score: Optional[float] = None) -> None:
        if snapshot.session_elapsed_s < self._last_elapsed - 1.0:
            self.history.clear()                          # A new monitoring session began.
        self._last_elapsed = snapshot.session_elapsed_s
        self.snapshot = snapshot
        self.simulated_score = simulated_score
        if snapshot.blink_rate is not None and not snapshot.paused:
            if not self.history or snapshot.timestamp - self.history[-1][0] >= _HISTORY_STEP_S:
                self.history.append((snapshot.timestamp, snapshot.blink_rate))
                del self.history[:-_HISTORY_MAX]
        self.updated.emit()

    # --- Derived values ---------------------------------------------------------
    @property
    def score(self) -> Optional[float]:
        if self.simulated_score is not None:
            return self.simulated_score
        return None if self.snapshot is None else self.snapshot.overall_score

    @property
    def label(self) -> str:
        if self.simulated_score is not None:
            return "Simulated"
        return "" if self.snapshot is None else self.snapshot.overall_label

    @property
    def basis(self) -> str:
        s = self.snapshot
        if s is None:
            return self.message
        if self.simulated_score is not None:
            return "Simulated value (demo mode). Live values are still measured."
        if s.paused:
            return "Paused during your break. Scores are held and resume afterwards."
        return f"Based on: {s.basis}"

    @property
    def blink_rate(self) -> Optional[float]:
        return None if self.snapshot is None else self.snapshot.blink_rate

    def now(self) -> float:
        """The clock the snapshot timestamps use, for charting."""
        return self._clock()


@dataclass(frozen=True)
class BreakRecord:
    when: datetime
    completed: bool
    credit: float


class BreakLog(QObject):
    """Breaks taken since TouchGrass started. It is deliberately not saved: the app stores only settings
    and the posture calibration, and no history leaves memory."""

    changed = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.records: List[BreakRecord] = []

    def add(self, completed: bool, credit: float, when: Optional[datetime] = None) -> None:
        self.records.insert(0, BreakRecord(when or datetime.now(), completed, credit))
        self.changed.emit()

    def clear(self) -> None:
        self.records.clear()
        self.changed.emit()

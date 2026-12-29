"""Panel that shows the wellness assessment: overall score, blink rate and indicators.

It only displays values it is given. Missing data is shown as an em dash or an
explicit status, never as a healthy-looking number.
"""

from typing import Dict, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QLabel,
    QProgressBar,
    QVBoxLayout,
)

import config
from wellness.models import Indicator, WellnessSnapshot

_UNAVAILABLE = "\u2014"
_DISCLAIMER = (
    "Approximate digital wellness indicator, not a medical assessment. "
    "Session time covers this TouchGrass monitoring session only, not total screen time."
)


def format_duration(seconds: float) -> str:
    """H:MM:SS, for example 0:12:34."""
    total = max(0, int(seconds))
    return f"{total // 3600}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def reserve_lines(label: QLabel, lines: int, extra: int = 0) -> None:
    """Give a word-wrapped label room for ``lines`` lines.

    Qt under-reports the minimum height of wrapped labels, which squeezes the rows below
    them. Reserving the height keeps the layout honest.
    """
    label.setWordWrap(True)
    label.setMinimumHeight(label.fontMetrics().lineSpacing() * lines + extra)


def _bold(label: QLabel, point_size: int) -> None:
    font = label.font()
    font.setPointSize(point_size)
    font.setBold(True)
    label.setFont(font)


class _IndicatorRow:
    """One indicator: caption, a 0..100 bar, and a text status."""

    def __init__(self, grid: QGridLayout, row: int) -> None:
        self.caption = QLabel()
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFixedHeight(14)
        self.status = QLabel()  # One line: the longest status still fits the panel width.
        grid.addWidget(self.caption, row * 2, 0)
        grid.addWidget(self.bar, row * 2, 1)
        grid.addWidget(self.status, row * 2 + 1, 0, 1, 2)

    def show_indicator(self, indicator: Optional[Indicator], weight_text: str, label: str) -> None:
        self.caption.setText(f"{label} ({weight_text})")
        if indicator is None or indicator.score is None:
            self.bar.setValue(0)
            self.bar.setFormat(_UNAVAILABLE)
            self.status.setText(indicator.status if indicator else "")
            return
        self.bar.setValue(round(indicator.score))
        self.bar.setFormat(f"{indicator.score:.0f}")
        self.status.setText(f"{indicator.status}. {indicator.detail}")


class WellnessPanel(QGroupBox):
    def __init__(self, parent=None) -> None:
        super().__init__("Wellness (approximate)", parent)

        self._demo_banner = QLabel(
            "DEMO MODE: the overall score and the grass use a simulated value, and break timers "
            f"run {config.BREAK_DEMO_TIME_SCALE:g}x faster (simulated time)."
        )
        self._demo_banner.setStyleSheet("font-weight: bold; padding: 3px; border: 2px solid #b36b00;")
        reserve_lines(self._demo_banner, 3, extra=10)
        self._demo_banner.hide()

        self._overall_value = QLabel()
        _bold(self._overall_value, 24)
        self._overall_bar = QProgressBar()
        self._overall_bar.setRange(0, 100)
        self._overall_bar.setFixedHeight(16)
        self._basis = QLabel()
        reserve_lines(self._basis, 2)

        facts = QGridLayout()
        self._rate_value = QLabel()
        self._rate_status = QLabel()
        self._session_value = QLabel()
        for row, (caption, value) in enumerate(
            (
                ("Blink rate", self._rate_value),
                ("Blink monitoring", self._rate_status),
                ("Monitoring session", self._session_value),
            )
        ):
            facts.addWidget(QLabel(caption), row, 0)
            facts.addWidget(value, row, 1)
        facts.setColumnStretch(1, 1)

        indicators = QGridLayout()
        self._rows: Dict[str, _IndicatorRow] = {
            "blink": _IndicatorRow(indicators, 0),
            "session": _IndicatorRow(indicators, 1),
            "posture": _IndicatorRow(indicators, 2),
        }
        indicators.setColumnStretch(1, 1)

        disclaimer = QLabel(_DISCLAIMER)
        small = disclaimer.font()
        small.setPointSize(max(7, small.pointSize() - 1))
        disclaimer.setFont(small)
        reserve_lines(disclaimer, 3)

        layout = QVBoxLayout(self)
        layout.addWidget(self._demo_banner)
        layout.addWidget(self._overall_value)
        layout.addWidget(self._overall_bar)
        layout.addWidget(self._basis)
        layout.addLayout(facts)
        layout.addLayout(indicators)
        layout.addWidget(disclaimer)

        self._labels = {"blink": "Blink behaviour", "session": "Session duration", "posture": "Posture alignment"}
        self.clear("Monitoring is stopped. Start monitoring for an assessment.")

    def set_demo(self, enabled: bool) -> None:
        self._demo_banner.setVisible(enabled)

    def clear(self, message: str) -> None:
        """Show that there is no live assessment (monitoring stopped or not started)."""
        self._overall_value.setText(f"{_UNAVAILABLE} / 100")
        self._overall_bar.setValue(0)
        self._overall_bar.setFormat(_UNAVAILABLE)
        self._basis.setText(message)
        self._rate_value.setText(_UNAVAILABLE)
        self._rate_status.setText("Not monitoring")
        self._session_value.setText(_UNAVAILABLE)
        for key, row in self._rows.items():
            row.show_indicator(None, "", self._labels[key])
            row.caption.setText(self._labels[key])

    def show_simulated(self, score: float) -> None:
        """Demo mode with no live assessment: show only the simulated overall score."""
        self.clear("Simulated value (demo mode). No live wellness data.")
        self._overall_value.setText(f"{score:.0f} / 100  Simulated")
        self._overall_bar.setValue(round(score))
        self._overall_bar.setFormat(f"{score:.0f}")

    def show_snapshot(self, snapshot: WellnessSnapshot, simulated_score: Optional[float] = None) -> None:
        """Display a live snapshot. In demo mode ``simulated_score`` replaces the overall score only."""
        if simulated_score is None:
            score, label = snapshot.overall_score, snapshot.overall_label
            basis = f"Based on: {snapshot.basis}"
        else:
            score = simulated_score
            label = "Simulated"
            basis = "Simulated value (demo mode). Live values below are still measured."

        if score is None:
            self._overall_value.setText(f"{_UNAVAILABLE} / 100")
            self._overall_bar.setValue(0)
            self._overall_bar.setFormat(_UNAVAILABLE)
        else:
            self._overall_value.setText(f"{score:.0f} / 100  {label}")
            self._overall_bar.setValue(round(score))
            self._overall_bar.setFormat(f"{score:.0f}")
        if snapshot.paused and simulated_score is None:
            basis = "Paused during your break. Scores are held and resume afterwards."
        self._basis.setText(basis)

        if snapshot.blink_rate is None:
            self._rate_value.setText(_UNAVAILABLE)
        else:
            suffix = "" if snapshot.face_present else " (last reading)"
            self._rate_value.setText(f"{snapshot.blink_rate:.1f} blinks/min{suffix}")
        self._rate_status.setText("Paused (break)" if snapshot.paused else snapshot.blink_status)
        self._session_value.setText(
            f"{format_duration(snapshot.session_elapsed_s)}   (uninterrupted {format_duration(snapshot.uninterrupted_s)})"
        )

        for indicator in snapshot.indicators:
            row = self._rows.get(indicator.key)
            if row is not None:
                # The share shown is the indicator's weight right now. Unavailable ones are not counted.
                share = f"{indicator.weight * 100:.0f}%" if indicator.score is not None else "not counted"
                row.show_indicator(indicator, share, indicator.label)
        shown = {indicator.key for indicator in snapshot.indicators}
        for key, row in self._rows.items():
            if key not in shown:
                row.show_indicator(None, "not counted", self._labels[key])

"""Settings window for the break reminders."""

from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

import config
from app.settings import BreakSettings, default_break_settings
from ui.wellness_panel import reserve_lines


def _spin(limits, step: float, decimals: int) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(*limits)
    spin.setSingleStep(step)
    spin.setDecimals(decimals)
    spin.setSuffix(" min")
    return spin


class SettingsDialog(QDialog):
    """Edit the break settings. ``settings()`` returns the values the user chose."""

    def __init__(self, current: BreakSettings, demo: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("TouchGrass settings")
        self.setModal(True)

        self.enabled_checkbox = QCheckBox("Remind me to take breaks")
        self.interval_spin = _spin(config.BREAK_INTERVAL_RANGE_MIN, 5.0, 1)
        self.duration_spin = _spin(config.BREAK_DURATION_RANGE_MIN, 0.5, 2)
        self.snooze_spin = _spin(config.BREAK_SNOOZE_RANGE_MIN, 1.0, 1)
        self.interval_spin.setToolTip("Minutes of work in a monitoring session before a reminder.")
        self.duration_spin.setToolTip("How long a break lasts once you press Start Break.")
        self.snooze_spin.setToolTip("How long Remind Me Later waits before reminding you again.")

        form = QFormLayout()
        form.addRow(self.enabled_checkbox)
        form.addRow("Remind me after", self.interval_spin)
        form.addRow("Break length", self.duration_spin)
        form.addRow("Remind Me Later waits", self.snooze_spin)

        self._demo_note = QLabel(
            f"Demo mode is on: break timers run {config.BREAK_DEMO_TIME_SCALE:g}x faster (simulated time). "
            "The values here stay in real minutes."
        )
        reserve_lines(self._demo_note, 3)
        self._demo_note.setVisible(demo)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_defaults)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._demo_note)
        layout.addWidget(self.buttons)

        self._load(current)

    def _load(self, values: BreakSettings) -> None:
        self.enabled_checkbox.setChecked(values.enabled)
        self.interval_spin.setValue(values.interval_min)
        self.duration_spin.setValue(values.duration_min)
        self.snooze_spin.setValue(values.snooze_min)

    def _restore_defaults(self) -> None:
        self._load(default_break_settings())

    def settings(self) -> BreakSettings:
        return BreakSettings(
            enabled=self.enabled_checkbox.isChecked(),
            interval_min=self.interval_spin.value(),
            duration_min=self.duration_spin.value(),
            snooze_min=self.snooze_spin.value(),
        ).validated()

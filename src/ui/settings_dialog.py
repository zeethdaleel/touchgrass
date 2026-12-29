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
from app.settings import BreakSettings, PostureAlertSettings, default_break_settings, default_posture_alert_settings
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

    def __init__(self, current: BreakSettings, demo: bool = False, parent=None, alerts: PostureAlertSettings = None) -> None:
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

        self.alert_checkbox = QCheckBox("Posture correction alerts")
        self.alert_threshold_spin = QDoubleSpinBox()
        self.alert_threshold_spin.setRange(*config.POSTURE_ALERT_THRESHOLD_RANGE)
        self.alert_threshold_spin.setSingleStep(0.1)
        self.alert_threshold_spin.setDecimals(1)
        self.alert_threshold_spin.setSuffix("x tolerance")
        self.alert_threshold_spin.setToolTip("How far from your calibrated posture counts as poor. Lower is more sensitive.")
        self.alert_sustain_spin = self._seconds(config.POSTURE_ALERT_SUSTAIN_RANGE_S, "Poor posture must last this long before an alert.")
        self.alert_recover_spin = self._seconds(config.POSTURE_ALERT_RECOVER_RANGE_S, "Good posture this long closes the alert by itself.")
        self.alert_cooldown_spin = _spin(config.POSTURE_ALERT_COOLDOWN_RANGE_MIN, 1.0, 1)
        self.alert_cooldown_spin.setToolTip("No new alert for this long after one closes.")
        self.alert_snooze_spin = _spin(config.POSTURE_ALERT_SNOOZE_RANGE_MIN, 1.0, 1)
        self.alert_snooze_spin.setToolTip("How long Snooze silences posture alerts.")
        form.addRow(self.alert_checkbox)
        form.addRow("Alert sensitivity (deviation)", self.alert_threshold_spin)
        form.addRow("Alert after poor posture for", self.alert_sustain_spin)
        form.addRow("Close after good posture for", self.alert_recover_spin)
        form.addRow("Alert cooldown", self.alert_cooldown_spin)
        form.addRow("Snooze lasts", self.alert_snooze_spin)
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
        self._load_alerts(alerts or default_posture_alert_settings())

    @staticmethod
    def _seconds(limits, tip: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(*limits)
        spin.setDecimals(0)
        spin.setSuffix(" s")
        spin.setToolTip(tip)
        return spin

    def _load_alerts(self, values: PostureAlertSettings) -> None:
        self.alert_checkbox.setChecked(values.enabled)
        self.alert_threshold_spin.setValue(values.threshold)
        self.alert_sustain_spin.setValue(values.sustain_s)
        self.alert_recover_spin.setValue(values.recover_s)
        self.alert_cooldown_spin.setValue(values.cooldown_min)
        self.alert_snooze_spin.setValue(values.snooze_min)

    def alert_settings(self) -> PostureAlertSettings:
        return PostureAlertSettings(
            enabled=self.alert_checkbox.isChecked(),
            threshold=self.alert_threshold_spin.value(),
            sustain_s=self.alert_sustain_spin.value(),
            recover_s=self.alert_recover_spin.value(),
            cooldown_min=self.alert_cooldown_spin.value(),
            snooze_min=self.alert_snooze_spin.value(),
        ).validated()

    def _load(self, values: BreakSettings) -> None:
        self.enabled_checkbox.setChecked(values.enabled)
        self.interval_spin.setValue(values.interval_min)
        self.duration_spin.setValue(values.duration_min)
        self.snooze_spin.setValue(values.snooze_min)

    def _restore_defaults(self) -> None:
        self._load(default_break_settings())
        self._load_alerts(default_posture_alert_settings())

    def settings(self) -> BreakSettings:
        return BreakSettings(
            enabled=self.enabled_checkbox.isChecked(),
            interval_min=self.interval_spin.value(),
            duration_min=self.duration_spin.value(),
            snooze_min=self.snooze_spin.value(),
        ).validated()

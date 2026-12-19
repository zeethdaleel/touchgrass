"""User-editable break settings, saved with Qt's QSettings (no extra dependency).

The values live in the user's settings file (on Linux, ``~/.config/TouchGrass/TouchGrass.conf``).
Loading validates every value, so a damaged or hand-edited file falls back to the defaults.
Only break preferences are stored. No webcam data is ever saved.
"""

from dataclasses import dataclass, replace

import config

_GROUP = "breaks"


def _clamp(value: float, limits) -> float:
    low, high = limits
    return max(low, min(high, value))


@dataclass(frozen=True)
class BreakSettings:
    enabled: bool = config.BREAK_REMINDERS_ENABLED
    interval_min: float = config.BREAK_INTERVAL_MIN    # Work minutes before a reminder.
    duration_min: float = config.BREAK_DURATION_MIN    # Break length once started.
    snooze_min: float = config.BREAK_SNOOZE_MIN        # "Remind Me Later" delay.

    def validated(self) -> "BreakSettings":
        """A copy with every value inside its allowed range."""
        return replace(
            self,
            enabled=bool(self.enabled),
            interval_min=_clamp(self.interval_min, config.BREAK_INTERVAL_RANGE_MIN),
            duration_min=_clamp(self.duration_min, config.BREAK_DURATION_RANGE_MIN),
            snooze_min=_clamp(self.snooze_min, config.BREAK_SNOOZE_RANGE_MIN),
        )

    @property
    def interval_s(self) -> float:
        return self.interval_min * 60.0

    @property
    def duration_s(self) -> float:
        return self.duration_min * 60.0

    @property
    def snooze_s(self) -> float:
        return self.snooze_min * 60.0


def default_break_settings() -> BreakSettings:
    """Defaults from config (read at call time so they can be tuned or patched)."""
    return BreakSettings(
        enabled=config.BREAK_REMINDERS_ENABLED,
        interval_min=config.BREAK_INTERVAL_MIN,
        duration_min=config.BREAK_DURATION_MIN,
        snooze_min=config.BREAK_SNOOZE_MIN,
    ).validated()


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):  # QSettings may hand back text for booleans.
        text = value.strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off"):
            return False
    return default  # Anything unrecognised keeps the default instead of silently switching it off.


def _as_float(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number and abs(number) != float("inf") else default


def load_break_settings(settings) -> BreakSettings:
    """Read the saved break settings from a QSettings object, or the defaults."""
    defaults = default_break_settings()
    settings.beginGroup(_GROUP)
    try:
        loaded = BreakSettings(
            enabled=_as_bool(settings.value("enabled", defaults.enabled), defaults.enabled),
            interval_min=_as_float(settings.value("interval_min", defaults.interval_min), defaults.interval_min),
            duration_min=_as_float(settings.value("duration_min", defaults.duration_min), defaults.duration_min),
            snooze_min=_as_float(settings.value("snooze_min", defaults.snooze_min), defaults.snooze_min),
        )
    finally:
        settings.endGroup()
    return loaded.validated()


def save_break_settings(settings, values: BreakSettings) -> None:
    values = values.validated()
    settings.beginGroup(_GROUP)
    try:
        settings.setValue("enabled", values.enabled)
        settings.setValue("interval_min", values.interval_min)
        settings.setValue("duration_min", values.duration_min)
        settings.setValue("snooze_min", values.snooze_min)
    finally:
        settings.endGroup()
    settings.sync()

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


# --- Posture calibration baseline ------------------------------------------------
# Only the numbers that describe your calibrated position are stored (in the same local
# settings file). No image or landmark stream is ever saved, and nothing is sent anywhere.
_POSTURE_GROUP = "posture"
_POSTURE_VERSION = 1
_POSTURE_FLOATS = ("shoulder_tilt", "head_lateral", "head_height", "shoulder_mid_x", "shoulder_mid_y", "shoulder_width")


def save_posture_baseline(settings, baseline) -> None:
    settings.beginGroup(_POSTURE_GROUP)
    try:
        settings.remove("")
        settings.setValue("version", _POSTURE_VERSION)
        settings.setValue("frame_width", int(baseline.frame_width))
        settings.setValue("frame_height", int(baseline.frame_height))
        settings.setValue("samples", int(baseline.samples))
        settings.setValue("created", str(baseline.created))
        for name in _POSTURE_FLOATS:
            settings.setValue(name, float(getattr(baseline, name)))
    finally:
        settings.endGroup()
    settings.sync()


def clear_posture_baseline(settings) -> None:
    settings.beginGroup(_POSTURE_GROUP)
    try:
        settings.remove("")
    finally:
        settings.endGroup()
    settings.sync()


def load_posture_baseline(settings):
    """The saved baseline, or None if there is none or it is damaged or out of range."""
    from posture.features import PostureBaseline

    settings.beginGroup(_POSTURE_GROUP)
    try:
        if not settings.contains("version"):
            return None
        if int(_as_float(settings.value("version"), -1)) != _POSTURE_VERSION:
            return None
        width = int(_as_float(settings.value("frame_width"), 0))
        height = int(_as_float(settings.value("frame_height"), 0))
        values = {name: _as_float(settings.value(name), float("nan")) for name in _POSTURE_FLOATS}
        samples = int(_as_float(settings.value("samples"), 0))
        created = str(settings.value("created", "") or "")
    finally:
        settings.endGroup()
    if width <= 0 or height <= 0 or any(v != v for v in values.values()):
        return None
    sane = (
        -60.0 <= values["shoulder_tilt"] <= 60.0
        and -3.0 <= values["head_lateral"] <= 3.0
        and -3.0 <= values["head_height"] <= 3.0
        and -0.5 <= values["shoulder_mid_x"] <= 1.5
        and -0.5 <= values["shoulder_mid_y"] <= 1.5
        and 0.01 <= values["shoulder_width"] <= 2.0
    )
    if not sane:
        return None
    return PostureBaseline(width, height, samples=samples, created=created, **values)
# --- Posture correction alerts ---------------------------------------------------
_ALERT_GROUP = "posture_alert"
@dataclass(frozen=True)
class PostureAlertSettings:
    enabled: bool = config.POSTURE_ALERT_ENABLED
    threshold: float = config.POSTURE_ALERT_THRESHOLD      # Deviation (tolerance units) that counts as poor.
    sustain_s: float = config.POSTURE_ALERT_SUSTAIN_S      # How long it must last before the alert.
    recover_s: float = config.POSTURE_ALERT_RECOVER_S      # How long good posture must last to close it.
    cooldown_min: float = config.POSTURE_ALERT_COOLDOWN_MIN
    snooze_min: float = config.POSTURE_ALERT_SNOOZE_MIN
    def validated(self) -> "PostureAlertSettings":
        return replace(
            self,
            enabled=bool(self.enabled),
            threshold=_clamp(self.threshold, config.POSTURE_ALERT_THRESHOLD_RANGE),
            sustain_s=_clamp(self.sustain_s, config.POSTURE_ALERT_SUSTAIN_RANGE_S),
            recover_s=_clamp(self.recover_s, config.POSTURE_ALERT_RECOVER_RANGE_S),
            cooldown_min=_clamp(self.cooldown_min, config.POSTURE_ALERT_COOLDOWN_RANGE_MIN),
            snooze_min=_clamp(self.snooze_min, config.POSTURE_ALERT_SNOOZE_RANGE_MIN),
        )
    @property
    def cooldown_s(self) -> float:
        return self.cooldown_min * 60.0
    @property
    def snooze_s(self) -> float:
        return self.snooze_min * 60.0
def default_posture_alert_settings() -> PostureAlertSettings:
    """Defaults from config (read at call time so they can be tuned or patched)."""
    return PostureAlertSettings(
        enabled=config.POSTURE_ALERT_ENABLED,
        threshold=config.POSTURE_ALERT_THRESHOLD,
        sustain_s=config.POSTURE_ALERT_SUSTAIN_S,
        recover_s=config.POSTURE_ALERT_RECOVER_S,
        cooldown_min=config.POSTURE_ALERT_COOLDOWN_MIN,
        snooze_min=config.POSTURE_ALERT_SNOOZE_MIN,
    ).validated()
_ALERT_KEYS = ("threshold", "sustain_s", "recover_s", "cooldown_min", "snooze_min")
def load_posture_alert_settings(settings) -> PostureAlertSettings:
    defaults = default_posture_alert_settings()
    settings.beginGroup(_ALERT_GROUP)
    try:
        values = {
            key: _as_float(settings.value(key, getattr(defaults, key)), getattr(defaults, key))
            for key in _ALERT_KEYS
        }
        enabled = _as_bool(settings.value("enabled", defaults.enabled), defaults.enabled)
    finally:
        settings.endGroup()
    return PostureAlertSettings(enabled=enabled, **values).validated()
def save_posture_alert_settings(settings, values: PostureAlertSettings) -> None:
    values = values.validated()
    settings.beginGroup(_ALERT_GROUP)
    try:
        settings.setValue("enabled", values.enabled)
        for key in _ALERT_KEYS:
            settings.setValue(key, getattr(values, key))
    finally:
        settings.endGroup()
    settings.sync()

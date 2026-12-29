"""The screens: Overview, Wellness, Posture, Breaks, Active break and Settings.

Pages only display state and report what the user chose. ``refresh(window)`` reads live values from
the window (which owns the camera worker, the break logic and the saved settings).
"""
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QSlider,
                             QStackedLayout, QVBoxLayout, QWidget)

import config
from version import __version__
from posture.calibration import CalibrationResult
from posture.features import PostureBaseline
from posture.status import PostureStatus
from posture.tracker import PostureState
from ui.glass import icons, theme
from ui.glass.feeds import BreakLog, WellnessFeed
from ui.glass.widgets import (Bar, Card, Logo, Metric, PostureComparison, Ring, Row, StatusPill, Switch,
                              TrendChart, button, card_layout, format_clock, format_span, label, prop, section)
from ui.posture_panel import INSTRUCTION, NOTE, baseline_text

_DASH = "\u2014"


class Page(QWidget):
    title = ""
    subtitle = ""

    def refresh(self, window) -> None:
        """Re-read live values. Called about once a second and after changes."""


def _grid(*widgets: QWidget, columns: int) -> QGridLayout:
    grid = QGridLayout(); grid.setSpacing(12)
    for n, w in enumerate(widgets):
        grid.addWidget(w, n // columns, n % columns)
    for c in range(columns):
        grid.setColumnStretch(c, 1)
    return grid


def _page_layout(page: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)
    return layout


class GrassCard(QFrame):
    """The live grass scene with the growth stage over it."""

    def __init__(self, grass: QWidget) -> None:
        super().__init__()
        self.setMinimumHeight(190)
        grass.set_draw_background(False)      # The card paints the dark scene behind the live grass.
        stack = QStackedLayout(self); stack.setStackingMode(QStackedLayout.StackAll)
        grass.setMinimumSize(10, 10)
        stack.addWidget(grass)
        overlay = QWidget(); overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QVBoxLayout(overlay); lay.setContentsMargins(20, 16, 20, 16)
        top = QHBoxLayout()
        left = QVBoxLayout()
        self.caption = QLabel("Grass growth"); self.caption.setStyleSheet("color: #cbdac3; font-weight: 500;")
        self.heading = QLabel(); self.heading.setStyleSheet("color: #edf4e9; font-size: 20px; font-weight: 600;")
        left.addWidget(self.caption); left.addWidget(self.heading)
        self.stage = QLabel(); self.stage.setStyleSheet(
            "color: #d0e9be; background: rgba(32,45,35,205); border: 1px solid rgba(209,233,185,64); border-radius: 11px; padding: 3px 10px; font-size: 11px; font-weight: 500;")
        top.addLayout(left, 1); top.addWidget(self.stage, 0, Qt.AlignTop)
        lay.addLayout(top); lay.addStretch(1)
        stack.addWidget(overlay)
        overlay.raise_()

    def paintEvent(self, _event) -> None:
        from PyQt5.QtGui import QColor, QPainter, QPainterPath, QRadialGradient
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        path = QPainterPath(); r = 17.0
        path.moveTo(0, 0); path.lineTo(w - r, 0); path.quadTo(w, 0, w, r); path.lineTo(w, h - r); path.quadTo(w, h, w - r, h); path.lineTo(0, h); path.closeSubpath()
        p.setClipPath(path)
        g = QRadialGradient(w * .7, h, max(w, h) * .9)
        g.setColorAt(0.0, QColor("#344f33")); g.setColorAt(.45, QColor("#25372a")); g.setColorAt(.8, QColor("#1c2924")); g.setColorAt(1.0, QColor("#1a2420"))
        p.fillRect(self.rect(), g)
        p.setPen(QColor(255, 255, 255, 25)); p.drawLine(0, 0, 0, h)
        p.end()

    def set_growth(self, growth: float, live: bool) -> None:
        stage = 1 if growth < .34 else 2 if growth < .67 else 3
        self.heading.setText(["Just sprouting", "Growing steadily", "In full growth"][stage - 1])
        self.stage.setText(f"Stage 0{stage} / 03")
        self.caption.setText("Grass growth" if live else "Grass growth (waiting for data)")


class OverviewPage(Page):
    title = "Overview"
    subtitle = "A little more balance in your screen time."

    def __init__(self, grass: QWidget, feed: WellnessFeed, log: BreakLog) -> None:
        super().__init__()
        self._feed = feed
        layout = _page_layout(self)
        self.banner = Card(); bl = card_layout(self.banner, (16, 12, 16, 12), 2)
        self.banner_title = label("", **{"h2": True}); self.banner_text = label("", muted=True)
        self.banner_action = button("")
        row = QHBoxLayout(); col = QVBoxLayout(); col.setSpacing(2); col.addWidget(self.banner_title); col.addWidget(self.banner_text)
        row.addLayout(col, 1); row.addWidget(self.banner_action, 0, Qt.AlignVCenter); bl.addLayout(row)
        self.banner.setObjectName("banner"); self.banner.hide()
        layout.addWidget(self.banner)

        hero = Card(); hl = QHBoxLayout(hero); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(0)
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(22, 18, 22, 14)
        ll.addWidget(label("Wellness score", **{"h2": True}))
        body = QHBoxLayout(); body.setSpacing(18)
        self.ring = Ring(); body.addWidget(self.ring)
        text = QVBoxLayout(); self.verdict = label("No samples yet", big=True); self.verdict.setStyleSheet("font-size: 19px;")
        self.basis = label("", muted=True); text.addWidget(self.verdict); text.addWidget(self.basis); text.addStretch(1)
        body.addLayout(text, 1); ll.addLayout(body)
        self.details_link = button("View wellness details", link=True); ll.addWidget(self.details_link, 0, Qt.AlignLeft)
        ll.addStretch(1)
        self.grass_card = GrassCard(grass)
        hl.addWidget(left, 11); hl.addWidget(self.grass_card, 10)
        layout.addWidget(hero)

        self.m_session = Metric("Session duration", "blue")
        self.m_blink = Metric("Blink rate")
        self.m_posture = Metric("Posture", "violet")
        self.m_break = Metric("Next break", "warm")
        layout.addLayout(_grid(self.m_session, self.m_blink, self.m_posture, self.m_break, columns=4))

        lower = QHBoxLayout(); lower.setSpacing(12)
        chart_card = Card(); cl = card_layout(chart_card, (20, 12, 20, 12), 4)
        head = QHBoxLayout(); t = QVBoxLayout(); t.setSpacing(0)
        t.addWidget(label("Blink activity", **{"h2": True})); t.addWidget(label("Blinks per minute", muted=True))
        head.addLayout(t, 1); self.chart_details = button("Details", link=True); head.addWidget(self.chart_details, 0, Qt.AlignTop)
        self.chart = TrendChart(); cl.addLayout(head); cl.addWidget(self.chart)
        rhythm = Card(); rl = card_layout(rhythm, (20, 12, 20, 12), 8)
        rl.addWidget(label("Break rhythm", **{"h2": True}))
        self.rhythm_bar = Bar(); rl.addWidget(self.rhythm_bar)
        foot = QHBoxLayout(); self.rhythm_text = label("", muted=True); foot.addWidget(self.rhythm_text, 1)
        self.start_break = button("Start break", link=True); foot.addWidget(self.start_break); rl.addLayout(foot); rl.addStretch(1)
        lower.addWidget(chart_card, 3); lower.addWidget(rhythm, 2); layout.addLayout(lower)
        layout.addWidget(label("Camera frames are processed on this computer and are never saved or sent.", muted=True))
        layout.addStretch(1)

    def refresh(self, w) -> None:
        feed, s = self._feed, self._feed.snapshot
        self.ring.set_value(feed.score)
        self.verdict.setText(f"{feed.label}" if feed.score is not None and feed.label else "No samples yet" if feed.score is None else "")
        self.basis.setText(feed.basis)
        self.m_session.set(format_span(s.session_elapsed_s) if s else _DASH,
                           "Paused during your break" if s and s.paused else "Current session" if s else "Not monitoring")
        rate = feed.blink_rate
        self.m_blink.set(_DASH if rate is None else f"{rate:.1f} / min", s.blink_status if s else "No reading")
        value, detail, _ = w.posture_summary()
        self.m_posture.set(value, detail)
        left, every = w.next_break_info()
        self.m_break.set(_DASH if left is None else format_clock(left), every)
        self.rhythm_bar.set_value(w.break_progress())
        self.rhythm_text.setText(f"{w.break_settings_minutes():g}-minute reset")
        self.chart.set_points(feed.history, feed.snapshot.timestamp if feed.snapshot else (feed.history[-1][0] if feed.history else 0.0),
                              empty="Blink rate appears once the first reading is ready.")
        self.grass_card.set_growth(w._grass.growth, live=feed.score is not None)


class WellnessPage(Page):
    title = "Wellness"
    subtitle = "Understand how your screen session is going."

    def __init__(self, feed: WellnessFeed, ear_label: QLabel, blink_count: QLabel, reset_button) -> None:
        super().__init__()
        self._feed = feed
        layout = _page_layout(self)
        self.m_rate = Metric("Current blink rate"); self.m_session = Metric("Session duration", "blue")
        self.m_score = Metric("Wellness score"); self.m_blinks = Metric("Blinks this session", "violet")
        layout.addLayout(_grid(self.m_rate, self.m_session, self.m_score, self.m_blinks, columns=4))
        trend = Card(); tl = card_layout(trend, (20, 16, 20, 14), 4)
        tl.addWidget(label("Blink-rate trend", **{"h2": True})); tl.addWidget(label("Blinks per minute over the last 30 minutes", muted=True))
        self.chart = TrendChart(130); tl.addWidget(self.chart); layout.addWidget(trend)
        self.breakdown = Card(); self._bl = card_layout(self.breakdown, (20, 16, 20, 16), 10)
        self._bl.addWidget(label("Wellness score breakdown", **{"h2": True}))
        self._rows: List[Tuple[QLabel, QLabel, Bar, QLabel]] = []
        for _ in range(3):
            line = QWidget(); ll = QVBoxLayout(line); ll.setContentsMargins(0, 0, 0, 0); ll.setSpacing(3)
            top = QHBoxLayout(); name = label(""); value = label("", muted=True); top.addWidget(name, 1); top.addWidget(value)
            bar = Bar(); note = label("", muted=True)
            ll.addLayout(top); ll.addWidget(bar); ll.addWidget(note)
            self._bl.addWidget(line); self._rows.append((name, value, bar, note))
        self.empty = label("No session samples yet.", muted=True); self._bl.addWidget(self.empty)
        layout.addWidget(self.breakdown)
        tools = Card(); tl2 = card_layout(tools, (20, 14, 20, 14), 6)
        tl2.addWidget(label("Measurements", **{"h2": True}))
        row = QHBoxLayout(); row.addWidget(label("Eye aspect ratio (EAR)", muted=True)); row.addStretch(1); row.addWidget(ear_label); tl2.addLayout(row)
        row = QHBoxLayout(); row.addWidget(label("Blinks counted", muted=True)); row.addStretch(1); row.addWidget(blink_count); tl2.addLayout(row)
        self.uninterrupted = label("", muted=True); tl2.addWidget(self.uninterrupted)
        tl2.addWidget(reset_button, 0, Qt.AlignLeft); layout.addWidget(tools)
        layout.addStretch(1)

    def refresh(self, w) -> None:
        feed, s = self._feed, self._feed.snapshot
        rate = feed.blink_rate
        self.m_rate.set(_DASH if rate is None else f"{rate:.1f} / min", s.blink_status if s else "No reading")
        self.m_session.set(format_span(s.session_elapsed_s) if s else _DASH, "Current session" if s else "Not monitoring")
        self.m_score.set(_DASH if feed.score is None else f"{feed.score:.0f} / 100", feed.label or feed.message)
        self.m_blinks.set(w._blink_value.text(), "Since monitoring started or was reset")
        self.chart.set_points(feed.history, s.timestamp if s else (feed.history[-1][0] if feed.history else 0.0),
                              empty="No blink-rate samples yet.")
        indicators = s.indicators if s else ()
        self.empty.setVisible(not indicators)
        for n, (name, value, bar, note) in enumerate(self._rows):
            on = n < len(indicators)
            for item in (name, value, bar, note):
                item.setVisible(on)
            if on:
                i = indicators[n]
                name.setText(i.label); value.setText(_DASH if i.score is None else f"{i.score:.0f} / 100")
                bar.set_value(i.score or 0.0)
                share = f"{i.weight * 100:.0f}% of the score" if i.score is not None else "not counted"
                note.setText(f"{i.status}. {i.detail} ({share})".replace(". ()", "") if i.detail else f"{i.status} ({share})")
        self.uninterrupted.setText(f"Uninterrupted for {format_span(s.uninterrupted_s)}" if s else "")


class PosturePage(Page):
    """Same signals and calls as the older PosturePanel, so the window logic is unchanged."""

    title = "Posture"
    subtitle = "Find a comfortable, upright position at your desk."
    calibrate_requested = pyqtSignal()
    cancel_requested = pyqtSignal()
    clear_requested = pyqtSignal()

    def __init__(self, video: QLabel) -> None:
        super().__init__()
        self._baseline: Optional[PostureBaseline] = None
        self._monitoring = False
        self._calibrating = False
        layout = _page_layout(self)
        self.m_status = Metric("Current posture", "violet"); self.m_dev = Metric("Deviation"); self.m_cal = Metric("Personal calibration", "blue")
        layout.addLayout(_grid(self.m_status, self.m_dev, self.m_cal, columns=3))
        cal = Card(); cl = card_layout(cal, (20, 16, 20, 16), 8)
        cl.addWidget(label("Personal calibration", **{"h2": True}))
        self.status_label = label("Posture: not monitoring", muted=True)
        self.calibration_label = label("", muted=True)
        self.message_label = label("", muted=True)
        self.progress = Bar(); self.progress_text = label("", muted=True)
        self.calibrate_button = button("Calibrate posture", primary=True); self.cancel_button = button("Cancel calibration"); self.clear_button = button("Clear calibration")
        row = QHBoxLayout(); row.addWidget(self.calibrate_button); row.addWidget(self.cancel_button); row.addWidget(self.clear_button); row.addStretch(1)
        for item in (self.status_label, self.calibration_label, self.message_label, self.progress, self.progress_text):
            cl.addWidget(item)
        cl.addLayout(row)
        cl.addWidget(label(NOTE, muted=True))
        self.calibrate_button.clicked.connect(self.calibrate_requested)
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.clear_button.clicked.connect(self.clear_requested)
        layout.addWidget(cal)
        preview = Card(); pl = card_layout(preview, (20, 16, 20, 16), 8)
        pl.addWidget(label("Camera preview", **{"h2": True}))
        pl.addWidget(label("Frame your head and both shoulders. The preview stays on this computer.", muted=True))
        video.setStyleSheet("background: #12181f; color: #b3bdca; border-radius: 12px;")
        video.setMinimumSize(320, 240); video.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); video.setFixedHeight(260)
        pl.addWidget(video); layout.addWidget(preview)
        comp = Card(); ccl = card_layout(comp, (20, 16, 20, 16), 8)
        ccl.addWidget(label("Posture comparison", **{"h2": True})); ccl.addWidget(PostureComparison()); layout.addWidget(comp)
        layout.addStretch(1)
        self.set_baseline(None); self.set_monitoring(False)

    # --- The PosturePanel interface ------------------------------------------
    def set_baseline(self, baseline: Optional[PostureBaseline]) -> None:
        self._baseline = baseline
        self.calibration_label.setText(baseline_text(baseline))
        self.m_cal.set("Ready" if baseline else "Not set", "Upright baseline" if baseline else "Calibrate to start posture monitoring")
        self._update_controls()

    @property
    def baseline(self) -> Optional[PostureBaseline]:
        return self._baseline

    def set_monitoring(self, monitoring: bool) -> None:
        self._monitoring = monitoring
        if not monitoring:
            if self._calibrating:
                self.message_label.setText("")
            self._calibrating = False
            self.status_label.setText("Posture: not monitoring")
            self.m_status.set(_DASH, "Not monitoring"); self.m_dev.set(_DASH, "")
        self._update_controls()

    def show_status(self, status: PostureStatus) -> None:
        was = self._calibrating
        self._calibrating = status.calibrating or (was and status.calibration_progress == 0.0)
        reading = status.reading
        text = reading.status
        if status.problem:
            text = f"Posture unavailable: {status.problem}"
        elif reading.state == PostureState.UNAVAILABLE and status.last_reason:
            text = f"Unavailable: {status.last_reason}"
        elif reading.available and reading.detail:
            text = f"{text}. {reading.detail}"
        self.status_label.setText(f"Posture: {text}")
        self.m_status.set(reading.status if not status.problem else "Unavailable", reading.detail if reading.available else (status.problem or status.last_reason))
        if reading.available and reading.deviation is not None:
            words = "within tolerance" if reading.deviation <= config.POSTURE_DEVIATION_THRESHOLD else "beyond tolerance"
            self.m_dev.set(f"{reading.deviation:.1f}x", words)
        else:
            self.m_dev.set(_DASH, "No measurement")
        if status.calibrating:
            self.progress.set_value(status.calibration_progress * 100)
            self.progress_text.setText(f"Calibrating... {status.calibration_valid_frames} usable frames")
        self._update_controls()

    def show_result(self, result: CalibrationResult) -> None:
        self._calibrating = False
        self.message_label.setText(result.message)
        if result.ok:
            self.set_baseline(result.baseline)
        self._update_controls()

    def show_message(self, text: str) -> None:
        self.message_label.setText(text)

    def begin_calibration(self) -> None:
        self._calibrating = True
        self.progress.set_value(0)
        self.progress_text.setText("Starting...")
        self.message_label.setText(INSTRUCTION)
        self._update_controls()

    @property
    def instruction_label(self) -> QLabel:
        return self.message_label

    def _update_controls(self) -> None:
        c = self._calibrating
        self.calibrate_button.setVisible(not c); self.cancel_button.setVisible(c)
        self.progress.setVisible(c); self.progress_text.setVisible(c)
        self.calibrate_button.setText("Recalibrate posture" if self._baseline is not None else "Calibrate posture")
        self.calibrate_button.setEnabled(self._monitoring)
        self.calibrate_button.setToolTip("" if self._monitoring else "Start monitoring to calibrate.")
        self.clear_button.setEnabled(self._baseline is not None and not c)


class BreaksPage(Page):
    title = "Breaks"
    subtitle = "Make a little space to look away and reset."

    def __init__(self, break_status: QLabel, start_button, log: BreakLog) -> None:
        super().__init__()
        self._log = log
        layout = _page_layout(self)
        top = Card(); tl = card_layout(top, (20, 16, 20, 16), 8)
        row = QHBoxLayout(); col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(label("Next break", muted=True)); self.clock = label("--:--", big=True); self.clock.setStyleSheet("font-size: 36px; font-weight: 600;")
        col.addWidget(self.clock); row.addLayout(col, 1); self.pill = StatusPill("Timer on hold"); row.addWidget(self.pill, 0, Qt.AlignTop)
        tl.addLayout(row); self.bar = Bar(); tl.addWidget(self.bar); tl.addWidget(break_status)
        buttons = QHBoxLayout(); start_button.setProperty("primary", True); buttons.addWidget(start_button); buttons.addStretch(1); tl.addLayout(buttons)
        layout.addWidget(top)
        self.interval = ChoiceBox(); self.duration = ChoiceBox(); self.snooze = ChoiceBox()
        layout.addWidget(section("Reminder timing", [Row("Monitoring interval", "Work time between break reminders", self.interval),
                                                     Row("Break duration", "Length of each screen reset", self.duration),
                                                     Row("Snooze duration", "How long Remind Me Later waits", self.snooze)]))
        self.history = Card(); self._hl = card_layout(self.history, (0, 14, 0, 6), 0)
        heading = label("Break history", **{"h2": True}); heading.setContentsMargins(16, 0, 16, 6); self._hl.addWidget(heading)
        self._hist_rows = QVBoxLayout(); self._hist_rows.setSpacing(0); self._hl.addLayout(self._hist_rows)
        self.hist_empty = label("No breaks taken since TouchGrass started. History is not saved.", muted=True); self.hist_empty.setContentsMargins(16, 4, 16, 8)
        self._hl.addWidget(self.hist_empty); layout.addWidget(self.history); layout.addStretch(1)
        log.changed.connect(self._rebuild_history); self._rebuild_history()

    def _rebuild_history(self) -> None:
        while self._hist_rows.count():
            item = self._hist_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for r in self._log.records[:20]:
            text = "Completed" if r.completed else f"Ended early ({r.credit * 100:.0f}% counted)"
            self._hist_rows.addWidget(Row("Screen break", r.when.strftime("%b %d, %H:%M"), label(text, muted=True)))
        self.hist_empty.setVisible(not self._log.records)

    def refresh(self, w) -> None:
        left, _ = w.next_break_info()
        self.clock.setText("--:--" if left is None else format_clock(left))
        self.bar.set_value(w.break_progress())
        running = left is not None and w._is_monitoring and not w._break_controller.break_active
        self.pill.set_state("Timer running" if running else "Timer on hold", running)
        self.start_hint = None


class ActiveBreakPage(Page):
    title = "Break"
    subtitle = ""

    end_clicked = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self); layout.setAlignment(Qt.AlignCenter)
        card = QFrame(); card.setObjectName("breakCard"); card.setMinimumHeight(420); card.setMinimumWidth(460)
        card.setStyleSheet("QFrame#breakCard { background: #18271f; border: 1px solid rgba(213,228,255,36); border-radius: 20px; } QLabel { color: #eef4e9; }")
        cl = QVBoxLayout(card); cl.setAlignment(Qt.AlignCenter); cl.setSpacing(12)
        cl.addWidget(Logo(), 0, Qt.AlignHCenter)
        kicker = QLabel("SCREEN BREAK"); kicker.setStyleSheet("color: #c4e9a2; font-weight: 600; letter-spacing: 2px;"); kicker.setAlignment(Qt.AlignCenter)
        self.clock = QLabel("00:00"); self.clock.setAlignment(Qt.AlignCenter); self.clock.setStyleSheet("font-size: 60px; font-weight: 600;")
        text = QLabel("Look away from your screen. Let your eyes rest, drop your shoulders, and take a slow breath."); text.setWordWrap(True); text.setAlignment(Qt.AlignCenter)
        text.setStyleSheet("color: #dbe7d9;"); text.setMaximumWidth(340)
        self.bar = Bar(); self.bar.setFixedWidth(320)
        self.end_button = button("End Break Early", primary=True); self.end_button.clicked.connect(self.end_clicked)
        for item in (kicker, self.clock, text):
            cl.addWidget(item, 0, Qt.AlignHCenter)
        cl.addWidget(self.bar, 0, Qt.AlignHCenter); cl.addWidget(self.end_button, 0, Qt.AlignHCenter)
        layout.addWidget(card)

    def refresh(self, w) -> None:
        m = w._break_controller.manager
        self.clock.setText(format_clock(m.break_remaining_s))
        planned = m.break_planned_s or 1.0
        self.bar.set_value(100.0 * (1.0 - m.break_remaining_s / planned))


class ChoiceBox(QComboBox):
    """A drop-down of preset values. A saved value that is not a preset is added, never lost."""

    value_changed = pyqtSignal(float)

    def __init__(self) -> None:
        super().__init__()
        self._fmt: Callable[[float], str] = str
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(130)
        self.activated.connect(lambda _i: self.value_changed.emit(float(self.currentData())))

    def setup(self, options: Sequence[float], current: float, fmt: Callable[[float], str]) -> None:
        self._fmt = fmt
        values = sorted(set(options) | {current})
        self.blockSignals(True)
        self.clear()
        for v in values:
            self.addItem(fmt(v), v)
        self.setCurrentIndex(values.index(current))
        self.blockSignals(False)

    def value(self) -> float:
        return float(self.currentData())


def minutes(v: float) -> str:
    return f"{int(round(v * 60))} sec" if v < 1 else f"{v:g} min"


def seconds(v: float) -> str:
    return f"{v:g} sec"


class SettingsPage(Page):
    title = "Settings"
    subtitle = "Make TouchGrass work the way you do."

    def __init__(self, overlay_switch: Switch, density: QSlider, height: QSlider, density_label: QLabel, height_label: QLabel,
                 demo_switch: Switch, demo_slider: QSlider, demo_label: QLabel, supports_overlay: bool, overlay_note: str) -> None:
        super().__init__()
        layout = _page_layout(self)
        self.monitor_switch = Switch("Monitor wellness"); self.camera_text = label("", muted=True)
        layout.addWidget(section("Monitoring", [Row("Camera", "", self.camera_text),
                                                Row("Monitor wellness", "Start or stop camera monitoring", self.monitor_switch)]))
        self.breaks_switch = Switch("Show break reminders"); self.interval = ChoiceBox(); self.duration = ChoiceBox(); self.snooze = ChoiceBox()
        layout.addWidget(section("Break reminders", [Row("Show break reminders", "", self.breaks_switch), Row("Monitoring interval", "", self.interval),
                                                     Row("Break duration", "", self.duration), Row("Snooze duration", "", self.snooze)]))
        self.alerts_switch = Switch("Posture alerts"); self.a_threshold = ChoiceBox(); self.a_sustain = ChoiceBox()
        self.a_recover = ChoiceBox(); self.a_cooldown = ChoiceBox(); self.a_snooze = ChoiceBox()
        self.manage_calibration = button("Manage calibration")
        layout.addWidget(section("Posture", [Row("Posture alerts", "A full-screen reminder when poor posture lasts", self.alerts_switch),
                                             Row("Alert sensitivity", "How far from your baseline counts as poor", self.a_threshold),
                                             Row("Alert after", "Poor posture must last this long", self.a_sustain),
                                             Row("Close after", "Good posture this long closes the alert", self.a_recover),
                                             Row("Cooldown", "Quiet time after an alert", self.a_cooldown),
                                             Row("Snooze duration", "", self.a_snooze),
                                             Row("Calibration", "", self.manage_calibration)]))
        self.appearance = ChoiceBox()
        grass_rows: List[QWidget] = [Row("Appearance", "", self.appearance)]
        overlay_switch.setEnabled(supports_overlay)
        grass_rows.append(Row("Grass on the desktop", overlay_note, overlay_switch))
        for name, slider, lab in (("Grass density", density, density_label), ("Grass height", height, height_label)):
            box = QWidget(); bl = QHBoxLayout(box); bl.setContentsMargins(0, 0, 0, 0); slider.setMinimumWidth(160); bl.addWidget(slider); lab.setMinimumWidth(44); bl.addWidget(lab)
            grass_rows.append(Row(name, "", box))
        layout.addWidget(section("Appearance", grass_rows))
        box = QWidget(); bl = QHBoxLayout(box); bl.setContentsMargins(0, 0, 0, 0); demo_slider.setMinimumWidth(160); bl.addWidget(demo_slider); bl.addWidget(demo_label)
        layout.addWidget(section("Demo mode", [Row("Demo mode", f"Simulated score for the grass, and break timers {config.BREAK_DEMO_TIME_SCALE:g}x faster. Measurements are unchanged.", demo_switch),
                                               Row("Simulated score", "", box)]))
        self.clear_button = button("Clear calibration and history")
        layout.addWidget(section("Privacy", [Row("Local camera processing", "Camera frames are processed on this computer and are never saved or sent.", None),
                                             Row("Local data", "Settings and the posture calibration are stored on this computer only.", self.clear_button)]))
        layout.addWidget(section("About", [Row("TouchGrass", f"Local-first screen wellness. Version {__version__}.", None)]))
        layout.addStretch(1)


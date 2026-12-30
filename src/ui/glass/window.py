"""The glass main window. It reuses all of MainWindow's logic (camera worker, wellness, breaks, posture
alerts, overlay, saved settings) and replaces only the view. Screens are in ``pages``.

``MainWindow`` expects a few widgets by name (status label, toggle button, posture panel, grass preview...).
This class builds them as parts of the new screens, so no hidden or duplicate widgets exist.
"""
from dataclasses import replace
from typing import Optional

from PyQt5.QtCore import QSettings, QSize, Qt, QTimer
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                             QSlider, QStackedWidget, QVBoxLayout, QWidget)

import config
from app.settings import BreakSettings, PostureAlertSettings, load_posture_baseline
from graphics.grass_widget import GrassWidget
from system import CameraPermission, services
from ui.glass import icons, theme
from ui.glass.feeds import BreakLog, WellnessFeed
from ui.glass.pages import (ActiveBreakPage, BreaksPage, OverviewPage, PosturePage, SettingsPage, WellnessPage,
                            minutes, seconds)
from ui.glass.theme import qcolor
from ui.glass.widgets import Logo, StatusPill, Switch, button, label, prop
from ui.main_window import MainWindow, _STATUS_LABELS
from ui.overlay import overlay_supported, platform_notes
from services.break_manager import BreakState
from camera.camera_worker import Status
from posture.tracker import PostureState

PAGES = ("Overview", "Wellness", "Posture", "Breaks", "Settings")
_ICONS = {"Overview": "overview", "Wellness": "wellness", "Posture": "posture", "Breaks": "breaks", "Settings": "settings"}
_THEME_KEY = "appearance/theme"
_NARROW_PX = 940
_POSTURE_WORDS = {
    PostureState.GOOD: "Aligned", PostureState.SHIFTED: "Shifted", PostureState.SUSTAINED: "Out of alignment",
    PostureState.RECOVERING: "Recovering", PostureState.UNAVAILABLE: "Unavailable", PostureState.MEASURING: "Measuring",
    PostureState.NOT_CALIBRATED: "Not calibrated", PostureState.MISMATCH: "Recalibrate", PostureState.DISABLED: "Off",
}


class _Root(QWidget):
    """Paints the window's glass: the backdrop (where the system gives no blur) and the window tint."""

    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        if not services().supports_window_blur:
            p.fillRect(self.rect(), qcolor(t.backdrop))
        p.fillRect(self.rect(), qcolor(t.window))
        p.end()


class _Side(QWidget):
    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.fillRect(self.rect(), qcolor(t.sidebar))
        p.setPen(qcolor(t.edge)); p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.end()


class _Toolbar(QWidget):
    def paintEvent(self, _event) -> None:
        t = theme.current()
        p = QPainter(self)
        p.fillRect(self.rect(), qcolor(t.toolbar))
        p.setPen(qcolor(t.edge)); p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        p.end()


class GlassWindow(MainWindow):
    def __init__(self, settings: Optional[QSettings] = None, clock=None) -> None:
        self._quitting = False
        self._native_ready = False
        super().__init__(settings=settings, clock=clock)
        self._finish_setup()

    # --- Building the view (called by MainWindow.__init__) -------------------------------
    def _build_ui(self) -> None:
        self._feed = WellnessFeed()
        self._wellness_panel = self._feed              # MainWindow talks to the feed as it did to its panel.
        self._break_log = BreakLog()
        self._posture_baseline = load_posture_baseline(self._settings)
        name = str(self._settings.value(_THEME_KEY, "dark"))
        theme.set_theme(name if name in theme.THEMES else "dark")

        self._video = QLabel("Camera is off"); self._video.setAlignment(Qt.AlignCenter)
        self._status_value = QLabel(); self._detail = QLabel()
        self._ear_value = QLabel("\u2014"); self._blink_value = QLabel("0")
        for item in (self._ear_value, self._blink_value):
            item.setStyleSheet("font-weight: 600;")
        self._reset_button = button("Reset blink count"); self._reset_button.clicked.connect(self._reset_counter)
        self._break_status = label("", muted=True)
        self._break_now_button = button("Start Break", primary=True)
        self._break_now_button.clicked.connect(lambda: self._break_controller.start_break())
        self._toggle_button = button("Start monitoring")
        self._toggle_button.clicked.connect(self._toggle_monitoring)
        self._grass = GrassWidget(); self._grass.setMinimumSize(10, 10)

        self._overlay_checkbox = Switch("Grass on the desktop")
        self._overlay_checkbox.toggled.connect(self._on_overlay_toggled)
        self._density_slider, self._density_label = self._make_slider(0, int(config.GRASS_MAX_DENSITY * 100), int(config.GRASS_DEFAULT_DENSITY * 100))
        self._height_slider, self._height_label = self._make_slider(20, 150, int(config.GRASS_DEFAULT_HEIGHT_SCALE * 100))
        self._density_slider.valueChanged.connect(self._on_density_changed)
        self._height_slider.valueChanged.connect(self._on_height_changed)
        self._demo_group = Switch("Demo mode")
        self._demo_slider, self._demo_label = self._make_slider(0, 100, config.WELLNESS_DEMO_DEFAULT)
        self._demo_slider.valueChanged.connect(self._on_demo_value_changed)
        self._demo_group.toggled.connect(self._on_demo_toggled)
        self._demo_label.setText(str(self._demo_slider.value()))
        self._on_density_changed(self._density_slider.value()); self._on_height_changed(self._height_slider.value())

        self._posture_panel = PosturePage(self._video)
        self._posture_panel.calibrate_requested.connect(self._calibrate_posture)
        self._posture_panel.cancel_requested.connect(self._cancel_posture_calibration)
        self._posture_panel.clear_requested.connect(self._clear_posture_calibration)
        self._posture_panel.set_baseline(self._posture_baseline)

        self._pages = {
            "Overview": OverviewPage(self._grass, self._feed, self._break_log),
            "Wellness": WellnessPage(self._feed, self._ear_value, self._blink_value, self._reset_button),
            "Posture": self._posture_panel,
            "Breaks": BreaksPage(self._break_status, self._break_now_button, self._break_log),
            "Settings": SettingsPage(self._overlay_checkbox, self._density_slider, self._height_slider, self._density_label,
                                     self._height_label, self._demo_group, self._demo_slider, self._demo_label,
                                     overlay_supported(), platform_notes()),
        }
        self._active_break_page = ActiveBreakPage()
        self._active_break_page.end_clicked.connect(lambda: self._break_controller.end_break_early())

        root = _Root(); self.setCentralWidget(root)
        outer = QHBoxLayout(root); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        self._sidebar = self._build_sidebar(); outer.addWidget(self._sidebar)
        right = QVBoxLayout(); right.setSpacing(0); outer.addLayout(right, 1)
        right.addWidget(self._build_toolbar())
        # Only the visible page counts toward the height (a QStackedWidget would use the tallest page).
        self._stack = QWidget(); sl = QVBoxLayout(self._stack); sl.setContentsMargins(0, 0, 0, 0)
        for page in (*self._pages.values(), self._active_break_page):
            sl.addWidget(page); page.hide()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.NoFrame)
        holder = QWidget(); hl = QVBoxLayout(holder); hl.setContentsMargins(32, 22, 32, 20); hl.setSpacing(14)
        head = QHBoxLayout(); head.setContentsMargins(0, 0, 0, 0)
        titles = QVBoxLayout(); titles.setSpacing(2)
        self._title = label("", h1=True); self._subtitle = label("", muted=True); titles.addWidget(self._title); titles.addWidget(self._subtitle)
        head.addLayout(titles, 1)
        self._pill = StatusPill("Monitoring inactive"); head.addWidget(self._pill, 0, Qt.AlignBottom)
        head.addWidget(self._toggle_button, 0, Qt.AlignBottom)
        self._header = QWidget(); self._header.setLayout(head); hl.addWidget(self._header)
        hl.addWidget(self._stack, 1)
        scroll.setWidget(holder); right.addWidget(scroll, 1)
        self._current = "Overview"
        self.setMinimumSize(820, 560); self.resize(1100, 760); self._narrow = False
        self.setWindowTitle(config.WINDOW_TITLE)
        self._apply_theme()
        theme.on_change(self._apply_theme)     # A bound method: Qt drops it when the window is destroyed.

    def _build_sidebar(self) -> QWidget:
        side = _Side(); side.setFixedWidth(224)
        lay = QVBoxLayout(side); lay.setContentsMargins(14, 12 + services().titlebar_inset_px, 14, 14); lay.setSpacing(4)
        brand = QHBoxLayout(); brand.setContentsMargins(4, 0, 0, 0); brand.addWidget(Logo(40))
        names = QVBoxLayout(); names.setSpacing(0); names.addWidget(label("TouchGrass", **{"h2": True})); names.addWidget(label("Screen wellness", muted=True))
        brand.addLayout(names, 1); lay.addLayout(brand); lay.addSpacing(18)
        lay.addWidget(label("WORKSPACE", kicker=True))
        self._nav = {}
        for name in PAGES:
            b = QPushButton(name); b.setCursor(Qt.PointingHandCursor); prop(b, nav=True); b.setIconSize(QSize(17, 17))
            b.setAccessibleName(name); b.clicked.connect(lambda _c=False, n=name: self.show_page(n)); lay.addWidget(b); self._nav[name] = b
        lay.addStretch(1)
        box = QWidget(); bl = QVBoxLayout(box); bl.setContentsMargins(10, 8, 10, 8); bl.setSpacing(2)
        self._side_status = label("", **{"h2": True}); self._side_status.setStyleSheet("font-size: 12px;")
        self._side_detail = label("", muted=True); bl.addWidget(self._side_status); bl.addWidget(self._side_detail)
        lay.addWidget(box)
        return side

    def _build_toolbar(self) -> QWidget:
        bar = _Toolbar(); bar.setFixedHeight(46)
        lay = QHBoxLayout(bar); lay.setContentsMargins(14, 0, 14, 0)
        self._sidebar_button = QPushButton(); self._sidebar_button.setFlat(True); self._sidebar_button.setFixedSize(34, 30)
        self._sidebar_button.setAccessibleName("Hide sidebar"); self._sidebar_button.setCheckable(True); self._sidebar_button.setChecked(True)
        self._sidebar_button.setCursor(Qt.PointingHandCursor)
        self._sidebar_button.setStyleSheet("QPushButton { border: none; background: transparent; } QPushButton:hover { background: rgba(201,219,250,36); border-radius: 8px; }")
        self._sidebar_button.toggled.connect(self._sidebar.setVisible)
        lay.addWidget(self._sidebar_button)
        self._toolbar_title = label("Overview", **{"h2": True}); lay.addWidget(self._toolbar_title)
        lay.addStretch(1)
        self._demo_chip = label("Demo mode", muted=True); self._demo_chip.hide(); lay.addWidget(self._demo_chip)
        return bar

    # --- Wiring that needs the controllers MainWindow creates after _build_ui ------------------
    def _finish_setup(self) -> None:
        s = self._pages["Settings"]
        s.monitor_switch.toggled.connect(self._on_monitor_switch)
        s.breaks_switch.toggled.connect(self._push_break_settings)
        for box in (s.interval, s.duration, s.snooze):
            box.value_changed.connect(lambda _v: self._push_break_settings())
        b = self._pages["Breaks"]
        for box in (b.interval, b.duration, b.snooze):
            box.value_changed.connect(lambda _v: self._push_break_settings(from_breaks=True))
        s.alerts_switch.toggled.connect(self._push_alert_settings)
        for box in (s.a_threshold, s.a_sustain, s.a_recover, s.a_cooldown, s.a_snooze):
            box.value_changed.connect(lambda _v: self._push_alert_settings())
        s.manage_calibration.clicked.connect(lambda: self.show_page("Posture"))
        s.appearance.value_changed.connect(lambda v: self._set_appearance("light" if v else "dark"))
        s.clear_button.clicked.connect(self._confirm_clear)
        ow = self._pages["Overview"]
        ow.details_link.clicked.connect(lambda: self.show_page("Wellness"))
        ow.chart_details.clicked.connect(lambda: self.show_page("Wellness"))
        ow.start_break.clicked.connect(lambda: self._break_controller.start_break())
        self._break_log_connect()
        self._break_controller.state_changed.connect(lambda _s: self._refresh_all())
        self._feed.updated.connect(self._refresh_all)
        self._load_settings_widgets()
        self._apply_theme()                        # Also styles the reminders, now that they exist.
        self._ui_timer = QTimer(self); self._ui_timer.setInterval(1000); self._ui_timer.timeout.connect(self._refresh_all)
        self._ui_timer.start()
        self.show_page("Overview")

    def _break_log_connect(self) -> None:
        self._break_controller.break_finished.connect(lambda credit, completed: self._break_log.add(completed, credit))

    # --- Settings widgets ---------------------------------------------------------------
    def _load_settings_widgets(self) -> None:
        s, b = self._pages["Settings"], self._pages["Breaks"]
        cur = self._break_controller.settings
        for page in (s, b):
            page.interval.setup((20, 30, 45, 60, 90), cur.interval_min, minutes)
            page.duration.setup((1, 2, 3, 5, 10, 15), cur.duration_min, minutes)
            page.snooze.setup((1, 3, 5, 10, 15), cur.snooze_min, minutes)
        s.breaks_switch.blockSignals(True); s.breaks_switch.setChecked(cur.enabled); s.breaks_switch.blockSignals(False)
        a = self._alert_controller.settings
        s.alerts_switch.blockSignals(True); s.alerts_switch.setChecked(a.enabled); s.alerts_switch.blockSignals(False)
        s.a_threshold.setup((1.2, 1.5, 2.0, 2.5), a.threshold, lambda v: f"{v:g}x tolerance")
        s.a_sustain.setup((5, 6, 8, 10, 15), a.sustain_s, seconds)
        s.a_recover.setup((3, 4, 5, 8), a.recover_s, seconds)
        s.a_cooldown.setup((1, 5, 10, 15, 30), a.cooldown_min, minutes)
        s.a_snooze.setup((5, 10, 15, 30, 60), a.snooze_min, minutes)
        s.appearance.setup((0, 1), 1.0 if theme.current().name == "light" else 0.0, lambda v: "Light" if v else "Dark")
        s.monitor_switch.blockSignals(True); s.monitor_switch.setChecked(self._is_monitoring); s.monitor_switch.blockSignals(False)

    def _push_break_settings(self, from_breaks: bool = False) -> None:
        page = self._pages["Breaks" if from_breaks else "Settings"]
        enabled = self._pages["Settings"].breaks_switch.isChecked()
        self.apply_break_settings(BreakSettings(enabled, page.interval.value(), page.duration.value(), page.snooze.value()).validated())
        self._load_settings_widgets()

    def apply_break_settings(self, values: BreakSettings) -> None:
        super().apply_break_settings(values)
        if hasattr(self, "_pages"):
            self._load_settings_widgets()
            self._refresh_all()

    def _push_alert_settings(self) -> None:
        s = self._pages["Settings"]
        self.apply_posture_alert_settings(PostureAlertSettings(
            s.alerts_switch.isChecked(), s.a_threshold.value(), s.a_sustain.value(), s.a_recover.value(),
            s.a_cooldown.value(), s.a_snooze.value()).validated())

    def _on_monitor_switch(self, on: bool) -> None:
        if on != self._is_monitoring:
            self.start_monitoring() if on else self.stop_monitoring()

    def _set_appearance(self, name: str) -> None:
        self._settings.setValue(_THEME_KEY, name)
        theme.set_theme(name)

    def _apply_theme(self) -> None:
        t = theme.current()
        if hasattr(self, "_alert_controller"):
            from ui.glass.reminders import style_reminders
            style_reminders(self)
        self.setStyleSheet(theme.stylesheet(t))
        for name, b in self._nav.items():
            b.setIcon(icons.icon(_ICONS[name], t.ink if self._current == name else t.muted))
        self._sidebar_button.setIcon(icons.icon("sidebar", t.muted))
        self._pages["Overview"].start_break.setStyleSheet("")
        self.update()

    def _confirm_clear(self) -> None:
        box = QMessageBox(QMessageBox.Question, "Clear calibration and history", "This removes your saved posture calibration and the break history of this session. Settings are kept.",
                          QMessageBox.Cancel | QMessageBox.Ok, self)
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec_() == QMessageBox.Ok:
            self.clear_local_data()

    def clear_local_data(self) -> None:
        self._clear_posture_calibration()
        self._break_log.clear()
        self._feed.history.clear()
        self._refresh_all()

    def _open_settings(self) -> None:
        self.show_page("Settings")

    # --- Navigation ----------------------------------------------------------------------
    def show_page(self, name: str) -> None:
        if name not in self._pages:
            return
        self._current = name
        self._apply_theme_icons()
        self._refresh_all()

    def _apply_theme_icons(self) -> None:
        t = theme.current()
        for n, b in self._nav.items():
            prop(b, current=(n == self._current))
            b.setIcon(icons.icon(_ICONS[n], t.ink if n == self._current else t.muted))

    @property
    def current_page(self) -> str:
        return self._current

    # --- Values the pages read -----------------------------------------------------------
    def posture_summary(self):
        snap = self._snapshot
        reading = snap.posture if snap is not None else None
        if not self._is_monitoring or reading is None:
            if self._posture_baseline is None:
                return "Not calibrated", "Calibrate in Posture", None
            return "\u2014", "Not monitoring" if not self._is_monitoring else "Waiting for a reading", None
        return _POSTURE_WORDS.get(reading.state, reading.status), reading.detail or "Personal baseline set", reading.state

    def next_break_info(self):
        m = self._break_controller.manager
        if m.break_active:
            return None, "On a break"
        if not m.enabled:
            return None, "Break reminders are off"
        every = f"Every {self._break_controller.settings.interval_min:g} minutes"
        return m.time_to_reminder_s(), every

    def break_progress(self) -> float:
        m = self._break_controller.manager
        left = m.time_to_reminder_s() if m.enabled and not m.break_active else None
        return 0.0 if left is None or m.interval_s <= 0 else 100.0 * (1.0 - left / m.interval_s)

    def break_settings_minutes(self) -> float:
        return self._break_controller.settings.duration_min

    def condition(self):
        """The state banner on the Overview: (title, text, action label, action) or None when all is well."""
        status = self._status_value.text()
        if self._is_monitoring and status in ("", _STATUS_LABELS[Status.TRACKING], _STATUS_LABELS[Status.STARTING]):
            return None
        if self._is_monitoring and status == _STATUS_LABELS[Status.NO_FACE]:
            return ("No face detected", "Sit in view of the camera so TouchGrass can resume tracking.", None, None)
        if status == _STATUS_LABELS[Status.ERROR]:
            perm = services().camera_permission()
            if perm in (CameraPermission.DENIED, CameraPermission.RESTRICTED):
                help_text = services().permission_help(perm) or "TouchGrass needs camera access."
                return ("Camera permission denied", help_text, "Open System Settings" if services().is_macos else "Try again",
                        services().open_camera_privacy_settings if services().is_macos else self.start_monitoring)
            return ("Camera unavailable", self._detail.text() or "The camera could not be used.", "Try again", self.start_monitoring)
        if not self._is_monitoring:
            return ("Monitoring inactive", "Start monitoring to see your wellness score.", None, None)
        return None

    # --- Refreshing ----------------------------------------------------------------------
    def _status_pill(self):
        if self._break_controller.break_active:
            return "On a break", False
        cond = self.condition()
        if cond is not None:
            return cond[0], False
        return "Monitoring active", True

    def _refresh_all(self) -> None:
        if not hasattr(self, "_pages") or not hasattr(self, "_ui_timer"):
            return
        on_break = self._break_controller.break_active and self._current != "Settings"
        showing = "Break" if on_break else self._current
        page = self._active_break_page if on_break else self._pages[self._current]
        for other in (*self._pages.values(), self._active_break_page):
            other.setVisible(other is page)
        self._header.setVisible(not on_break)
        self._title.setText(self._pages[self._current].title); self._subtitle.setText(self._pages[self._current].subtitle)
        self._toolbar_title.setText(showing)
        text, active = self._status_pill()
        self._pill.set_state(text, active)
        self._pill.setVisible(self._current == "Overview")
        self._toggle_button.setVisible(self._current == "Overview")
        self._toggle_button.setIcon(icons.icon("pause" if self._is_monitoring else "play", theme.current().ink, 16))
        self._side_status.setText(text); self._side_detail.setText("Camera is on" if self._is_monitoring else "Camera is off")
        self._demo_chip.setVisible(self.demo_mode)
        cond = self.condition()
        ow = self._pages["Overview"]
        ow.banner.setVisible(cond is not None and not on_break)
        if cond is not None:
            ow.banner_title.setText(cond[0]); ow.banner_text.setText(cond[1])
            ow.banner_action.setVisible(cond[2] is not None)
            if cond[2]:
                ow.banner_action.setText(cond[2])
                try:
                    ow.banner_action.clicked.disconnect()
                except TypeError:
                    pass
                ow.banner_action.clicked.connect(lambda _c=False, f=cond[3]: f())
        self._break_now_button.setEnabled(self._is_monitoring and self._break_controller.can_start_break)
        page.refresh(self)
        s = self._pages["Settings"]
        s.monitor_switch.blockSignals(True); s.monitor_switch.setChecked(self._is_monitoring); s.monitor_switch.blockSignals(False)
        s.camera_text.setText(f"Camera {config.CAMERA_INDEX}, {config.CAMERA_WIDTH}x{config.CAMERA_HEIGHT}")
        ow.start_break.setEnabled(self._is_monitoring and self._break_controller.can_start_break)
        popover = getattr(self, "_menu_bar", None)
        if popover is not None:
            popover.refresh()

    def resizeEvent(self, event) -> None:
        """Below a width where the content no longer fits beside the sidebar, the sidebar folds away
        (the button in the toolbar brings it back)."""
        super().resizeEvent(event)
        narrow = event.size().width() < _NARROW_PX
        if narrow != getattr(self, "_narrow", False) and hasattr(self, "_sidebar_button"):
            self._narrow = narrow
            self._sidebar_button.setChecked(not narrow)

    # --- Native window effects -------------------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._native_ready:
            self._native_ready = True
            self.setAttribute(Qt.WA_TranslucentBackground, services().supports_window_blur)
            services().prepare_main_window(self)

    # --- Closing -----------------------------------------------------------------------
    def closeEvent(self, event) -> None:
        bar = getattr(self, "_menu_bar", None)
        if bar is not None and bar.available and not self._quitting and self.isVisible():
            event.ignore(); self.hide()          # Keep monitoring from the menu bar.
            return
        super().closeEvent(event)

    def install_menu_bar(self) -> None:
        from ui.glass.menubar import MenuBar
        if getattr(self, "_menu_bar", None) is None:
            self._menu_bar = MenuBar(self)

    def quit_application(self) -> None:
        self._quitting = True
        QApplication.quit()

    def shutdown(self) -> None:
        # Stop following theme changes: shutting down deletes the reminder windows this would restyle.
        try:
            theme._manager.changed.disconnect(self._apply_theme)
        except TypeError:
            pass                                    # Already disconnected (shutdown runs more than once).
        bar = getattr(self, "_menu_bar", None)
        if bar is not None:
            bar.shutdown()
        if hasattr(self, "_ui_timer"):
            self._ui_timer.stop()
        super().shutdown()

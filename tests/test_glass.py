"""The glass interface: platform adapter, theme, feeds, widgets, window behaviour, menu bar, onboarding."""
import dataclasses
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import helpers  # noqa: F401
from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])
import config  # noqa: E402
import system  # noqa: E402
import test_main_window_breaks as base  # noqa: E402
import ui.main_window as main_window_module  # noqa: E402
from app.settings import load_break_settings, load_posture_alert_settings  # noqa: E402
from system import CameraPermission, GenericServices  # noqa: E402
from system.macos import MacServices, _AV_STATUS  # noqa: E402
from test_posture_alerts import poor, status  # noqa: E402
from ui.glass import theme  # noqa: E402
from ui.glass.feeds import BreakLog, WellnessFeed  # noqa: E402
from ui.glass.menubar import MenuBar  # noqa: E402
from ui.glass.onboarding import OnboardingDialog  # noqa: E402
from ui.glass.widgets import Bar, Ring, Switch, TrendChart, format_clock, format_span  # noqa: E402
from ui.glass.window import GlassWindow  # noqa: E402


class FakeServices(GenericServices):
    def __init__(self, permission=CameraPermission.UNKNOWN, mac=False):
        self.permission, self.is_macos = permission, mac
        self.opened, self.requested, self.overlay_prepared = 0, [], 0

    def camera_permission(self):
        return self.permission

    def request_camera_permission(self, callback):
        self.requested.append(callback)

    def open_camera_privacy_settings(self):
        self.opened += 1
        return True

    def permission_help(self, state):
        return "Use System Settings." if state == CameraPermission.DENIED else ""

    def prepare_overlay_window(self, window):
        self.overlay_prepared += 1


class StartupTests(unittest.TestCase):
    def test_default_ui_is_glass_on_every_system(self):
        from app import application
        for platform_name, expected in (("darwin", "glass"), ("linux", "glass"), ("win32", "glass")):
            with mock.patch("sys.platform", platform_name):
                self.assertEqual(application.default_ui(), expected, platform_name)

    def test_both_windows_can_be_created(self):
        from app import application
        for ui, expected in (("glass", "GlassWindow"), ("classic", "MainWindow")):
            with mock.patch.object(main_window_module, "CameraWorker", base.FakeWorker):
                window = application.create_window(ui)
                self.assertEqual(type(window).__name__, expected)
                window.shutdown(); window.close()

    def test_entry_point_chooses_the_default_by_platform(self):
        source = open(os.path.join(os.path.dirname(__file__), "..", "src", "main.py")).read()
        self.assertIn("default=None", source)
        self.assertIn("ui=args.ui or default_ui()", source)


class PlatformTests(unittest.TestCase):
    def tearDown(self):
        system.set_services(None)

    def test_linux_uses_the_generic_adapter_and_its_calls_do_nothing(self):
        s = GenericServices()
        self.assertFalse(s.is_macos or s.supports_window_blur)
        self.assertEqual(s.titlebar_inset_px, 0)
        self.assertEqual(s.camera_permission(), CameraPermission.UNKNOWN)
        self.assertFalse(s.open_camera_privacy_settings())
        got = []
        s.request_camera_permission(got.append)
        self.assertEqual(got, [True])
        for call in (s.prepare_main_window, s.prepare_overlay_window, s.prepare_reminder_window):
            call(object())

    def test_services_selects_by_platform_and_can_be_replaced(self):
        system.set_services(None)
        with mock.patch("sys.platform", "linux"):
            self.assertEqual(system.services().name, "generic")
        system.set_services(None)
        with mock.patch("sys.platform", "darwin"):
            self.assertEqual(system.services().name, "macos")

    def test_macos_adapter_degrades_without_pyobjc(self):
        # Hide PyObjC even where it is installed (the macOS runner), so no real permission prompt can appear.
        hidden = {name: None for name in ("objc", "AppKit", "Foundation", "AVFoundation")}
        with mock.patch.dict(sys.modules, hidden):
            self._degrades()

    def _degrades(self):
        s = MacServices()
        self.assertTrue(s.is_macos and s.supports_window_blur and s.titlebar_inset_px > 0)
        self.assertEqual(s.camera_permission(), CameraPermission.UNKNOWN)   # No AVFoundation here.
        answers = []
        s.request_camera_permission(answers.append)
        self.assertEqual(answers, [True])
        from PyQt5.QtWidgets import QWidget
        widget = QWidget(); widget.show()
        for call in (s.prepare_main_window, s.prepare_overlay_window, s.prepare_reminder_window):
            call(widget)
        widget.close()

    def test_macos_adapter_never_wraps_a_handle_off_the_cocoa_platform(self):
        """Regression: wrapping offscreen winId() as an NSView crashed the process on the macOS runner."""
        import types
        import system.macos as mac
        wrapped = []
        fake_objc = types.SimpleNamespace(objc_object=lambda **kw: wrapped.append(kw) or (_ for _ in ()).throw(AssertionError("wrapped")))
        from PyQt5.QtWidgets import QWidget
        widget = QWidget(); widget.show()
        with mock.patch.dict(sys.modules, {"objc": fake_objc}):
            self.assertFalse(mac.native_cocoa())                        # offscreen / xcb here
            self.assertIsNone(mac._nswindow(widget))
            s = MacServices()
            s.prepare_main_window(widget); s.prepare_overlay_window(widget); s.prepare_reminder_window(widget)
        self.assertEqual(wrapped, [])
        widget.close()

    def test_macos_adapter_wraps_only_created_native_windows_on_cocoa(self):
        import types
        import system.macos as mac
        from PyQt5.QtWidgets import QWidget
        ns_window = mock.Mock()
        view = types.SimpleNamespace(window=lambda: ns_window)
        calls = []
        fake_objc = types.SimpleNamespace(objc_object=lambda **kw: calls.append(kw) or view)
        widget = QWidget()
        with mock.patch.dict(sys.modules, {"objc": fake_objc}), mock.patch.object(mac, "native_cocoa", return_value=True):
            self.assertIsNone(mac._nswindow(widget))                  # Not created yet: never forces creation.
            self.assertEqual(calls, [])
            widget.show()
            self.assertIs(mac._nswindow(widget), ns_window)
            self.assertEqual(len(calls), 1)
            MacServices().prepare_overlay_window(widget)
            ns_window.setIgnoresMouseEvents_.assert_called_with(True)
            ns_window.setLevel_.assert_called()
        widget.close()

    def test_macos_status_codes_map_to_permission_states(self):
        self.assertEqual(_AV_STATUS[0], CameraPermission.NOT_DETERMINED)
        self.assertEqual(_AV_STATUS[2], CameraPermission.DENIED)
        self.assertEqual(_AV_STATUS[3], CameraPermission.GRANTED)
        self.assertIn("System Settings", MacServices().permission_help(CameraPermission.DENIED))

    def test_overlay_asks_the_adapter_to_configure_it(self):
        fake = FakeServices(); system.set_services(fake)
        from ui.overlay import OverlayWindow
        o = OverlayWindow(); o.show_overlay()
        self.assertEqual(fake.overlay_prepared, 1)
        o.shutdown()


class ThemeTests(unittest.TestCase):
    def tearDown(self):
        theme.set_theme("dark")

    def test_tokens_match_the_figma_export(self):
        d = theme.DARK
        self.assertEqual((d.ink, d.muted, d.panel, d.window, d.positive), ("#f1f3f6", "#b3bdca", "#202830ed", "#171e28d9", "#bce497"))
        self.assertEqual((theme.LIGHT.ink, theme.LIGHT.positive), ("#1b2530", "#355f2e"))

    def test_hex8_is_rgba_in_css_order(self):
        c = theme.qcolor("#d5e4ff24")
        self.assertEqual((c.red(), c.green(), c.blue(), c.alpha()), (0xd5, 0xe4, 0xff, 0x24))
        self.assertEqual(theme.css("#202830ed"), "rgba(32,40,48,237)")
        self.assertEqual(theme.qcolor("#101728").alpha(), 255)

    def test_switching_theme_notifies_and_changes_the_stylesheet(self):
        seen = []
        theme.on_change(lambda: seen.append(theme.current().name))
        theme.set_theme("light"); theme.set_theme("light"); theme.set_theme("dark")
        self.assertEqual(seen[-2:], ["light", "dark"])
        self.assertNotEqual(theme.stylesheet(theme.DARK), theme.stylesheet(theme.LIGHT))
        theme.set_theme("nonsense")
        self.assertEqual(theme.current().name, "dark")


class FeedTests(unittest.TestCase):
    def snap(self, t, rate=15.0, elapsed=0.0, **kw):
        return dataclasses.replace(base.snapshot(rate=rate), timestamp=t, session_elapsed_s=elapsed, **kw)

    def test_history_samples_at_a_limited_rate_and_skips_pauses_and_missing_rates(self):
        f = WellnessFeed()
        for i in range(20):
            f.show_snapshot(self.snap(100.0 + i, elapsed=i), None)
        self.assertEqual(len(f.history), 4)            # One point per 5 s.
        f.show_snapshot(self.snap(200.0, paused=True, elapsed=30), None)
        f.show_snapshot(self.snap(210.0, blink_rate=None, elapsed=40), None)
        self.assertEqual(len(f.history), 4)

    def test_new_session_restarts_history_but_stopping_keeps_it(self):
        f = WellnessFeed()
        f.show_snapshot(self.snap(1.0, elapsed=100), None); f.show_snapshot(self.snap(10.0, elapsed=109), None)
        f.clear("stopped")
        self.assertEqual(len(f.history), 2); self.assertIsNone(f.score)
        f.show_snapshot(self.snap(500.0, elapsed=2), None)
        self.assertEqual(len(f.history), 1)

    def test_simulated_score_replaces_only_the_score(self):
        f = WellnessFeed(); f.set_demo(True)
        f.show_snapshot(self.snap(1.0, elapsed=1), 33.0)
        self.assertEqual((f.score, f.label), (33.0, "Simulated"))
        self.assertEqual(f.blink_rate, 15.0)
        f.show_simulated(70.0)
        self.assertEqual(f.score, 70.0); self.assertIsNone(f.snapshot)

    def test_break_log_orders_newest_first_and_clears(self):
        log = BreakLog(); got = []
        log.changed.connect(lambda: got.append(1))
        log.add(True, 1.0, datetime(2026, 1, 1)); log.add(False, .4, datetime(2026, 1, 2))
        self.assertEqual([r.completed for r in log.records], [False, True])
        log.clear()
        self.assertEqual((log.records, len(got)), ([], 3))


class WidgetTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(format_clock(0), "00:00"); self.assertEqual(format_clock(59.2), "01:00"); self.assertEqual(format_clock(300), "05:00")
        self.assertEqual(format_span(154), "2m 34s"); self.assertEqual(format_span(3720), "1h 02m")

    def test_bar_clamps_and_ring_holds_value(self):
        b = Bar(); b.set_value(150); self.assertEqual(b.value, 100.0); b.set_value(-5); self.assertEqual(b.value, 0.0)
        r = Ring(); r.set_value(82.0); self.assertEqual(r.value, 82.0); r.set_value(None); self.assertIsNone(r.value)

    def test_chart_keeps_only_the_window(self):
        c = TrendChart(); c.set_points([(0, 10), (1700, 12), (1790, 14)], now=1800, window_s=1800)
        self.assertEqual(c.point_count, 3)
        c.set_points([(0, 10), (1000, 12)], now=2000, window_s=1800)
        self.assertEqual(c.point_count, 1)
        c.grab()

    def test_building_rows_never_shows_a_window_of_its_own(self):
        """Regression: Row showed its detail label before it had a parent, so it flashed up as its own window."""
        from PyQt5.QtCore import QEvent, QObject
        from ui.glass.widgets import Row

        class ShowSpy(QObject):
            def __init__(self):
                super().__init__(); self.windows = []
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Show and obj.isWidgetType() and obj.isWindow():
                    self.windows.append(type(obj).__name__)
                return False

        spy = ShowSpy(); _app.installEventFilter(spy)
        try:
            with_detail, without = Row("Title", "A detail line"), Row("Title")
        finally:
            _app.removeEventFilter(spy)
        self.assertEqual(spy.windows, [])
        self.assertFalse(with_detail.detail.isHidden()); self.assertTrue(without.detail.isHidden())
        without.set_detail("now"); self.assertFalse(without.detail.isHidden())
        without.set_detail(""); self.assertTrue(without.detail.isHidden())

    def test_switch_behaves_like_a_checkbox(self):
        s = Switch("x"); seen = []
        s.toggled.connect(seen.append)
        s.setChecked(True); s.click()
        self.assertEqual(seen, [True, False]); self.assertEqual(s.accessibleName(), "x")


class GlassCase(unittest.TestCase):
    def setUp(self):
        base.FakeWorker.instances = []
        self.tmp = tempfile.TemporaryDirectory()
        self.q = QSettings(os.path.join(self.tmp.name, "s.ini"), QSettings.IniFormat)
        self.clock = type("Clock", (), {"t": 9000.0, "__call__": lambda s: s.t})()
        self.patch = mock.patch.object(main_window_module, "CameraWorker", base.FakeWorker); self.patch.start()
        self.fake = FakeServices(); system.set_services(self.fake)
        self.w = GlassWindow(settings=self.q, clock=self.clock); self.w.show()

    def tearDown(self):
        self.w.shutdown(); self.w.close(); self.patch.stop(); system.set_services(None); theme.set_theme("dark"); self.tmp.cleanup()

    def start(self):
        self.w.start_monitoring()
        self.worker = base.FakeWorker.instances[-1]
        self.worker.status_changed.emit("tracking", "Face tracked")
        return self.worker

    def feed_snapshots(self, n=12, **kw):
        snap = dataclasses.replace(base.snapshot(growth=.8, rate=15.0), overall_score=82.0, **kw)
        for i in range(n):
            self.worker.wellness_changed.emit(dataclasses.replace(snap, timestamp=1000.0 + 6 * i, session_elapsed_s=6.0 * i, blink_rate=12.0 + i % 4))


class WindowTests(GlassCase):
    def test_starts_on_overview_inactive_with_no_invented_values(self):
        o = self.w._pages["Overview"]
        self.assertEqual(self.w.current_page, "Overview")
        self.assertIsNone(o.ring.value)
        self.assertEqual(o.m_session.value.text(), "\u2014")
        self.assertEqual(self.w._pill.text(), "Monitoring inactive")
        self.assertEqual(self.w.condition()[0], "Monitoring inactive")
        self.assertEqual(self.w._toggle_button.text(), "Start monitoring")

    def test_live_data_reaches_the_overview_and_other_pages(self):
        self.start(); self.feed_snapshots()
        self.w._refresh_all()
        o = self.w._pages["Overview"]
        self.assertEqual(o.ring.value, 82.0); self.assertEqual(o.verdict.text(), "Good")
        self.assertEqual(self.w._pill.text(), "Monitoring active")
        self.assertIn("m", o.m_session.value.text()); self.assertIn("/ min", o.m_blink.value.text())
        self.assertGreaterEqual(o.chart.point_count, 2)
        self.assertEqual(o.m_break.value.text()[2], ":")
        self.assertIsNone(self.w.condition())
        self.w.show_page("Wellness"); w = self.w._pages["Wellness"]
        self.assertEqual(w.m_score.value.text(), "82 / 100")
        self.assertEqual(w.m_blinks.value.text(), self.w._blink_value.text())
        self.assertTrue(w.breakdown.isVisibleTo(self.w) and not w.empty.isVisibleTo(self.w))

    def test_navigation_shows_one_page_at_a_time(self):
        for name in ("Wellness", "Posture", "Breaks", "Settings", "Overview"):
            self.w.show_page(name)
            self.assertEqual(self.w.current_page, name)
            visible = [n for n, p in self.w._pages.items() if p.isVisibleTo(self.w)]
            self.assertEqual(visible, [name])
        self.w.show_page("Nonexistent")
        self.assertEqual(self.w.current_page, "Overview")

    def test_error_states_distinguish_unavailable_from_permission_denied(self):
        worker = self.start()
        worker.fail("No camera found.")
        self.assertEqual(self.w.condition()[0], "Camera unavailable")
        self.assertIn("No camera found", self.w.condition()[1])
        self.fake.permission, self.fake.is_macos = CameraPermission.DENIED, True
        title, text, action, fn = self.w.condition()
        self.assertEqual((title, action), ("Camera permission denied", "Open System Settings"))
        fn(); self.assertEqual(self.fake.opened, 1)
        self.w._refresh_all()
        self.assertEqual(self.w._pill.text(), "Camera permission denied")

    def test_no_face_state(self):
        worker = self.start(); worker.status_changed.emit("no_face", "Looking for a face")
        self.assertEqual(self.w.condition()[0], "No face detected")

    def test_toggle_and_settings_switch_start_and_stop_monitoring(self):
        self.w._toggle_button.click()
        self.assertTrue(self.w._is_monitoring)
        self.assertTrue(self.w._pages["Settings"].monitor_switch.isChecked())
        self.w._pages["Settings"].monitor_switch.click()
        self.assertFalse(self.w._is_monitoring)
        self.assertEqual(base.FakeWorker.instances[-1].running, False)      # Camera released.

    def test_break_flow_shows_the_break_page_and_logs_it(self):
        self.start(); self.w._break_now_button.click()
        self.assertTrue(self.w._break_controller.break_active)
        self.assertTrue(self.w._active_break_page.isVisibleTo(self.w) and not self.w._header.isVisibleTo(self.w))
        self.assertEqual(self.w._pill.text(), "On a break")
        self.assertIn(("start",), self.worker.calls)
        self.w._active_break_page.end_button.click()
        self.assertFalse(self.w._active_break_page.isVisibleTo(self.w))
        self.assertEqual(len(self.w._break_log.records), 1)
        self.assertFalse(self.w._break_log.records[0].completed)
        self.w.show_page("Breaks")
        self.assertIn("Ended early", self.w._pages["Breaks"].findChildren(type(self.w._break_status))[-1].text() + " ".join(l.text() for l in self.w._pages["Breaks"].findChildren(type(self.w._break_status))))

    def test_break_timing_selects_persist_and_apply(self):
        s = self.w._pages["Settings"]
        s.interval.setCurrentIndex(s.interval.findData(20.0)); s.interval.value_changed.emit(20.0)
        self.assertEqual(self.w._break_controller.settings.interval_min, 20.0)
        self.assertEqual(load_break_settings(self.q).interval_min, 20.0)
        s.breaks_switch.click()
        self.assertFalse(load_break_settings(self.q).enabled)
        b = self.w._pages["Breaks"]
        b.duration.setCurrentIndex(b.duration.findData(10.0)); b.duration.value_changed.emit(10.0)
        self.assertEqual(load_break_settings(self.q).duration_min, 10.0)
        self.assertEqual(s.duration.value(), 10.0)

    def test_saved_non_preset_value_is_kept_in_the_select(self):
        self.w.apply_break_settings(dataclasses.replace(self.w._break_controller.settings, interval_min=37.0))
        self.assertEqual(self.w._pages["Settings"].interval.value(), 37.0)

    def test_posture_alert_settings_persist_and_apply(self):
        s = self.w._pages["Settings"]
        s.alerts_switch.click()
        self.assertFalse(load_posture_alert_settings(self.q).enabled)
        self.assertFalse(self.w._alert_controller.settings.enabled)
        s.a_sustain.setCurrentIndex(s.a_sustain.findData(8.0)); s.a_sustain.value_changed.emit(8.0)
        self.assertEqual(load_posture_alert_settings(self.q).sustain_s, 8.0)

    def test_appearance_persists_and_restyles(self):
        s = self.w._pages["Settings"]
        s.appearance.setCurrentIndex(s.appearance.findData(1.0)); s.appearance.value_changed.emit(1.0)
        self.assertEqual(theme.current().name, "light")
        self.assertEqual(str(self.q.value("appearance/theme")), "light")
        self.assertIn(theme.LIGHT.ink, self.w.styleSheet())
        self.w.grab()

    def test_changing_the_theme_after_a_window_shut_down_is_safe(self):
        """Regression (seen on macOS CI): a shut-down window stayed subscribed to theme changes and touched
        its deleted posture-alert card, which aborted the process."""
        other = GlassWindow(settings=self.q, clock=self.clock)
        other.shutdown()
        from PyQt5.QtCore import QEvent
        _app.sendPostedEvents(None, QEvent.DeferredDelete)   # Run the pending deleteLater() calls now.
        hooks = []
        old_hook = sys.excepthook
        sys.excepthook = lambda *exc: hooks.append(exc)
        try:
            theme.set_theme("light"); theme.set_theme("dark")
        finally:
            sys.excepthook = old_hook
        self.assertEqual(hooks, [], [str(h[1]) for h in hooks])
        other.close()

    def test_theme_is_restored_on_the_next_launch(self):
        self.q.setValue("appearance/theme", "light"); self.q.sync()
        w2 = GlassWindow(settings=self.q, clock=self.clock)
        self.assertEqual(theme.current().name, "light"); w2.shutdown(); w2.close()

    def test_demo_switch_drives_the_feed_and_break_timers(self):
        self.w._demo_group.setChecked(True)
        self.assertTrue(self.w.demo_mode and self.w._feed.demo and self.w._break_controller.demo)
        self.assertEqual(self.w._feed.score, float(self.w._demo_slider.value()))
        self.assertTrue(self.w._demo_chip.isVisibleTo(self.w))

    def test_posture_page_keeps_the_panel_contract(self):
        p = self.w._posture_panel
        self.assertFalse(p.calibrate_button.isEnabled())
        self.start()
        self.assertTrue(p.calibrate_button.isEnabled())
        p.calibrate_button.click()
        self.assertIn(("calibrate",), self.worker.posture_calls)
        self.assertTrue(p.cancel_button.isVisibleTo(p) and p.progress.isVisibleTo(p))
        self.worker.posture_changed.emit(status(0.4))
        self.assertIn("0.4x", p.m_dev.value.text())

    def test_clear_local_data_removes_calibration_and_history_but_not_settings(self):
        from test_posture_ui import stamped
        from app.settings import load_posture_baseline, save_posture_baseline
        self.w._posture_baseline = stamped(); save_posture_baseline(self.q, stamped())
        self.w._break_log.add(True, 1.0)
        self.w.apply_break_settings(dataclasses.replace(self.w._break_controller.settings, interval_min=45.0))
        self.w.clear_local_data()
        self.assertIsNone(load_posture_baseline(self.q)); self.assertEqual(self.w._break_log.records, [])
        self.assertEqual(load_break_settings(self.q).interval_min, 45.0)

    def test_worker_is_released_on_shutdown_and_nothing_hidden_is_left_over(self):
        worker = self.start()
        self.w.shutdown()
        self.assertFalse(worker.running)

    def test_posture_alert_still_hides_the_overlay_here_too(self):
        self.start()
        for _ in range(8):
            self.clock.t += 1.0; self.worker.posture_changed.emit(poor())
        self.assertTrue(self.w._alert_controller.alert_visible)
        self.assertTrue(self.w._overlay_suppressed)
        self.w._alert_controller.dismiss()
        self.assertFalse(self.w._overlay_suppressed)

    def test_layout_fits_at_every_supported_width_and_folds_the_sidebar_when_narrow(self):
        for width in (820, 939, 940, 1100, 1500):
            self.w.resize(width, 700); _app.processEvents()
            side = 0 if self.w._sidebar.isHidden() else self.w._sidebar.width()
            self.assertEqual(self.w._sidebar.isHidden(), width < 940, width)
            for name in self.w._pages:
                self.w.show_page(name); _app.processEvents()
                self.assertLessEqual(self.w._pages[name].minimumSizeHint().width(), width - side - 64, (name, width))
        self.w.resize(820, 700); _app.processEvents()
        self.w._sidebar_button.click()                       # The user can bring the sidebar back.
        self.assertFalse(self.w._sidebar.isHidden())


class MenuBarAndOnboardingTests(GlassCase):
    def no_tray(self):
        return mock.patch("ui.glass.menubar.QSystemTrayIcon.isSystemTrayAvailable", return_value=False)

    def test_popover_shows_real_values_and_controls_monitoring(self):
        with self.no_tray():
            bar = MenuBar(self.w)
        self.assertFalse(bar.available)                 # No tray in the test platform.
        self.start(); self.feed_snapshots()
        bar.popover.refresh()
        self.assertEqual(bar.popover.rows["Wellness score"].text(), "82 / 100")
        self.assertEqual(bar.popover.toggle.text(), "Pause monitoring")
        bar.popover.toggle.click()
        self.assertFalse(self.w._is_monitoring)
        self.assertEqual(bar.popover.toggle.text(), "Start monitoring")
        bar.show_popover(); self.assertTrue(bar.popover.isVisible())
        bar.popover.open.click(); self.assertFalse(bar.popover.isVisible())
        bar.shutdown()

    def test_closing_the_window_quits_when_there_is_no_menu_bar_item(self):
        with self.no_tray():
            self.w.install_menu_bar()
        self.assertFalse(self.w._menu_bar.available)
        self.w.close()
        self.assertFalse(self.w.isVisible())

    def test_with_a_menu_bar_item_closing_the_window_keeps_monitoring(self):
        with mock.patch("ui.glass.menubar.QSystemTrayIcon.isSystemTrayAvailable", return_value=True), \
             mock.patch("ui.glass.menubar.QSystemTrayIcon.isVisible", return_value=True):
            self.w.install_menu_bar()
            self.assertTrue(self.w._menu_bar.available)
            worker = self.start()
            self.w.close()
            self.assertFalse(self.w.isVisible())
            self.assertTrue(worker.running)                 # Monitoring goes on from the menu bar.
            self.w.show(); self.w.quit_application_flag = None
            with mock.patch("ui.glass.window.QApplication.quit") as quit_:
                self.w.quit_application()
                quit_.assert_called_once()
            self.w.close()                                   # Quitting really closes.
            self.assertFalse(worker.running)

    def test_dialogs_use_the_theme_background_so_text_stays_readable(self):
        """Regression: the Welcome screen drew near-white text on the light system dialog background."""
        from PyQt5.QtWidgets import QMessageBox
        def lightness(widget):
            widget.show(); _app.processEvents()
            colour = widget.grab().toImage().pixelColor(3, 3)
            widget.close()
            return colour.lightness()
        for name, dark in (("dark", True), ("light", False)):
            theme.set_theme(name)
            for dialog in (OnboardingDialog(self.w),
                           QMessageBox(QMessageBox.Question, "t", "x", QMessageBox.Ok, self.w)):
                value = lightness(dialog)
                self.assertTrue(value < 90 if dark else value > 170, (name, type(dialog).__name__, value))

    def test_onboarding_for_each_permission_state(self):
        for state, allow, start in ((CameraPermission.GRANTED, False, True), (CameraPermission.NOT_DETERMINED, True, False),
                                    (CameraPermission.DENIED, False, False), (CameraPermission.UNKNOWN, False, True)):
            self.fake.permission = state
            d = OnboardingDialog(); d.show()
            self.assertEqual((d.allow_button.isVisibleTo(d), d.start_button.isEnabled()), (allow, start), state)
            d.close()

    def test_onboarding_requests_permission_and_updates_when_answered(self):
        self.fake.permission = CameraPermission.NOT_DETERMINED
        d = OnboardingDialog(); d.show()
        d.allow_button.click()
        self.assertEqual(len(self.fake.requested), 1)
        self.fake.permission = CameraPermission.GRANTED
        self.fake.requested[0](True)
        self.assertTrue(d.start_button.isEnabled() and not d.allow_button.isVisibleTo(d))
        d.close()

    def test_onboarding_denied_offers_system_settings_on_macos(self):
        self.fake.permission, self.fake.is_macos = CameraPermission.DENIED, True
        d = OnboardingDialog(); d.show()
        self.assertTrue(d.settings_button.isVisibleTo(d))
        d.settings_button.click(); self.assertEqual(self.fake.opened, 1)
        d.close()


class ReminderStyleTests(GlassCase):
    def test_reminders_follow_the_theme_and_keep_their_flags(self):
        dialog = self.w._break_controller.dialog
        self.assertIn(theme.DARK.primary, dialog.styleSheet())
        card = self.w._alert_controller.window.card
        self.assertTrue(card.windowFlags() & Qt.WindowStaysOnTopHint and card.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        theme.set_theme("light")
        self.assertIn(theme.LIGHT.primary, dialog.styleSheet())
        self.assertTrue(dialog.windowFlags() & Qt.WindowStaysOnTopHint)
        card.grab()


if __name__ == "__main__":
    unittest.main()

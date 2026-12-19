"""MainWindow wellness and grass behaviour, driven with synthetic snapshots (offscreen Qt)."""

import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import helpers  # noqa: F401
from PyQt5.QtWidgets import QApplication

# Create the application before importing OpenCV (through ui.main_window): OpenCV's bundled
# Qt plugin path can otherwise break the real display platform.
_app = QApplication.instance() or QApplication([])

import config  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from wellness.evaluator import growth_from_score  # noqa: E402
from wellness.models import Indicator, WellnessSnapshot  # noqa: E402


class StubWorker:
    """Stands in for a running CameraWorker."""

    def isRunning(self):
        return True

    def request_stop(self):
        pass

    def wait(self, *_):
        return True

    def deleteLater(self):
        pass


def snapshot(growth=0.0, score=80.0, rate=14.0, face=True, elapsed=65.0):
    blink = Indicator("blink", "Blink behaviour", 0.6, 90.0, "Normal", f"{rate:.1f} blinks/min")
    session = Indicator("session", "Session duration", 0.4, 100.0, "Comfortable", "Uninterrupted: 1 min")
    return WellnessSnapshot(
        timestamp=0.0, face_present=face, overall_score=score, overall_label="Good", growth=growth,
        basis="Blink behaviour and session duration", blink_rate=rate, blink_state="normal",
        blink_status="Normal", session_elapsed_s=elapsed, uninterrupted_s=elapsed, on_break=False,
        indicators=(blink, session),
    )


def wait_for_stable_size(window, timeout=3.0):
    """Process events until the window size stops changing (a window manager resizes asynchronously)."""
    deadline = time.monotonic() + timeout
    last, stable = None, 0
    while time.monotonic() < deadline and stable < 20:
        _app.processEvents()
        time.sleep(0.01)
        size = (window.width(), window.height())
        stable = stable + 1 if size == last else 0
        last = size
    return last


def settle(window, seconds=12.0, dt=1 / 30):
    for _ in range(round(seconds / dt)):
        window._tick_growth(dt)


def temp_settings(directory):
    """A QSettings file inside a temporary directory, so tests never touch the user's settings."""
    from PyQt5.QtCore import QSettings

    return QSettings(os.path.join(directory, "test.ini"), QSettings.IniFormat)


class MainWindowTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.window = MainWindow(settings=temp_settings(self._tmp.name))
        self.window.show()

    def tearDown(self):
        self.window._worker = None
        self.window.close()
        self._tmp.cleanup()

    def monitoring(self, snap):
        self.window._worker = StubWorker()
        self.window._on_wellness(snap)

    def test_starts_with_no_assessment_no_grass_and_demo_off(self):
        w = self.window
        settle(w, 1)
        self.assertEqual(w._grass.growth, 0.0)
        self.assertFalse(w.demo_mode)
        self.assertFalse(w._demo_slider.isEnabled())     # Demo controls are inert unless demo mode is on.
        self.assertIn("Not monitoring", w._wellness_panel._rate_status.text())

    def test_live_snapshot_is_displayed(self):
        w = self.window
        self.monitoring(snapshot(growth=0.2, score=72.0, rate=13.4, elapsed=3725.0))
        panel = w._wellness_panel
        self.assertIn("72", panel._overall_value.text())
        self.assertIn("13.4", panel._rate_value.text())
        self.assertIn("Normal", panel._rate_status.text())
        self.assertIn("1:02:05", panel._session_value.text())
        self.assertIn("Blink behaviour", panel._rows["blink"].caption.text())
        self.assertIn("60%", panel._rows["blink"].caption.text())
        self.assertIn("approximate", panel.title().lower())

    def test_missing_data_is_shown_as_unavailable(self):
        w = self.window
        blink = Indicator("blink", "Blink behaviour", 0.6, None, "Calibrating (20 s left)", "Not enough data yet")
        session = Indicator("session", "Session duration", 0.4, 100.0, "Comfortable", "Uninterrupted: 0 s")
        snap = WellnessSnapshot(0.0, True, 100.0, "Good", 0.0, "Session duration only (blink data unavailable)",
                                None, "warming_up", "Calibrating (20 s left)", 5.0, 5.0, False, (blink, session))
        self.monitoring(snap)
        panel = w._wellness_panel
        self.assertEqual(panel._rate_value.text(), "\u2014")
        self.assertEqual(panel._rows["blink"].bar.format(), "\u2014")
        self.assertIn("Calibrating", panel._rate_status.text())
        self.assertIn("Session duration only", panel._basis.text())

    def test_grass_follows_live_growth_gradually(self):
        w = self.window
        self.monitoring(snapshot(growth=0.8))
        previous, biggest = w._grass.growth, 0.0
        for _ in range(360):
            w._tick_growth(1 / 30)
            biggest = max(biggest, abs(w._grass.growth - previous))
            previous = w._grass.growth
        self.assertLess(biggest, 0.04)                    # Eases in, never jumps.
        self.assertAlmostEqual(w._grass.growth, 0.8, places=2)
        self.monitoring(snapshot(growth=0.1))
        settle(w, 15)
        self.assertAlmostEqual(w._grass.growth, 0.1, places=2)

    def test_preview_and_overlay_always_show_the_same_growth(self):
        w = self.window
        self.monitoring(snapshot(growth=0.5))
        settle(w, 3)
        w.set_overlay_visible(True)                       # Created mid-way: must start in step.
        self.assertTrue(w._overlay.isVisible())
        self.assertEqual(w._overlay.growth, w._grass.growth)
        for target in (1.0, 0.0, 0.6, 0.0):
            self.monitoring(snapshot(growth=target))
            for _ in range(150):
                w._tick_growth(1 / 30)
                self.assertEqual(w._overlay.growth, w._grass.growth)
        # Hiding and showing the overlay keeps it in step too.
        self.monitoring(snapshot(growth=0.9))
        w.set_overlay_visible(False)
        settle(w, 2)
        w.set_overlay_visible(True)
        self.assertEqual(w._overlay.growth, w._grass.growth)
        settle(w, 2)
        self.assertEqual(w._overlay.growth, w._grass.growth)

    def test_density_and_height_controls_still_drive_both_views(self):
        w = self.window
        w.set_overlay_visible(True)
        w._density_slider.setValue(60)
        w._height_slider.setValue(80)
        self.assertEqual(w._grass._density, 0.6)
        self.assertEqual(w._overlay._density, 0.6)
        self.assertEqual(w._grass._height_scale, 0.8)
        self.assertEqual(w._overlay._height_scale, 0.8)

    def test_demo_mode_is_explicit_and_replaces_the_score_for_the_grass(self):
        w = self.window
        self.monitoring(snapshot(growth=0.1, score=90.0))
        settle(w, 12)
        self.assertAlmostEqual(w._grass.growth, 0.1, places=2)
        w._demo_group.setChecked(True)
        self.assertTrue(w._demo_slider.isEnabled())
        self.assertFalse(w._wellness_panel._demo_banner.isHidden())
        w._demo_slider.setValue(10)
        settle(w, 12)
        self.assertAlmostEqual(w._grass.growth, growth_from_score(10), places=2)
        self.assertIn("Simulated", w._wellness_panel._overall_value.text())
        self.assertIn("10", w._wellness_panel._overall_value.text())
        # Live measurements keep updating while demo mode is on.
        self.assertIn("14.0", w._wellness_panel._rate_value.text())
        # Leaving demo mode returns to the live value.
        w._demo_group.setChecked(False)
        self.assertTrue(w._wellness_panel._demo_banner.isHidden())
        settle(w, 15)
        self.assertAlmostEqual(w._grass.growth, 0.1, places=2)

    def test_demo_mode_works_without_monitoring(self):
        w = self.window
        w._demo_group.setChecked(True)
        w._demo_slider.setValue(0)
        settle(w, 12)
        self.assertAlmostEqual(w._grass.growth, 1.0, places=2)
        self.assertIn("Simulated", w._wellness_panel._overall_value.text())

    def test_stopping_monitoring_clears_the_assessment_and_the_grass_recedes(self):
        w = self.window
        self.monitoring(snapshot(growth=0.9))
        settle(w, 12)
        self.assertGreater(w._grass.growth, 0.8)
        w._on_worker_finished()                           # The worker ended (stop or camera error).
        self.assertIsNone(w._snapshot)
        self.assertIn("Not monitoring", w._wellness_panel._rate_status.text())
        settle(w, 15)
        self.assertAlmostEqual(w._grass.growth, 0.0, places=2)

    def test_late_snapshot_after_stop_is_ignored(self):
        w = self.window
        w._worker = None
        w._on_wellness(snapshot(growth=1.0))
        self.assertIsNone(w._snapshot)
        settle(w, 1)
        self.assertEqual(w._grass.growth, 0.0)

    def test_camera_error_shows_message_and_clears_wellness(self):
        w = self.window
        self.monitoring(snapshot(growth=0.7))
        w._on_status("error", "The camera stopped delivering frames.")
        w._on_worker_finished()
        self.assertIn("Error", w._status_value.text())
        self.assertIn("stopped delivering frames", w._detail.text())
        self.assertIn("No wellness data", w._wellness_panel._basis.text())

    def test_wellness_panel_widgets_do_not_overlap_or_get_clipped(self):
        """Layout check at the preferred window size. Also worth running with QT_QPA_PLATFORM=xcb (real fonts)."""
        from PyQt5.QtWidgets import QLabel, QProgressBar

        w = self.window
        long_blink = Indicator("blink", "Blink behaviour", 0.6, 30.0, "No face (holding last reading)",
                               "17.0 blinks/min", held=True)
        long_session = Indicator("session", "Session duration", 0.4, 40.0, "Getting long", "Uninterrupted: 85 min")
        snap = WellnessSnapshot(0.0, False, 61.0, "Fair", 0.4, "Session duration only (blink data unavailable)",
                                17.0, "normal", "No face (holding last reading)", 5025.0, 5025.0, False,
                                (long_blink, long_session))
        self.monitoring(snap)
        w._demo_group.setChecked(True)          # Also shows the demo banner.
        w.show()
        w.resize(w.sizeHint())  # At its preferred size, nothing may overlap or be clipped.
        wait_for_stable_size(w)
        panel = w._wellness_panel
        widgets = [c for c in panel.findChildren((QLabel, QProgressBar)) if c.isVisible()]
        self.assertGreater(len(widgets), 10)
        problems = []
        for i, a in enumerate(widgets):
            ra = a.geometry().translated(a.parentWidget().mapTo(panel, a.pos()) - a.pos())
            hint = a.sizeHint()
            if isinstance(a, QLabel) and not a.wordWrap() and a.height() < hint.height() - 1:
                problems.append(f"clipped: {a.text()!r} height {a.height()} < {hint.height()}")
            for b in widgets[i + 1:]:
                rb = b.geometry().translated(b.parentWidget().mapTo(panel, b.pos()) - b.pos())
                if ra.intersects(rb):
                    problems.append(f"overlap: {getattr(a, 'text', lambda: 'bar')()!r} / {getattr(b, 'text', lambda: 'bar')()!r}")
        self.assertEqual(problems, [])

    def test_shutdown_is_safe_to_repeat(self):
        w = self.window
        w.set_overlay_visible(True)
        w.shutdown()
        w.shutdown()
        self.assertIsNone(w._overlay)
        self.assertFalse(w._growth_timer.isActive())


if __name__ == "__main__":
    unittest.main()

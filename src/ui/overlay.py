"""Transparent, click-through desktop overlay that shows the animated grass.

The overlay reuses the existing GrassWidget renderer. It only adds window
behaviour: frameless, translucent, always on top, no keyboard focus, and
(optionally) transparent to mouse input. Platform limits are described in
``platform_notes``.
"""

from typing import Optional

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QGuiApplication, QRegion, QScreen

import config
from graphics.grass_widget import GrassWidget

# Extra margin around the computed grass strips so anti-aliased edges are never clipped.
_STRIP_MARGIN_PX = 6


def overlay_supported() -> bool:
    """False on native Wayland, where the overlay would take focus, block clicks and not stay on top."""
    return not QGuiApplication.platformName().startswith("wayland")


def platform_notes() -> str:
    """One-line description of what the overlay can do on the current Qt platform."""
    name = QGuiApplication.platformName()
    if name == "xcb":
        return "Overlay runs through X11/XWayland: transparent, always on top and click-through."
    if name.startswith("wayland"):
        return (
            "The desktop overlay is disabled on native Wayland: it cannot stay on top, ignore "
            "clicks or avoid taking focus there. Start with QT_QPA_PLATFORM=xcb to use it."
        )
    if name in ("offscreen", "minimal"):
        return f"Platform '{name}' has no desktop; the overlay cannot be shown."
    return f"Overlay behaviour is untested on the '{name}' platform."


class OverlayWindow(GrassWidget):
    """A top-level window that draws grass along the bottom and side edges of a screen."""

    def __init__(self) -> None:
        super().__init__(
            None,
            fps=config.OVERLAY_FPS,
            ground_shadow_alpha=0,
            height_fraction=config.OVERLAY_HEIGHT_FRACTION,
            side_extent=config.OVERLAY_SIDE_EXTENT,
            blades_per_100px=config.OVERLAY_BLADES_PER_100PX,
        )
        self.setMinimumSize(0, 0)
        self.set_draw_background(False)
        self.setWindowTitle("TouchGrass overlay")

        flags = (
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.NoDropShadowWindowHint
        )
        # Qt.Tool keeps the overlay out of the taskbar. The bypass option replaces it.
        flags |= Qt.X11BypassWindowManagerHint if config.OVERLAY_BYPASS_WINDOW_MANAGER else Qt.Tool
        if config.OVERLAY_CLICK_THROUGH:
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)

        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_X11DoNotAcceptFocus, True)
        self.setFocusPolicy(Qt.NoFocus)

        self._screen: Optional[QScreen] = None
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._refit)
        app.screenRemoved.connect(self._refit)
        app.primaryScreenChanged.connect(self._refit)
        self._refit()

    # --- Visibility ----------------------------------------------------------
    @property
    def is_overlay_visible(self) -> bool:
        return self.isVisible()

    def show_overlay(self) -> None:
        """Show the overlay without activating it, so it does not take keyboard focus."""
        self._refit()
        if not self.isVisible():
            self.show()
        from system import services
        services().prepare_overlay_window(self)

    def hide_overlay(self) -> None:
        self.hide()

    def set_overlay_visible(self, visible: bool) -> None:
        if visible:
            self.show_overlay()
        else:
            self.hide_overlay()

    # --- Geometry ------------------------------------------------------------
    def _target_rect(self, screen: QScreen) -> QRect:
        if config.OVERLAY_USE_AVAILABLE_GEOMETRY:
            return screen.availableGeometry()
        return screen.geometry()

    def _refit(self, *_args) -> None:
        """Match the primary screen's size, and follow later screen changes."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        if screen is not self._screen:
            if self._screen is not None:
                self._disconnect_screen(self._screen)
            self._screen = screen
            screen.geometryChanged.connect(self._refit)
            screen.availableGeometryChanged.connect(self._refit)
        rect = self._target_rect(screen)
        if self.geometry() != rect:
            self.setGeometry(rect)

    def _disconnect_screen(self, screen: QScreen) -> None:
        try:
            screen.geometryChanged.disconnect(self._refit)
            screen.availableGeometryChanged.disconnect(self._refit)
        except (TypeError, RuntimeError):
            pass  # The screen was already removed.

    # --- Partial repaint -----------------------------------------------------
    def _paint_region(self) -> Optional[QRegion]:
        """Only the strips that can hold grass, so the full screen is not re-uploaded each frame."""
        if not self.isVisible():
            return None
        width, height = self.width(), self.height()
        scene = self.scene
        bottom = int(scene.max_blade_height(height, self._height_scale) * 1.15) + _STRIP_MARGIN_PX
        side = int(scene.side_blade_length(height, self._height_scale) * 1.15) + _STRIP_MARGIN_PX
        # Side grass starts at (1 - extent) of the height and leans up by up to a blade length.
        side_top = max(0, int(height * (1.0 - scene.side_extent)) - side)

        region = QRegion(0, max(0, height - bottom), width, bottom)
        region = region.united(QRegion(0, side_top, side, height - side_top))
        region = region.united(QRegion(max(0, width - side), side_top, side, height - side_top))
        return region

    # --- Shutdown ------------------------------------------------------------
    def shutdown(self) -> None:
        """Stop animating and release the window. Safe to call more than once."""
        app = QGuiApplication.instance()
        if app is not None:
            for signal in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
                try:
                    signal.disconnect(self._refit)
                except (TypeError, RuntimeError):
                    pass
        if self._screen is not None:
            self._disconnect_screen(self._screen)
            self._screen = None
        self.hide()
        self.close()

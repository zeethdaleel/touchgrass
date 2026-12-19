"""Qt widget that animates a GrassScene.

The widget runs its own repaint timer on the GUI thread. It is independent of
the camera worker: it only receives a growth value through ``set_growth``.
"""

import math
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QLinearGradient, QPainter
from PyQt5.QtWidgets import QWidget

import config
from graphics.grass_scene import GrassScene

_MAX_FRAME_DT_S = 0.1  # Avoid a jump after the window was hidden or the app stalled.


def growth_from_wellness(wellness: float) -> float:
    """Placeholder mapping from a simulated wellness value (0 poor .. 100 good) to growth 0..1.

    Better wellness means less grass. This is not a wellness calculation. The
    real evaluator will replace the input in a later milestone.
    """
    return max(0.0, min(1.0, 1.0 - wellness / 100.0))


class GrassWidget(QWidget):
    """Animated grass. Optional keyword overrides fall back to ``config.GRASS_*``.

    ``fps``: repaint rate. ``ground_shadow_alpha``: strength of the soft shadow
    along the bottom edge (0 disables it). ``height_fraction``, ``side_extent``
    and ``blades_per_100px`` are passed to the GrassScene.
    """

    def __init__(
        self,
        parent=None,
        *,
        fps=None,
        ground_shadow_alpha=None,
        height_fraction=None,
        side_extent=None,
        blades_per_100px=None,
    ) -> None:
        super().__init__(parent)
        self.setMinimumSize(240, 200)

        self._scene = GrassScene(height_fraction, side_extent, blades_per_100px)
        self._ground_shadow_alpha = (
            config.GRASS_GROUND_SHADOW_ALPHA if ground_shadow_alpha is None else ground_shadow_alpha
        )
        self._last_paint_region = None
        self._growth_target = 0.0
        self._growth = 0.0
        self._density = config.GRASS_DEFAULT_DENSITY
        self._height_scale = config.GRASS_DEFAULT_HEIGHT_SCALE
        self._draw_background = config.GRASS_DRAW_BACKGROUND
        self._time_s = 0.0
        self._last_tick = time.monotonic()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        fps = config.GRASS_FPS if fps is None else fps
        self._timer.setInterval(max(1, round(1000 / max(fps, 1))))
        self._timer.timeout.connect(self._on_tick)

    # --- Public controls -----------------------------------------------------
    @property
    def growth(self) -> float:
        """Growth level currently displayed (eased toward the target)."""
        return self._growth

    @property
    def growth_target(self) -> float:
        return self._growth_target

    @property
    def scene(self) -> GrassScene:
        return self._scene

    def set_growth(self, value: float) -> None:
        """Set the target growth (0..1). The displayed level eases toward it."""
        self._growth_target = max(0.0, min(1.0, value))

    def set_growth_immediately(self, value: float) -> None:
        self.set_growth(value)
        self._growth = self._growth_target
        self._request_repaint()

    def set_density(self, value: float) -> None:
        self._density = max(0.0, min(config.GRASS_MAX_DENSITY, value))
        self._request_repaint()

    def set_height_scale(self, value: float) -> None:
        self._height_scale = max(0.0, value)
        self._request_repaint()

    def set_draw_background(self, enabled: bool) -> None:
        self._draw_background = enabled
        self._request_repaint()

    def advance(self, dt: float) -> None:
        """Advance animation time and growth easing by ``dt`` seconds, then repaint."""
        dt = max(0.0, dt)
        self._time_s += dt
        tau = config.GRASS_GROWTH_SMOOTHING_S
        if tau <= 0.0:
            self._growth = self._growth_target
        else:
            self._growth += (self._growth_target - self._growth) * (1.0 - math.exp(-dt / tau))
            if abs(self._growth_target - self._growth) < 1e-4:
                self._growth = self._growth_target
        self._request_repaint()

    def _paint_region(self):
        """Area that can contain grass, as a QRegion, or None to repaint the whole widget.

        Subclasses that cover a large area (the desktop overlay) override this so
        only the grass strips are repainted and uploaded each frame.
        """
        return None

    def _request_repaint(self) -> None:
        region = self._paint_region()
        if region is None:
            self.update()
            return
        # Also repaint the previous region so shrinking grass leaves no stale pixels.
        dirty = region if self._last_paint_region is None else region.united(self._last_paint_region)
        self._last_paint_region = region
        self.update(dirty)

    def resizeEvent(self, event) -> None:
        self._last_paint_region = None
        self.update()
        super().resizeEvent(event)

    # --- Timer ---------------------------------------------------------------
    def _on_tick(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last_tick, _MAX_FRAME_DT_S)
        self._last_tick = now
        self.advance(dt)

    def showEvent(self, event) -> None:
        self._last_tick = time.monotonic()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    # --- Painting ------------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        width, height = self.width(), self.height()

        if self._draw_background:
            gradient = QLinearGradient(0, 0, 0, height)
            gradient.setColorAt(0.0, QColor(*config.GRASS_BACKGROUND_TOP))
            gradient.setColorAt(1.0, QColor(*config.GRASS_BACKGROUND_BOTTOM))
            painter.fillRect(self.rect(), gradient)

        shadow_alpha = self._ground_shadow_alpha
        if shadow_alpha > 0:
            band = height * 0.14
            shadow = QLinearGradient(0, height - band, 0, height)
            shadow.setColorAt(0.0, QColor(10, 40, 20, 0))
            shadow.setColorAt(1.0, QColor(10, 40, 20, shadow_alpha))
            painter.fillRect(0, int(height - band), width, int(band) + 1, shadow)

        self._scene.paint(
            painter,
            width,
            height,
            self._time_s,
            self._growth,
            self._density,
            self._height_scale,
        )
        painter.end()

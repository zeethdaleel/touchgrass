"""Procedural grass scene: blade generation and painting.

This module only needs Qt's painting classes. It knows nothing about the
webcam, blink detection or how a wellness value is calculated. It receives a
growth level (0..1) and an animation time and draws blades with ``QPainter``.
"""

import math
import random
from typing import List

from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QBrush, QColor, QLinearGradient, QPainter

import config
from graphics.grass_blade import (
    EDGE_BOTTOM,
    EDGE_LEFT,
    EDGE_RIGHT,
    Blade,
    build_blade_path,
    smoothstep,
)

_TWO_PI = 2.0 * math.pi
_MIN_DRAWN_HEIGHT_PX = 1.5


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


class _Clump:
    """Smooth 1-D noise from two sine waves, used to make natural patches."""

    def __init__(self, rng: random.Random) -> None:
        self._k1 = rng.uniform(7.0, 11.0)
        self._k2 = rng.uniform(19.0, 29.0)
        self._p1 = rng.uniform(0.0, _TWO_PI)
        self._p2 = rng.uniform(0.0, _TWO_PI)

    def __call__(self, position: float) -> float:
        """Return a value in -1..1."""
        return 0.65 * math.sin(position * self._k1 + self._p1) + 0.35 * math.sin(
            position * self._k2 + self._p2
        )


class GrassScene:
    """Generates blades for the bottom and side edges and paints them."""

    def __init__(self) -> None:
        self._blades: List[Blade] = []
        self._size = (0, 0)
        self.last_drawn_count = 0

    @property
    def blade_count(self) -> int:
        """Total blades generated (at maximum density)."""
        return len(self._blades)

    # --- Generation ----------------------------------------------------------
    def resize(self, width: int, height: int) -> None:
        """Regenerate blades if the size changed. Uses a fixed seed so layouts are stable."""
        if (width, height) == self._size:
            return
        self._size = (width, height)
        self._blades = self._generate(width, height)

    def _generate(self, width: int, height: int) -> List[Blade]:
        rng = random.Random(config.GRASS_SEED)
        span = config.GRASS_GROWTH_SPAN
        hue_low, hue_high = config.GRASS_HUE_RANGE
        speed_low, speed_high = config.GRASS_SWAY_SPEED_RANGE
        blades: List[Blade] = []

        for layer, (count_factor, height_factor, width_range, value_range, sat_range) in enumerate(
            config.GRASS_LAYERS
        ):
            for edge in (EDGE_BOTTOM, EDGE_LEFT, EDGE_RIGHT):
                length = width if edge == EDGE_BOTTOM else height
                ratio = 1.0 if edge == EDGE_BOTTOM else config.GRASS_SIDE_BLADE_RATIO
                count = int(
                    round(
                        length / 100.0
                        * config.GRASS_BLADES_PER_100PX
                        * count_factor
                        * config.GRASS_MAX_DENSITY
                        * ratio
                    )
                )
                if count <= 0:
                    continue

                clump = _Clump(rng)
                hue_clump = _Clump(rng)
                for i in range(count):
                    # Stratified jitter: even coverage without a visible grid.
                    u = (i + rng.random()) / count

                    if edge == EDGE_BOTTOM:
                        position = -0.01 + u * 1.02
                        side_t = 0.0
                        threshold = (rng.random() ** 1.3) * (1.0 - span)
                        edge_height = 1.0
                        clump_pos = position
                    else:
                        # Side grass climbs from the bottom corner and thins out upward.
                        side_t = u ** 1.8
                        position = 1.0 - side_t * config.GRASS_SIDE_EXTENT
                        start = config.GRASS_SIDE_START_GROWTH
                        threshold = _clamp(
                            start + side_t * (1.0 - span - start) + rng.uniform(-0.06, 0.06),
                            0.0,
                            1.0 - span,
                        )
                        edge_height = 1.0 - 0.55 * side_t
                        clump_pos = side_t

                    patch = clump(clump_pos)
                    blade_height = (
                        height_factor
                        * edge_height
                        * (0.62 + 0.38 * rng.random())
                        * (0.88 + 0.12 * patch)
                    )

                    hue_t = _clamp(0.5 + 0.35 * hue_clump(clump_pos) + rng.uniform(-0.3, 0.3))
                    hue = hue_low + (hue_high - hue_low) * hue_t
                    saturation = rng.uniform(*sat_range)
                    value = rng.uniform(*value_range)
                    colour_base = QColor.fromHsvF(hue / 360.0, _clamp(saturation + 0.1), value * 0.55)
                    colour_tip = QColor.fromHsvF(
                        _clamp((hue - 8.0) / 360.0), saturation * 0.85, _clamp(value * 1.18)
                    )

                    blades.append(
                        Blade(
                            edge=edge,
                            position=position,
                            layer=layer,
                            height=blade_height,
                            width=rng.uniform(*width_range),
                            lean=_clamp(0.30 * patch + rng.gauss(0.0, 0.17), -0.55, 0.55),
                            bend=rng.uniform(-0.12, 0.12),
                            threshold=threshold,
                            density_rank=rng.random(),
                            sway_phase=rng.uniform(0.0, _TWO_PI),
                            sway_speed=rng.uniform(speed_low, speed_high),
                            sway_amount=rng.uniform(0.7, 1.25),
                            colour_base=colour_base,
                            colour_tip=colour_tip,
                        )
                    )
        return blades

    # --- Painting ------------------------------------------------------------
    def paint(
        self,
        painter: QPainter,
        width: int,
        height: int,
        time_s: float,
        growth: float,
        density: float,
        height_scale: float,
    ) -> None:
        """Draw all visible blades, back layer first.

        ``growth`` is 0..1. ``density`` is a multiplier on blade count. The
        painter must already have anti-aliasing enabled by the caller.
        """
        self.resize(width, height)

        growth = _clamp(growth)
        density_limit = _clamp(density / config.GRASS_MAX_DENSITY)
        max_height = height * config.GRASS_HEIGHT_FRACTION * max(height_scale, 0.0)
        growth_scale = 0.6 + 0.4 * growth
        span = config.GRASS_GROWTH_SPAN
        sway_amplitude = config.GRASS_SWAY_AMPLITUDE
        wave_number = config.GRASS_WAVE_NUMBER
        gust_time = time_s * config.GRASS_GUST_SPEED
        use_gradient = config.GRASS_USE_GRADIENT
        side_ratio = config.GRASS_SIDE_HEIGHT_RATIO

        sin = math.sin
        drawn = 0
        painter.setPen(Qt.NoPen)  # Blades are filled shapes without outlines.

        for blade in self._blades:
            if blade.density_rank >= density_limit:
                continue
            grown = smoothstep((growth - blade.threshold) / span)
            if grown <= 0.0:
                continue

            blade_height = max_height * blade.height * grown * growth_scale
            if blade.edge != EDGE_BOTTOM:
                blade_height *= side_ratio
            if blade_height < _MIN_DRAWN_HEIGHT_PX:
                continue

            position = blade.position
            if blade.edge == EDGE_BOTTOM:
                base_x, base_y = position * width, height + 1.0
                up, right = (0.0, -1.0), (1.0, 0.0)
            elif blade.edge == EDGE_LEFT:
                base_x, base_y = -1.0, position * height
                up, right = (1.0, 0.0), (0.0, 1.0)
            else:
                base_x, base_y = width + 1.0, position * height
                up, right = (-1.0, 0.0), (0.0, -1.0)

            # Primary sway plus a faster harmonic, scaled by a slow travelling gust.
            phase = time_s * blade.sway_speed + blade.sway_phase
            wave = sin(phase + position * wave_number) + 0.35 * sin(phase * 2.1 + blade.sway_phase * 1.3)
            gust = 0.65 + 0.35 * sin(gust_time + position * 3.0)
            sway = blade_height * sway_amplitude * blade.sway_amount * wave * gust

            path = build_blade_path(
                base_x,
                base_y,
                up,
                right,
                blade_height,
                blade.width * (0.55 + 0.45 * grown),
                blade.lean,
                blade.bend,
                sway,
            )

            if use_gradient:
                gradient = QLinearGradient(
                    QPointF(base_x, base_y),
                    QPointF(base_x + up[0] * blade_height, base_y + up[1] * blade_height),
                )
                gradient.setColorAt(0.0, blade.colour_base)
                gradient.setColorAt(1.0, blade.colour_tip)
                painter.fillPath(path, QBrush(gradient))
            else:
                painter.fillPath(path, blade.colour_tip)
            drawn += 1

        self.last_drawn_count = drawn

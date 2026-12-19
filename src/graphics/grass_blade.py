"""A single procedural grass blade: its parameters and Bézier outline.

Blades are described in a local frame: ``a`` runs across the blade and ``b``
runs from the base up to the tip. Each edge of the scene maps that frame onto
the screen with a base point, an "up" vector (into the scene) and a "right"
vector. This lets one routine draw grass growing from the bottom or the sides.
"""

from dataclasses import dataclass

from PyQt5.QtGui import QColor, QPainterPath

EDGE_BOTTOM = 0
EDGE_LEFT = 1
EDGE_RIGHT = 2


@dataclass(frozen=True)
class Blade:
    edge: int
    position: float          # Normalised position along the edge, 0..1.
    layer: int
    height: float            # Relative height, 0..1 of the maximum blade height.
    width: float             # Base width in pixels.
    lean: float              # Tip offset as a fraction of height (sign = direction).
    bend: float              # Adds an S-shaped wobble to the spine.
    threshold: float         # Growth level at which this blade starts to grow.
    density_rank: float      # Visible when rank < density / max density.
    sway_phase: float
    sway_speed: float
    sway_amount: float       # Per-blade multiplier on the global sway amplitude.
    colour_base: QColor
    colour_tip: QColor


def smoothstep(x: float) -> float:
    """Ease 0..1 with zero slope at both ends."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x * x * (3.0 - 2.0 * x)


def build_blade_path(
    base_x: float,
    base_y: float,
    up: tuple,
    right: tuple,
    height: float,
    width: float,
    lean: float,
    bend: float,
    sway: float,
) -> QPainterPath:
    """Return a tapered blade outline made of two cubic Bézier curves.

    ``sway`` is a sideways tip displacement in pixels. It is applied
    progressively along the blade so the base stays rooted while the tip moves.
    """
    ux, uy = up
    rx, ry = right
    half = width * 0.5

    # Spine control points as (sideways offset, distance along the blade).
    # The base section stays close to vertical, then curves toward the lean.
    s1_a = lean * height * 0.12 + bend * height * 0.20 + sway * 0.08
    s1_b = height * 0.38
    s2_a = lean * height * 0.55 - bend * height * 0.08 + sway * 0.45
    s2_b = height * 0.72
    tip_a = lean * height + sway
    tip_b = height

    def pt(a: float, b: float):
        return base_x + rx * a + ux * b, base_y + ry * a + uy * b

    path = QPainterPath()
    path.moveTo(*pt(-half, 0.0))
    # Left side up to the tip, narrowing as it rises.
    path.cubicTo(
        *pt(s1_a - half * 0.85, s1_b),
        *pt(s2_a - half * 0.40, s2_b),
        *pt(tip_a, tip_b),
    )
    # Right side back down to the base.
    path.cubicTo(
        *pt(s2_a + half * 0.40, s2_b),
        *pt(s1_a + half * 0.85, s1_b),
        *pt(half, 0.0),
    )
    path.closeSubpath()
    return path

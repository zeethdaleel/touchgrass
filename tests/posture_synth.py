"""Synthetic pose landmarks for posture tests: build a PoseFrame with known alignment values."""

import math
import random

import helpers  # noqa: F401  (puts src/ on the path)

from posture.features import LEFT_EAR, LEFT_SHOULDER, RIGHT_EAR, RIGHT_SHOULDER, PoseFrame

W, H = 640, 480


def frame(tilt=0.0, head_lateral=0.0, head_height=0.55, mid_x=0.5, mid_y=0.85, width=0.40,
          visibility=0.95, w=W, h=H, mirrored=True, drop=None, **extra_vis):
    """Landmarks whose extracted measures are exactly the given values."""
    shoulder_px = width * w
    cx, cy = mid_x * w, mid_y * h
    vx = math.cos(math.radians(tilt)) * shoulder_px / 2
    vy = math.sin(math.radians(tilt)) * shoulder_px / 2
    left = (cx - vx, cy - vy)
    right = (cx + vx, cy + vy)
    ex, ey = cx + head_lateral * shoulder_px, cy - head_height * shoulder_px
    ear_l, ear_r = (ex - 0.12 * shoulder_px, ey), (ex + 0.12 * shoulder_px, ey)
    if mirrored:                  # MediaPipe's left/right refer to the person, so they swap in a mirror.
        left, right, ear_l, ear_r = right, left, ear_r, ear_l
    vis = {i: visibility for i in (LEFT_EAR, RIGHT_EAR, LEFT_SHOULDER, RIGHT_SHOULDER)}
    for key, value in extra_vis.items():
        vis[int(key.split("_")[1])] = value
    points = {LEFT_SHOULDER: left, RIGHT_SHOULDER: right, LEFT_EAR: ear_l, RIGHT_EAR: ear_r}
    return PoseFrame(w, h, {i: (p[0] / w, p[1] / h, -0.5, vis[i]) for i, p in points.items()})


def jittered(rng: random.Random, amount=1.0, **kwargs):
    """A frame with small natural noise (``amount`` scales it) around the given values."""
    base = dict(tilt=0.0, head_lateral=0.0, head_height=0.55, mid_x=0.5, mid_y=0.85, width=0.40)
    base.update(kwargs)
    return frame(
        tilt=base["tilt"] + rng.gauss(0, 0.6 * amount),
        head_lateral=base["head_lateral"] + rng.gauss(0, 0.01 * amount),
        head_height=base["head_height"] + rng.gauss(0, 0.01 * amount),
        mid_x=base["mid_x"] + rng.gauss(0, 0.004 * amount),
        mid_y=base["mid_y"] + rng.gauss(0, 0.004 * amount),
        width=base["width"] * (1 + rng.gauss(0, 0.008 * amount)),
        visibility=0.95,
    )

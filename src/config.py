"""Central configuration for TouchGrass.

All tunable thresholds and timing constants live here (NFR-022). Values are
heuristic starting points, not clinically validated.
"""

import sys
from pathlib import Path

# --- Paths -----------------------------------------------------------------
def _resource_root() -> Path:
    """The folder holding ``models/``: the project folder, or the bundle's data folder when packaged with
    PyInstaller (the code is then inside the executable and ``sys._MEIPASS`` is the data root)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


PROJECT_ROOT = _resource_root()
FACE_LANDMARKER_MODEL_PATH = PROJECT_ROOT / "models" / "face_landmarker.task"
FACE_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
POSE_LANDMARKER_MODEL_PATH = PROJECT_ROOT / "models" / "pose_landmarker_lite.task"
POSE_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
)

# --- Camera ----------------------------------------------------------------
CAMERA_INDEX = 0            # /dev/video0. Some laptops expose metadata nodes as video1.
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_REQUEST_FPS = 30     # Rate requested from the driver.
PROCESSING_FPS = 30         # Upper limit on frames analysed per second (NFR-009).
CAMERA_OPEN_TIMEOUT_S = 5.0     # Wait for the first valid frame after opening.
CAMERA_MAX_READ_FAILURES = 30   # Consecutive failed reads before reporting an error.

# --- Face landmark detection -------------------------------------------------
FACE_MIN_DETECTION_CONFIDENCE = 0.5
FACE_MIN_PRESENCE_CONFIDENCE = 0.5
FACE_MIN_TRACKING_CONFIDENCE = 0.5

# MediaPipe face mesh indices, ordered p1..p6 for the EAR formula:
# p1/p4 are the horizontal eye corners; p2/p3 the upper lid; p6/p5 the lower lid.
RIGHT_EYE_LANDMARKS = (33, 160, 158, 133, 153, 144)
LEFT_EYE_LANDMARKS = (362, 385, 387, 263, 373, 380)

# --- Blink detection ---------------------------------------------------------
EAR_CLOSE_THRESHOLD = 0.20   # EAR below this: eyes considered closed.
EAR_OPEN_THRESHOLD = 0.23    # EAR above this: eyes considered open again (hysteresis).
BLINK_MIN_DURATION_S = 0.04  # Shorter closures are treated as noise.
BLINK_MAX_DURATION_S = 0.80  # Longer closures are not counted as blinks.

# --- Grass rendering ---------------------------------------------------------
GRASS_FPS = 30                    # Animation repaint rate (NFR-009).
GRASS_SEED = 7                    # Fixed seed keeps the layout stable between runs.
GRASS_DEFAULT_DENSITY = 1.0       # Multiplier on the blade count (0..GRASS_MAX_DENSITY).
GRASS_MAX_DENSITY = 2.0
GRASS_DEFAULT_HEIGHT_SCALE = 1.0  # Multiplier on blade height.
GRASS_GROWTH_SMOOTHING_S = 0.9    # Time constant for easing toward a new growth level.
GRASS_GROWTH_SPAN = 0.35          # How much growth range one blade takes to reach full height.

GRASS_BLADES_PER_100PX = 22       # Bottom-edge blades per 100 px per layer at density 1.0.
GRASS_SIDE_BLADE_RATIO = 0.55     # Side-edge blade count relative to the bottom edge.
GRASS_HEIGHT_FRACTION = 0.38      # Tallest bottom blade as a fraction of widget height.
GRASS_SIDE_HEIGHT_RATIO = 0.55    # Side blades relative to bottom blades.
GRASS_SIDE_EXTENT = 0.75          # How far up the sides grass can climb (fraction of height).
GRASS_SIDE_START_GROWTH = 0.30    # Growth level at which side grass begins to appear.

# Sway: tip displacement as a fraction of blade height, plus its speed range (rad/s).
GRASS_SWAY_AMPLITUDE = 0.075
GRASS_SWAY_SPEED_RANGE = (1.1, 2.1)
GRASS_WAVE_NUMBER = 5.0           # Phase shift across the edge, so wind travels as a wave.
GRASS_GUST_SPEED = 0.45           # Speed of the slow wind-strength variation (rad/s).

# Layers drawn back to front, giving depth.
# (blade count factor, height factor, width px range, colour value range, saturation range)
GRASS_LAYERS = (
    (0.75, 1.00, (2.5, 4.5), (0.30, 0.46), (0.60, 0.80)),
    (1.00, 0.80, (3.5, 6.0), (0.45, 0.66), (0.62, 0.85)),
    (0.65, 0.58, (4.5, 8.0), (0.62, 0.88), (0.60, 0.85)),
)
GRASS_HUE_RANGE = (82, 128)       # Degrees; lower is more yellow-green.
GRASS_USE_GRADIENT = True         # Darker base to lighter tip on each blade.

GRASS_DRAW_BACKGROUND = True      # Turn off for a transparent overlay later.
GRASS_BACKGROUND_TOP = (232, 241, 236)
GRASS_BACKGROUND_BOTTOM = (206, 224, 214)
GRASS_GROUND_SHADOW_ALPHA = 80    # Soft shadow along the bottom edge (0 disables it).

# --- Desktop overlay ---------------------------------------------------------
# The overlay reuses the grass renderer on a transparent, click-through window.
# Its blades are sized for a full screen, so it uses lower values than the preview.
OVERLAY_SHOW_AT_START = False
# On a Wayland session, run Qt through XWayland. Native Wayland (with Qt 5.15) cannot keep the
# overlay on top, click-through or unfocused. Set the QT_QPA_PLATFORM environment variable to override.
PREFER_XWAYLAND = True
OVERLAY_FPS = 30
OVERLAY_HEIGHT_FRACTION = 0.15      # Tallest blade as a fraction of the screen height.
OVERLAY_SIDE_EXTENT = 0.55          # How far up the screen sides the grass can climb.
OVERLAY_BLADES_PER_100PX = 10       # Lower than the preview: fewer, larger-looking blades.
OVERLAY_CLICK_THROUGH = True        # Mouse clicks pass through to windows underneath.
OVERLAY_USE_AVAILABLE_GEOMETRY = True   # Stay inside panels/docks; False covers the full screen.
# Last-resort X11 option: an override-redirect window the window manager cannot restack.
# Only use it if the normal always-on-top hint does not work on your desktop.
OVERLAY_BYPASS_WINDOW_MANAGER = False

# --- Wellness monitoring -----------------------------------------------------
# Heuristic, approximate settings. They are not clinically validated.
WELLNESS_UPDATE_HZ = 4            # How often the worker sends a wellness snapshot to the UI.

# Blink rate (blinks per minute), measured only while a face is tracked.
BLINK_RATE_WINDOW_S = 60.0        # Rolling window for the rate.
BLINK_RATE_MIN_OBSERVED_S = 30.0  # Tracked time needed before a rate is reported.
BLINK_TRACKING_GRACE_S = 3.0      # Ignore this long after a face is found (unstable landmarks).
BLINK_MAX_FRAME_GAP_S = 1.0       # A longer gap between frames counts as at most this much.
BLINK_RESET_ABSENCE_S = 30.0      # Face missing this long: discard the window and start again.
BLINK_RATE_SMOOTHING_S = 8.0      # Time constant of the rate smoothing.
BLINK_HOLD_S = 10.0               # After the face is lost, keep the last blink score this long.

# Rate thresholds (blinks/min) and the sustained-low detector (with hysteresis).
BLINK_RATE_GOOD = 15.0            # At or above: blink score 100.
BLINK_RATE_POOR = 5.0             # At or below: blink score 0 (linear in between).
BLINK_LOW_THRESHOLD = 9.0         # Below this the rate counts as low.
BLINK_LOW_RECOVER_THRESHOLD = 11.0  # Must reach this to leave "sustained low".
BLINK_LOW_SUSTAIN_S = 30.0        # Low for this long (tracked time) = sustained low.
BLINK_LOW_RECOVER_S = 15.0        # At/above the recover threshold this long = recovered.
BLINK_SUSTAINED_LOW_SCORE_CAP = 35.0  # Blink score cannot exceed this during sustained low.

# Monitoring session (this TouchGrass session only, not system-wide screen time).
SESSION_FULL_SCORE_MIN = 20.0     # Uninterrupted minutes up to here: session score 100.
SESSION_ZERO_SCORE_MIN = 90.0     # Uninterrupted minutes from here: session score 0.
SESSION_BREAK_ABSENCE_S = 120.0   # Face absent this long counts as a break (resets the timer).

# Overall score: weighted mean of the indicators that are available. Unavailable indicators
# (posture before calibration, for example) are left out and the rest renormalised, so without
# posture blink and session keep their 60:40 ratio.
WELLNESS_WEIGHT_BLINK = 0.48
WELLNESS_WEIGHT_SESSION = 0.32
WELLNESS_WEIGHT_POSTURE = 0.20
WELLNESS_FALL_TAU_S = 15.0        # Score falls toward a worse value with this time constant.
WELLNESS_RISE_TAU_S = 30.0        # Score recovers more slowly.
WELLNESS_MAX_STEP_S = 2.0         # Longest time step used when smoothing (guards against stalls).
WELLNESS_LABEL_GOOD = 70.0        # Overall score at or above: "Good".
WELLNESS_LABEL_FAIR = 40.0        # At or above: "Fair"; below: "Low".

# Grass growth from the overall score: none at/above NONE_ABOVE, full at/below FULL_BELOW.
WELLNESS_GRASS_NONE_ABOVE = 85.0
WELLNESS_GRASS_FULL_BELOW = 25.0

# Demo mode only: starting value of the simulated wellness slider.
WELLNESS_DEMO_DEFAULT = 50

# --- Posture (approximate alignment, not a medical or spinal measurement) -----
# MediaPipe Pose Landmarker (lite) runs on the frames the camera worker already captures, on its
# own thread and at a lower rate than blink detection.
POSTURE_ENABLED = True
POSE_FPS = 5.0                       # Pose inferences per second.
POSE_MIN_DETECTION_CONFIDENCE = 0.5
POSE_MIN_PRESENCE_CONFIDENCE = 0.5
POSE_MIN_TRACKING_CONFIDENCE = 0.5

# A frame is usable only if both shoulders and both ears are visible enough and inside the frame.
POSTURE_MIN_VISIBILITY = 0.6
POSTURE_MAX_SHOULDER_Y = 1.05        # Shoulders may sit at the bottom edge, but not well below it.
POSTURE_MIN_SHOULDER_WIDTH = 0.12    # Shoulder width as a fraction of the frame width.

# Tolerance per measure: one "tolerance unit" of difference from your baseline.
POSTURE_TOLERANCE = {
    "shoulder_tilt": 6.0,            # degrees
    "head_lateral": 0.12,            # head offset sideways, in shoulder widths
    "head_height": 0.12,             # head height above the shoulders, in shoulder widths
    "torso_lateral": 0.25,           # shoulder midpoint shift sideways, in baseline shoulder widths
    "torso_drop": 0.20,              # shoulder midpoint shift up or down, in baseline shoulder widths
    "torso_scale": 0.15,             # shoulder width change: leaning towards or away from the screen
}

POSTURE_WINDOW_S = 4.0               # Rolling window: the median of each measure over this time.
POSTURE_DEVIATION_THRESHOLD = 1.0    # Above this (in tolerance units) you are out of alignment.
POSTURE_RECOVER_THRESHOLD = 0.8      # Below this you are back in alignment (hysteresis).
POSTURE_DEVIATION_POOR = 2.5         # At this deviation the posture score reaches 0.
POSTURE_SUSTAIN_S = 30.0             # Out of alignment this long counts as a sustained deviation.
POSTURE_RECOVER_S = 20.0             # Back in alignment this long clears the penalty completely.
POSTURE_HOLD_S = 5.0                 # Keep the last reading this long after landmarks are lost.
POSTURE_RESET_S = 60.0               # After this long without landmarks, start the window afresh.
POSTURE_MISSING_HOLD_S = 60.0        # While posture is missing this long, the overall score cannot rise.

# Personal calibration.
POSTURE_CALIBRATION_S = 6.0          # Capture time.
POSTURE_CALIBRATION_MIN_FRAMES = 15  # Usable frames needed.
POSTURE_CALIBRATION_MIN_VALID = 0.6  # Share of the expected frames that must be usable.
POSTURE_CALIBRATION_MAX_SPREAD = 0.5  # Allowed movement: robust spread per measure, in tolerance units.

# --- Posture correction alerts -----------------------------------------------
# A full-screen reminder when posture stays well away from your calibrated baseline. Deviation is
# measured in tolerance units (1.0 = the edge of your calibrated tolerance) after the tracker's
# rolling median, so single frames and quick movements never count. The user can change the first
# six in Settings, and the choice is saved.
POSTURE_ALERT_ENABLED = True
POSTURE_ALERT_THRESHOLD = 1.5        # Smoothed deviation that starts the sustain timer (above the 1.0 "shifted" level).
POSTURE_ALERT_SUSTAIN_S = 6.0        # The deviation must last this long before the alert (5-8 s is typical).
POSTURE_ALERT_RECOVER_S = 4.0        # Back near your baseline this long before the alert closes itself (3-5 s).
POSTURE_ALERT_COOLDOWN_MIN = 5.0     # After an alert closes, no new alert for this long.
POSTURE_ALERT_SNOOZE_MIN = 10.0      # "Snooze" silences alerts for this long.
# Limits applied to saved or entered settings.
POSTURE_ALERT_THRESHOLD_RANGE = (1.1, 4.0)
POSTURE_ALERT_SUSTAIN_RANGE_S = (3.0, 60.0)
POSTURE_ALERT_RECOVER_RANGE_S = (2.0, 30.0)
POSTURE_ALERT_COOLDOWN_RANGE_MIN = (0.5, 120.0)
POSTURE_ALERT_SNOOZE_RANGE_MIN = (1.0, 120.0)
POSTURE_ALERT_TICK_MS = 250          # How often the alert logic runs between posture updates.
POSTURE_ALERT_STALE_S = 3.0          # Posture data older than this is treated as unavailable (camera lost).
POSTURE_ALERT_DIM_ALPHA = 150        # Darkness of the dimmed desktop, 0 (clear) to 255 (black).
POSTURE_ALERT_RAISE_MS = 150         # Wait for the window manager to map the alert before raising it.

# --- Break reminders ---------------------------------------------------------
# Defaults for the break settings. The user can change the first four in Settings, and the
# choice is saved. Intervals are minutes of work in this monitoring session.
BREAK_REMINDERS_ENABLED = True
BREAK_INTERVAL_MIN = 30.0         # Work time before a reminder (a 20-20-20 style preset is 20).
BREAK_DURATION_MIN = 5.0          # Length of a break after the user presses Start Break.
BREAK_SNOOZE_MIN = 5.0            # "Remind Me Later" waits this long before reminding again.

# Limits applied to saved or entered settings.
BREAK_INTERVAL_RANGE_MIN = (1.0, 240.0)
BREAK_DURATION_RANGE_MIN = (0.25, 60.0)
BREAK_SNOOZE_RANGE_MIN = (1.0, 60.0)

BREAK_TICK_MS = 200               # How often break timers and the countdown are checked.
BREAK_COMPLETION_AUTOHIDE_S = 20.0    # The completion message hides itself after this many real seconds.
BREAK_WINDOW_MARGIN_PX = 24       # Gap between the reminder window and the screen corner.
# Demo mode runs reminder, snooze and break timers this many times faster (simulated time).
BREAK_DEMO_TIME_SCALE = 60.0

# --- Interface ---------------------------------------------------------------
WINDOW_TITLE = "TouchGrass"
DRAW_EYE_LANDMARKS = True
MIRROR_PREVIEW = True        # Mirror the preview like a normal webcam view.
EYE_LANDMARK_COLOUR_BGR = (80, 220, 100)

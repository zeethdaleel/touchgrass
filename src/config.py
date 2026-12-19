"""Central configuration for TouchGrass.

All tunable thresholds and timing constants live here (NFR-022). Values are
heuristic starting points, not clinically validated.
"""

from pathlib import Path

# --- Paths -----------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FACE_LANDMARKER_MODEL_PATH = PROJECT_ROOT / "models" / "face_landmarker.task"
FACE_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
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

# Placeholder simulated wellness value used by the demo slider until the evaluator exists.
GRASS_DEMO_WELLNESS = 50          # 0 (poor) .. 100 (good).

# --- Interface ---------------------------------------------------------------
WINDOW_TITLE = "TouchGrass"
DRAW_EYE_LANDMARKS = True
MIRROR_PREVIEW = True        # Mirror the preview like a normal webcam view.
EYE_LANDMARK_COLOUR_BGR = (80, 220, 100)

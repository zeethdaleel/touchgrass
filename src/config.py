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

# --- Interface ---------------------------------------------------------------
WINDOW_TITLE = "TouchGrass"
DRAW_EYE_LANDMARKS = True
MIRROR_PREVIEW = True        # Mirror the preview like a normal webcam view.
EYE_LANDMARK_COLOUR_BGR = (80, 220, 100)

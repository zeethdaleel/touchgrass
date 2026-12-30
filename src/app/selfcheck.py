"""``TouchGrass --self-check``: verify an installation without a camera or a display.

Used by the packaging pipeline on the built app (and from the mounted DMG), and useful to anyone
whose install looks broken. It checks that the bundled resources exist, that the native libraries
import, that both MediaPipe models load and can process a frame, and that Qt can start. It never
opens the camera. Exit code 0 means everything passed.
"""
import platform
import sys
from typing import Callable, List, Tuple

Check = Tuple[str, Callable[[], str]]


def _models() -> str:
    import config
    found = []
    for path in (config.FACE_LANDMARKER_MODEL_PATH, config.POSE_LANDMARKER_MODEL_PATH):
        if not path.is_file() or path.stat().st_size < 100_000:
            raise FileNotFoundError(f"missing or empty model: {path}")
        found.append(f"{path.name} ({path.stat().st_size // 1024} KiB)")
    return ", ".join(found)


def _imports() -> str:
    import cv2
    import mediapipe
    import numpy
    from PyQt5.QtCore import QT_VERSION_STR
    return f"numpy {numpy.__version__}, opencv {cv2.__version__}, mediapipe {mediapipe.__version__}, Qt {QT_VERSION_STR}"


def _detectors() -> str:
    """Load both models and run one blank frame through each (no face or body is expected in it)."""
    import numpy as np
    import config
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    frame = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((480, 640, 3), dtype=np.uint8))
    with vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(config.FACE_LANDMARKER_MODEL_PATH)),
            running_mode=vision.RunningMode.IMAGE)) as face:
        face.detect(frame)
    with vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(config.POSE_LANDMARKER_MODEL_PATH)),
            running_mode=vision.RunningMode.IMAGE)) as pose:
        pose.detect(frame)
    return "face and pose landmarkers processed a frame"


def _application_modules() -> str:
    import importlib
    names = ("app.application", "camera.camera_worker", "camera.pose", "wellness.monitor", "posture.tracker",
             "ui.main_window", "ui.glass.window", "graphics.grass_widget", "system")
    for name in names:
        importlib.import_module(name)
    return f"{len(names)} application modules import"


def _qt() -> str:
    """Create a window with the platform Qt picked (the offscreen platform when there is no display)."""
    from PyQt5.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    label = QLabel("TouchGrass")
    label.grab()
    return f"Qt platform '{app.platformName()}' draws widgets"


def _windows() -> str:
    """Open both TouchGrass main windows for real, let them draw, and close them. The camera is not started.

    A crash here would also crash the app at start-up (PyQt5 5.15.13 does on X11), so it must be caught by
    the build, not by the first user. Settings go to a temporary file, never the user's."""
    import tempfile
    from PyQt5.QtCore import QEventLoop, QSettings, QTimer
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    shown = []
    with tempfile.TemporaryDirectory() as folder:
        settings = QSettings(f"{folder}/selfcheck.ini", QSettings.IniFormat)
        from ui.main_window import MainWindow
        from ui.glass.window import GlassWindow
        for cls in (MainWindow, GlassWindow):
            window = cls(settings=settings)
            window.show()
            loop = QEventLoop()
            QTimer.singleShot(400, loop.quit)
            loop.exec_()
            if not window.isVisible():
                raise RuntimeError(f"{cls.__name__} did not become visible")
            window.grab()
            shown.append(f"{cls.__name__} {window.width()}x{window.height()}")
            window.shutdown()
            window.close()
            window.deleteLater()
        app.processEvents()
    return f"opened and closed on '{app.platformName()}': " + ", ".join(shown)


CHECKS: List[Check] = [
    ("Resources", _models),
    ("Libraries", _imports),
    ("Detectors", _detectors),
    ("Qt", _qt),
    ("Application", _application_modules),
    ("Windows", _windows),
]


def run(out=sys.stdout) -> int:
    from version import __version__
    print(f"TouchGrass {__version__} self-check on {platform.system()} {platform.machine()}, "
          f"Python {platform.python_version()}, frozen={bool(getattr(sys, 'frozen', False))}", file=out, flush=True)
    failures = 0
    for name, check in CHECKS:
        print(f"  ..    {name}", file=out, flush=True)   # So a crash (which skips Python) shows the step it was in.
        try:
            print(f"  ok    {name}: {check()}", file=out, flush=True)
        except Exception as error:      # Report every failure, not just the first.
            failures += 1
            print(f"  FAIL  {name}: {type(error).__name__}: {error}", file=out, flush=True)
    print("Self-check passed." if not failures else f"Self-check failed ({failures}).", file=out)
    return 1 if failures else 0

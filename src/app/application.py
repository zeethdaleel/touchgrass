"""Application start-up: dependency checks, Qt application and main window."""

import importlib
import signal
import sys
from typing import List, Tuple

# (import name, pip package name)
_REQUIRED_MODULES: List[Tuple[str, str]] = [
    ("numpy", "numpy"),
    ("cv2", "opencv-python"),
    ("mediapipe", "mediapipe"),
]

_INSTALL_HINT = "Install the dependencies with: pip install -r requirements.txt"


def _missing_modules() -> List[str]:
    missing = []
    for module, package in _REQUIRED_MODULES:
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(package)
    return missing


def run() -> int:
    """Start TouchGrass. Returns a process exit code."""
    try:
        from PyQt5.QtCore import QTimer
        from PyQt5.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print(f"TouchGrass needs PyQt5, which is not installed.\n{_INSTALL_HINT}", file=sys.stderr)
        return 1

    # Import Qt first, then cv2: OpenCV wheels can set Qt plugin paths that clash with PyQt5.
    app = QApplication(sys.argv)

    missing = _missing_modules()
    if missing:
        message = f"Missing required packages: {', '.join(missing)}.\n{_INSTALL_HINT}"
        print(message, file=sys.stderr)
        QMessageBox.critical(None, "TouchGrass", message)
        return 1

    from ui.main_window import MainWindow

    window = MainWindow()
    window.show()

    # Release the camera even if the process is stopped from the terminal.
    app.aboutToQuit.connect(window.stop_monitoring)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    # Let Python process signals while the Qt event loop runs.
    keepalive = QTimer()
    keepalive.start(250)
    keepalive.timeout.connect(lambda: None)

    return app.exec_()

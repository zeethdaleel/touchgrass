"""Application start-up: dependency checks, Qt application and main window."""

import importlib
import os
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


def create_window(ui: str):
    """The main window for ``ui``: "glass" (default) or "classic"."""
    if ui == "classic":
        from ui.main_window import MainWindow
        return MainWindow()
    from ui.glass.window import GlassWindow
    return GlassWindow()


def _first_launch(window) -> None:
    """Show the welcome and camera-permission screen once. Closing it with Not now also counts as seen."""
    from PyQt5.QtCore import QTimer
    from ui.glass.onboarding import OnboardingDialog
    if str(window._settings.value("onboarding/done", "false")).lower() == "true":
        return

    def show() -> None:
        dialog = OnboardingDialog(window)
        accepted = dialog.exec_() == OnboardingDialog.Accepted
        window._settings.setValue("onboarding/done", True)
        if accepted:
            window.start_monitoring()

    QTimer.singleShot(300, show)


def default_ui() -> str:
    """The Liquid Glass interface on every system. ``--ui classic`` still opens the original window,
    which the glass window is built on, as a fallback for developers."""
    return "glass"


def run(show_overlay: bool = False, ui: str = "glass") -> int:
    """Start TouchGrass. Returns a process exit code.

    ``show_overlay`` shows the desktop grass overlay at start-up. ``ui`` is "glass" (the Liquid Glass
    interface) or "classic" (the original window).
    """
    try:
        from PyQt5.QtCore import QTimer
        from PyQt5.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print(f"TouchGrass needs PyQt5, which is not installed.\n{_INSTALL_HINT}", file=sys.stderr)
        return 1

    import config

    # The desktop overlay needs X11 window hints, so use XWayland on a Wayland session.
    if (
        config.PREFER_XWAYLAND
        and sys.platform.startswith("linux")
        and os.environ.get("XDG_SESSION_TYPE") == "wayland"
        and os.environ.get("DISPLAY")
        and "QT_QPA_PLATFORM" not in os.environ
    ):
        os.environ["QT_QPA_PLATFORM"] = "xcb"

    # Import Qt first, then cv2: OpenCV wheels can set Qt plugin paths that clash with PyQt5.
    app = QApplication(sys.argv)
    # Names used by QSettings, which stores the break preferences in the user's config folder.
    app.setOrganizationName("TouchGrass")
    app.setApplicationName("TouchGrass")

    missing = _missing_modules()
    if missing:
        message = f"Missing required packages: {', '.join(missing)}.\n{_INSTALL_HINT}"
        print(message, file=sys.stderr)
        QMessageBox.critical(None, "TouchGrass", message)
        return 1

    from ui.overlay import overlay_supported, platform_notes
    window = create_window(ui)
    window.show()
    if ui != "classic":
        window.install_menu_bar()
        _first_launch(window)
    if show_overlay or config.OVERLAY_SHOW_AT_START:
        if overlay_supported():
            window.set_overlay_visible(True)
        else:
            print(platform_notes(), file=sys.stderr)

    # Release the camera and close the overlay even if the process is stopped from the terminal.
    app.aboutToQuit.connect(window.shutdown)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    # Let Python process signals while the Qt event loop runs.
    keepalive = QTimer()
    keepalive.start(250)
    keepalive.timeout.connect(lambda: None)

    return app.exec_()

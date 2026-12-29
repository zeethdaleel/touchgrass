"""First launch: what TouchGrass does, the privacy promise, and the camera permission step."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from system import CameraPermission, services
from ui.glass import theme
from ui.glass.widgets import Card, Logo, button, card_layout, label


class OnboardingDialog(QDialog):
    """``result_ready`` carries the permission outcome back to the Qt thread (macOS answers on another thread)."""

    permission_answered = pyqtSignal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to TouchGrass")
        self.setModal(True)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self); lay.setContentsMargins(26, 24, 26, 22); lay.setSpacing(10)
        lay.addWidget(Logo(60), 0, Qt.AlignLeft)
        headline = label("A healthier relationship with your screen.", **{"h2": True})
        headline.setStyleSheet("font-size: 21px; font-weight: 600;")
        lay.addWidget(headline)
        lay.addWidget(label("Notice your blink habits, reset your posture, and make time for short screen breaks.", muted=True))
        privacy = Card(); pl = card_layout(privacy, (14, 12, 14, 12), 2)
        pl.addWidget(label("Camera frames are processed on this computer. Nothing is recorded, saved or sent anywhere.", muted=False))
        lay.addWidget(privacy)
        self.state_label = label("", muted=True); lay.addWidget(self.state_label)
        self.allow_button = button("Allow camera access"); self.allow_button.clicked.connect(self._ask)
        self.settings_button = button("Open System Settings"); self.settings_button.clicked.connect(lambda: services().open_camera_privacy_settings())
        self.start_button = button("Get Started", primary=True); self.start_button.clicked.connect(self.accept)
        self.skip_button = button("Not now", link=True); self.skip_button.clicked.connect(self.reject)
        row = QHBoxLayout(); row.addWidget(self.allow_button); row.addWidget(self.settings_button); row.addStretch(1); lay.addLayout(row)
        row = QHBoxLayout(); row.addWidget(self.skip_button); row.addStretch(1); row.addWidget(self.start_button); lay.addLayout(row)
        self.permission_answered.connect(lambda _ok: self.refresh())
        self.refresh()

    def refresh(self) -> None:
        state = services().camera_permission()
        mac = services().is_macos
        texts = {
            CameraPermission.GRANTED: "Camera access is allowed.",
            CameraPermission.NOT_DETERMINED: "TouchGrass needs your permission to use the camera. macOS will ask once.",
            CameraPermission.DENIED: "Camera access is turned off for TouchGrass. " + services().permission_help(state),
            CameraPermission.RESTRICTED: services().permission_help(state),
            CameraPermission.UNKNOWN: "Your system may ask for camera access when monitoring starts.",
        }
        self.state_label.setText(texts[state])
        self.allow_button.setVisible(state == CameraPermission.NOT_DETERMINED)
        self.settings_button.setVisible(mac and state in (CameraPermission.DENIED, CameraPermission.RESTRICTED))
        self.start_button.setEnabled(state in (CameraPermission.GRANTED, CameraPermission.UNKNOWN))
        self.start_button.setToolTip("" if self.start_button.isEnabled() else "Allow camera access first.")

    def _ask(self) -> None:
        services().request_camera_permission(lambda ok: self.permission_answered.emit(bool(ok)))

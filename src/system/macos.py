"""macOS services. NOT VALIDATED ON A MAC: written against the AppKit and AVFoundation documentation
and exercised only through fake objects in the tests. Everything is optional: if PyObjC is not
installed, or a call fails, the generic behaviour is used instead and nothing here can crash the app.

Native features used (all through PyObjC, which is not a hard dependency):
  * AVCaptureDevice authorisation for the camera;
  * NSVisualEffectView behind the main window, which gives real system vibrancy and blur;
  * a transparent full-size title bar, so the content runs under the window buttons;
  * the desktop overlay's window level, click-through and Spaces behaviour.
"""
import logging
import subprocess

from system.base import CameraPermission, GenericServices

log = logging.getLogger(__name__)
_PRIVACY_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera"
# NSWindowCollectionBehavior: canJoinAllSpaces | stationary | ignoresCycle | fullScreenAuxiliary.
_OVERLAY_BEHAVIOR = (1 << 0) | (1 << 4) | (1 << 6) | (1 << 8)
# AVAuthorizationStatus values.
_AV_STATUS = {
    0: CameraPermission.NOT_DETERMINED,
    1: CameraPermission.RESTRICTED,
    2: CameraPermission.DENIED,
    3: CameraPermission.GRANTED,
}
_STATUS_LEVEL = 25          # NSStatusWindowLevel: above normal windows and the menu-bar-less desktop.
_FLOATING_LEVEL = 3         # NSFloatingWindowLevel.


def _nswindow(widget):
    """The NSWindow behind a Qt widget, or None when that cannot be done safely.

    Turning a raw pointer into an Objective-C object is only safe when the pointer really is an NSView.
    That holds only on Qt's native "cocoa" platform, for a widget whose native window already exists.
    On any other platform (the offscreen one used for tests and the self-check) ``winId()`` is not an
    NSView, and wrapping it crashes the whole process, which no exception handler can catch.
    """
    if not native_cocoa():
        return None
    try:
        from PyQt5.QtCore import Qt
        if not widget.testAttribute(Qt.WA_WState_Created):
            return None                      # No native window yet: winId() would create one too early.
        handle = int(widget.winId())
        if handle == 0:
            return None
        import objc
        view = objc.objc_object(c_void_p=handle)
        window = view.window() if hasattr(view, "window") else None
        return window
    except Exception as error:  # Missing PyObjC or an unexpected Qt handle.
        log.debug("No NSWindow for %r: %s", widget, error)
        return None


def native_cocoa() -> bool:
    """True only when Qt is drawing real macOS windows."""
    try:
        from PyQt5.QtGui import QGuiApplication
        return QGuiApplication.instance() is not None and QGuiApplication.platformName() == "cocoa"
    except Exception:
        return False


class MacServices(GenericServices):
    name = "macos"
    is_macos = True
    supports_window_blur = True
    titlebar_inset_px = 28
    has_menu_bar_extra = True

    def __init__(self) -> None:
        self._effect_views = {}

    # --- Camera permission ---------------------------------------------------
    def camera_permission(self) -> str:
        try:
            from AVFoundation import AVCaptureDevice, AVMediaTypeVideo
            status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeVideo)
            return _AV_STATUS.get(int(status), CameraPermission.UNKNOWN)
        except Exception as error:
            log.debug("Camera permission unavailable: %s", error)
            return CameraPermission.UNKNOWN

    def request_camera_permission(self, callback) -> None:
        """Shows the system prompt. The completion handler runs on an arbitrary thread, so callers must
        hand the result to the Qt thread (the onboarding window does, through a queued signal)."""
        try:
            from AVFoundation import AVCaptureDevice, AVMediaTypeVideo
            AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeVideo, lambda ok: callback(bool(ok)))
        except Exception as error:
            log.debug("Camera permission request failed: %s", error)
            callback(self.camera_permission() != CameraPermission.DENIED)

    def open_camera_privacy_settings(self) -> bool:
        try:
            subprocess.Popen(["open", _PRIVACY_URL])
            return True
        except OSError:
            return False

    def permission_help(self, state: str) -> str:
        if state == CameraPermission.DENIED:
            return "Open System Settings > Privacy & Security > Camera, turn TouchGrass on, then restart monitoring."
        if state == CameraPermission.RESTRICTED:
            return "Camera access is restricted on this Mac (for example by Screen Time or a device policy)."
        return ""

    # --- Windows -------------------------------------------------------------
    def prepare_main_window(self, window) -> None:
        ns = _nswindow(window)
        if ns is None:
            return
        try:
            from AppKit import (NSVisualEffectBlendingModeBehindWindow, NSVisualEffectStateActive,
                                NSVisualEffectView, NSWindowBelow)
            ns.setTitlebarAppearsTransparent_(True)
            ns.setStyleMask_(ns.styleMask() | (1 << 15))     # NSWindowStyleMaskFullSizeContentView
            ns.setOpaque_(False)
            content = ns.contentView()
            effect = NSVisualEffectView.alloc().initWithFrame_(content.bounds())
            effect.setAutoresizingMask_(2 | 16)               # Width and height sizable.
            effect.setMaterial_(13)                           # NSVisualEffectMaterialHUDWindow (dark glass).
            effect.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
            effect.setState_(NSVisualEffectStateActive)
            content.superview().addSubview_positioned_relativeTo_(effect, NSWindowBelow, content)
            self._effect_views[id(window)] = effect
        except Exception as error:
            log.warning("Could not enable macOS vibrancy: %s", error)

    def prepare_overlay_window(self, window) -> None:
        ns = _nswindow(window)
        if ns is None:
            return
        try:
            ns.setLevel_(_STATUS_LEVEL)
            ns.setIgnoresMouseEvents_(True)          # Click-through.
            ns.setCollectionBehavior_(_OVERLAY_BEHAVIOR)   # Every Space, also over full-screen apps.
            ns.setHasShadow_(False)
        except Exception as error:
            log.warning("Could not configure the overlay window: %s", error)

    def prepare_reminder_window(self, window) -> None:
        ns = _nswindow(window)
        if ns is None:
            return
        try:
            ns.setLevel_(_FLOATING_LEVEL)
            ns.setCollectionBehavior_((1 << 0) | (1 << 8))    # Follow you across Spaces.
            ns.setHidesOnDeactivate_(False)
        except Exception as error:
            log.warning("Could not configure the reminder window: %s", error)

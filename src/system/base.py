"""Platform services with the behaviour every platform shares (this is what Linux uses)."""


class CameraPermission:
    GRANTED = "granted"
    DENIED = "denied"
    NOT_DETERMINED = "not_determined"    # macOS has not asked yet.
    RESTRICTED = "restricted"            # Blocked by the system (for example parental controls).
    UNKNOWN = "unknown"                  # The platform has no permission API: just try the camera.


class GenericServices:
    name = "generic"
    is_macos = False
    # A window with a transparent background can show the desktop through it. Without a native
    # blur behind it that is only a see-through tint, so it is off unless the platform provides blur.
    supports_window_blur = False
    titlebar_inset_px = 0           # Space to keep clear for native window buttons drawn over the content.
    has_menu_bar_extra = False      # Whether the system tray icon is a real menu-bar item.

    # --- Camera permission ---------------------------------------------------
    def camera_permission(self) -> str:
        return CameraPermission.UNKNOWN

    def request_camera_permission(self, callback) -> None:
        """Ask for access and call ``callback(granted: bool)``. Platforms without a prompt answer at once."""
        callback(True)

    def open_camera_privacy_settings(self) -> bool:
        return False

    # --- Windows ---------------------------------------------------------------
    def prepare_main_window(self, window) -> None:
        """Called once after the main window exists. Native effects (vibrancy, titlebar) go here."""

    def prepare_overlay_window(self, window) -> None:
        """Called each time the grass overlay is shown. macOS sets its window level and Spaces here."""

    def prepare_reminder_window(self, window) -> None:
        """Called each time a reminder or alert window is shown."""

    def permission_help(self, state: str) -> str:
        return ""

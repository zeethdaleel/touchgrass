"""Platform services. Core code asks this module, never `sys.platform`, for platform behaviour.

``services()`` returns the adapter for the running system: ``MacServices`` on macOS and
``GenericServices`` everywhere else (Linux keeps its existing behaviour). The macOS adapter uses
PyObjC when it is installed and degrades to the generic behaviour when it is not.
"""
import sys
from typing import Optional

from system.base import CameraPermission, GenericServices

_services: Optional[GenericServices] = None


def services() -> GenericServices:
    global _services
    if _services is None:
        if sys.platform == "darwin":
            from system.macos import MacServices
            _services = MacServices()
        else:
            _services = GenericServices()
    return _services


def set_services(value: Optional[GenericServices]) -> None:
    """Tests replace the adapter (and pass None to restore the default)."""
    global _services
    _services = value


__all__ = ["CameraPermission", "GenericServices", "services", "set_services"]

"""'Open at login' through macOS's own Login Items (SMAppService, macOS 13+).

Only works when running as BeneScreen.app; from a plain Python script there is no
app bundle to register.
"""
from __future__ import annotations

import sys

STATUS_ENABLED = 1
STATUS_REQUIRES_APPROVAL = 2


def _service():
    if not getattr(sys, "frozen", False):
        return None
    try:
        from ServiceManagement import SMAppService
    except ImportError:
        return None
    return SMAppService.mainAppService()


def is_supported() -> bool:
    return _service() is not None


def is_enabled() -> bool:
    service = _service()
    return service is not None and service.status() in (STATUS_ENABLED, STATUS_REQUIRES_APPROVAL)


def set_enabled(enabled: bool) -> tuple[bool, str]:
    """Returns (success, message for the user, empty when there is nothing to say)."""
    service = _service()
    if service is None:
        return False, "This setting only works in BeneScreen.app."
    if enabled:
        ok, error = service.registerAndReturnError_(None)
    else:
        ok, error = service.unregisterAndReturnError_(None)
    if not ok:
        return False, str(error.localizedDescription()) if error is not None else "Unknown error."
    if enabled and service.status() == STATUS_REQUIRES_APPROVAL:
        from ServiceManagement import SMAppService

        SMAppService.openSystemSettingsLoginItems()
        return True, "Allow BeneScreen in Login Items."
    return True, ""

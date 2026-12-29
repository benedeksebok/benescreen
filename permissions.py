"""The Screen Recording permission: the only one the app needs.

The hotkey uses the system's hot key service, so Input Monitoring is not needed.
"""
from __future__ import annotations

import Quartz

SCREEN_RECORDING_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


def _call(name: str, default: bool = True) -> bool:
    fn = getattr(Quartz, name, None)
    if fn is None:
        return default
    try:
        return bool(fn())
    except Exception:
        return default


def has_screen_recording() -> bool:
    return _call("CGPreflightScreenCaptureAccess")


def request_screen_recording() -> bool:
    """Shows macOS's own permission prompt (only the first time); returns whether access is granted."""
    return _call("CGRequestScreenCaptureAccess")


def open_settings(url: str = SCREEN_RECORDING_URL) -> None:
    """Opens System Settings at the given pane."""
    from AppKit import NSURL, NSWorkspace

    NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(url))

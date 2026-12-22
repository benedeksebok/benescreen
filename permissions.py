"""macOS privacy permission helpers (Input Monitoring, Screen Recording)."""
from __future__ import annotations

import subprocess

import Quartz

INPUT_MONITORING_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"
SCREEN_RECORDING_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


def _call(name: str, default: bool = True) -> bool:
    fn = getattr(Quartz, name, None)
    if fn is None:
        return default
    try:
        return bool(fn())
    except Exception:
        return default


def has_input_monitoring() -> bool:
    return _call("CGPreflightListenEventAccess")


def request_input_monitoring() -> bool:
    return _call("CGRequestListenEventAccess")


def has_screen_recording() -> bool:
    return _call("CGPreflightScreenCaptureAccess")


def request_screen_recording() -> bool:
    return _call("CGRequestScreenCaptureAccess")


def open_settings(url: str) -> None:
    subprocess.Popen(["/usr/bin/open", url])

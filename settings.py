"""User settings that survive restarts (stored with QSettings in ~/Library/Preferences).

Stored: the folder the Save dialog opens in, and whether the welcome window and macOS's own
Screen Recording prompt were already shown.
"""
from __future__ import annotations

import os
import pwd
from pathlib import Path

from PySide6.QtCore import QSettings

from appinfo import APP_NAME

_SAVE_FOLDER_KEY = "save_folder"


def _settings() -> QSettings:
    return QSettings(APP_NAME, APP_NAME)


def _real_home() -> Path:
    """The user's home folder. In the App Sandbox Path.home() is the app's container, not the real home."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def default_save_folder() -> Path:
    return _real_home() / "Desktop"


def save_folder() -> Path:
    """The folder the Save dialog opens in; falls back to the Desktop if the chosen one is gone."""
    value = _settings().value(_SAVE_FOLDER_KEY, "", type=str)
    if value and Path(value).is_dir():
        return Path(value)
    return default_save_folder()


def set_save_folder(folder: str | Path) -> None:
    _settings().setValue(_SAVE_FOLDER_KEY, str(folder))


_WELCOME_KEY = "welcome_shown"


def welcome_shown() -> bool:
    """Whether the first-launch window (where the app lives, how to take a screenshot) was shown already."""
    return _settings().value(_WELCOME_KEY, False, type=bool)


def set_welcome_shown() -> None:
    _settings().setValue(_WELCOME_KEY, True)


_SCREEN_REQUESTED_KEY = "screen_permission_requested"


def screen_permission_requested() -> bool:
    """Whether macOS's own Screen Recording prompt was already shown once."""
    return _settings().value(_SCREEN_REQUESTED_KEY, False, type=bool)


def set_screen_permission_requested() -> None:
    _settings().setValue(_SCREEN_REQUESTED_KEY, True)

"""User settings that survive restarts (stored with QSettings in ~/Library/Preferences)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

from appinfo import APP_NAME

_SAVE_FOLDER_KEY = "save_folder"


def _settings() -> QSettings:
    return QSettings(APP_NAME, APP_NAME)


def default_save_folder() -> Path:
    return Path.home() / "Desktop"


def save_folder() -> Path:
    """The folder the Save dialog opens in; falls back to the Desktop if the chosen one is gone."""
    value = _settings().value(_SAVE_FOLDER_KEY, "", type=str)
    if value and Path(value).is_dir():
        return Path(value)
    return default_save_folder()


def set_save_folder(folder: str | Path) -> None:
    _settings().setValue(_SAVE_FOLDER_KEY, str(folder))

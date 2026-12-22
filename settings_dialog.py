"""Settings window: opened from the menu bar icon's menu (Settings…) or with ⌘, while an editor is open."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import settings
from appinfo import APP_NAME


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} Settings")
        self.setModal(True)
        self.setMinimumWidth(520)
        self._folder = settings.save_folder()

        self.folder_field = QLineEdit(str(self._folder))
        self.folder_field.setReadOnly(True)
        self.folder_field.setCursorPosition(0)
        choose = QPushButton("Choose…")
        choose.clicked.connect(self._choose_folder)
        reset = QPushButton("Desktop")
        reset.setToolTip("Reset to the Desktop")
        reset.clicked.connect(lambda: self._set_folder(settings.default_save_folder()))

        row = QHBoxLayout()
        row.addWidget(self.folder_field, 1)
        row.addWidget(choose)
        row.addWidget(reset)

        label = QLabel("Default save folder")
        hint = QLabel("The Save dialog opens in this folder.")
        hint.setStyleSheet("color: gray;")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addLayout(row)
        layout.addWidget(hint)
        layout.addSpacing(8)
        layout.addWidget(buttons)

    def _set_folder(self, folder: Path) -> None:
        self._folder = folder
        self.folder_field.setText(str(folder))
        self.folder_field.setCursorPosition(0)

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Default Save Folder", str(self._folder))
        if folder:
            self._set_folder(Path(folder))

    def accept(self) -> None:
        settings.set_save_folder(self._folder)
        print(f"{APP_NAME}: default save folder: {self._folder}")
        super().accept()

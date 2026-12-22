#!/usr/bin/env python3
"""BeneScreen: fn+F1 → select an area → it goes to the clipboard → highlight it in the editor.

Runs as a menu bar app; the Dock icon only appears while an editor window is open. Selection uses macOS's own
`screencapture -i`, so it works on every display and at Retina resolution.

    python benescreen.py          # menu bar app, waits for fn+F1
    python benescreen.py --once   # one capture right away, quits when the editor closes
"""
from __future__ import annotations

import argparse
import gc
import os
import signal
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Qt, QTimer
from PySide6.QtGui import QAction, QImage
from PySide6.QtWidgets import QApplication, QMenu, QMenuBar, QMessageBox, QSystemTrayIcon

from appinfo import APP_NAME, COPYRIGHT, VERSION

import clipboard
import icons
import loginitem
import permissions
from editor import EditorWindow
from hotkey import F1_KEYCODE, GlobalHotkey
from settings_dialog import SettingsDialog

SCREENCAPTURE = "/usr/sbin/screencapture"
HOTKEY_LABEL = "fn+F1"


def set_dock_icon_visible(visible: bool) -> None:
    """Switch between a regular app (Dock icon, ⌘Tab) and a menu bar only app."""
    try:
        from AppKit import (
            NSApplication,
            NSApplicationActivationPolicyAccessory,
            NSApplicationActivationPolicyRegular,
            NSImage,
        )

        app = NSApplication.sharedApplication()
        policy = NSApplicationActivationPolicyRegular if visible else NSApplicationActivationPolicyAccessory
        if app.activationPolicy() == policy:
            return
        app.setActivationPolicy_(policy)
        if visible and not getattr(sys, "frozen", False):
            # Run from source the Dock would show Python's icon; use ours if it has been built.
            icon = NSImage.alloc().initWithContentsOfFile_(str(Path(__file__).parent / "build" / f"{APP_NAME}.icns"))
            if icon is not None:
                app.setApplicationIconImage_(icon)
    except Exception as exc:
        print(f"{APP_NAME}: Dock icon error: {exc}")


def bring_to_front(window) -> None:
    """Show a window in front of every app, even though BeneScreen is a background app."""
    window.show()
    window.raise_()
    try:
        import objc
        from AppKit import NSApplication

        app = NSApplication.sharedApplication()
        app.activateIgnoringOtherApps_(True)  # deprecated, but still the reliable one
        ns_view = objc.objc_object(c_void_p=int(window.winId()))
        ns_window = ns_view.window()
        if ns_window is not None:
            ns_window.makeKeyAndOrderFront_(None)
            ns_window.orderFrontRegardless()
    except Exception as exc:
        print(f"{APP_NAME}: bring to front error: {exc}")
    window.activateWindow()


class BeneScreen(QObject):
    def __init__(self, app: QApplication, once: bool = False):
        super().__init__()
        self.app = app
        self.once = once
        self._process: QProcess | None = None
        self._busy = False
        self._capture_path: str | None = None
        self._editors: list[EditorWindow] = []
        self.tray: QSystemTrayIcon | None = None
        self.hotkey: GlobalHotkey | None = None
        self._retry_timer: QTimer | None = None
        self._settings_dialog: SettingsDialog | None = None
        app.applicationStateChanged.connect(self._app_state_changed)

        if not permissions.has_screen_recording():
            permissions.request_screen_recording()

        if once:
            QTimer.singleShot(0, self.capture)
        else:
            self._setup_tray()
            self._setup_hotkey()

    # ---- menu bar

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(icons.tray_icon(), self)
        self.tray.setToolTip(f"{APP_NAME} – screenshot: {HOTKEY_LABEL}")
        menu = QMenu()
        capture = QAction(f"Take Screenshot   ({HOTKEY_LABEL})", menu)
        capture.triggered.connect(self.capture)
        menu.addAction(capture)
        menu.addSeparator()
        self.hotkey_status = QAction("", menu)
        self.hotkey_status.setEnabled(False)
        menu.addAction(self.hotkey_status)
        input_settings = QAction("Input Monitoring Permission…", menu)
        input_settings.triggered.connect(lambda: permissions.open_settings(permissions.INPUT_MONITORING_URL))
        menu.addAction(input_settings)
        screen_settings = QAction("Screen Recording Permission…", menu)
        screen_settings.triggered.connect(lambda: permissions.open_settings(permissions.SCREEN_RECORDING_URL))
        menu.addAction(screen_settings)
        menu.addSeparator()
        self.login_action = QAction("Open at Login", menu)
        self.login_action.setCheckable(True)
        self.login_action.setEnabled(loginitem.is_supported())
        if not loginitem.is_supported():
            self.login_action.setToolTip(f"Only available in {APP_NAME}.app.")
        self.login_action.toggled.connect(self._toggle_login_item)
        menu.addAction(self.login_action)
        menu.aboutToShow.connect(self._refresh_login_item)
        self._refresh_login_item()
        menu.addSeparator()
        about_action = QAction(f"About {APP_NAME}", menu)
        about_action.triggered.connect(self.show_about)
        menu.addAction(about_action)
        settings_action = QAction("Settings…", menu)
        settings_action.triggered.connect(self.show_settings)
        menu.addAction(settings_action)
        quit_action = QAction(f"Quit {APP_NAME}", menu)
        quit_action.triggered.connect(self.app.quit)
        menu.addAction(quit_action)
        self._menu = menu  # keep a reference
        self.tray.setContextMenu(menu)
        self.tray.show()

    def _refresh_login_item(self) -> None:
        self.login_action.blockSignals(True)
        self.login_action.setChecked(loginitem.is_enabled())
        self.login_action.blockSignals(False)

    def _toggle_login_item(self, enabled: bool) -> None:
        ok, message = loginitem.set_enabled(enabled)
        self._refresh_login_item()
        if message:
            self._notify("Open at Login", message)
        elif ok:
            state = "enabled" if enabled else "disabled"
            print(f"{APP_NAME}: open at login {state}.")

    def _notify(self, title: str, text: str) -> None:
        print(f"{APP_NAME}: {title} – {text}")
        if self.tray is not None:
            self.tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, 8000)

    # ---- hotkey

    def _setup_hotkey(self) -> None:
        self.hotkey = GlobalHotkey(F1_KEYCODE, self.capture)
        if self.hotkey.start():
            self._hotkey_ready()
            return
        permissions.request_input_monitoring()
        self.hotkey_status.setText(f"{HOTKEY_LABEL}: waiting for permission")
        self._notify(
            "Permission required",
            "System Settings › Privacy & Security › Input Monitoring: "
            f"turn on the app that runs {APP_NAME} (e.g. Terminal).",
        )
        # Keep trying, so no restart is needed once the permission is granted.
        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(3000)
        self._retry_timer.timeout.connect(self._retry_hotkey)
        self._retry_timer.start()

    def _retry_hotkey(self) -> None:
        if self.hotkey is not None and self.hotkey.start():
            self._retry_timer.stop()
            self._hotkey_ready()
            self._notify(f"{APP_NAME} is ready", f"{HOTKEY_LABEL} now takes a screenshot.")

    def _hotkey_ready(self) -> None:
        self.hotkey_status.setText(f"{HOTKEY_LABEL}: active")
        print(f"{APP_NAME} is running. {HOTKEY_LABEL}: screenshot, quit: menu bar icon › Quit (or Ctrl+C).")

    # ---- capture

    def capture(self) -> None:
        if self._process is not None or self._busy:
            return
        fd, path = tempfile.mkstemp(prefix="benescreen-", suffix=".png")
        os.close(fd)
        os.unlink(path)
        self._capture_path = path
        process = QProcess(self)
        process.finished.connect(self._capture_finished)
        process.errorOccurred.connect(self._capture_error)
        self._process = process
        # -i: select with the mouse (Space: whole window, Esc: cancel), -x: no shutter sound
        print(f"{APP_NAME}: starting selection…")
        process.start(SCREENCAPTURE, ["-i", "-x", "-t", "png", path])

    def _capture_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._process = None
            self._notify("Error", "screencapture failed to start.")
            self._quit_if_done()

    def _capture_finished(self, exit_code: int = 0, *_args) -> None:
        process, self._process = self._process, None
        stderr = ""
        if process is not None:
            stderr = bytes(process.readAllStandardError().data()).decode(errors="replace").strip()
            process.deleteLater()
        path, self._capture_path = self._capture_path, None
        print(f"{APP_NAME}: screencapture exited (code: {exit_code}){': ' + stderr if stderr else ''}")
        if path:
            self._busy = True
            self._wait_for_file(path, exit_code, stderr, attempts=15)

    def _wait_for_file(self, path: str, exit_code: int, stderr: str, attempts: int) -> None:
        """macOS sometimes writes the file a moment after screencapture has exited."""
        if os.path.exists(path) and os.path.getsize(path) > 0:
            QTimer.singleShot(100, lambda: self._load_capture(path))  # let the write finish
            return
        if attempts > 0 and not stderr:
            QTimer.singleShot(200, lambda: self._wait_for_file(path, exit_code, stderr, attempts - 1))
            return
        self._busy = False
        if stderr or not permissions.has_screen_recording():
            self._capture_failed(stderr)
        else:
            print(f"{APP_NAME}: no image (the selection was cancelled).")
        self._quit_if_done()

    def _load_capture(self, path: str) -> None:
        self._busy = False
        try:
            data = Path(path).read_bytes()
            os.unlink(path)
        except OSError as exc:
            self._capture_failed(str(exc))
            self._quit_if_done()
            return
        image = QImage.fromData(data)
        if image.isNull():
            self._capture_failed("the image file could not be read")
            self._quit_if_done()
            return
        clipboard.copy_png(data)
        print(f"{APP_NAME}: {image.width()}×{image.height()} px on the clipboard, opening the editor.")
        try:
            self.open_editor(image)
        except Exception as exc:
            import traceback

            traceback.print_exc()
            self._show_error(f"Could not open the editor: {exc}")

    def _capture_failed(self, detail: str) -> None:
        print(f"{APP_NAME}: the screenshot was not taken. {detail}")
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText("The screenshot was not taken.")
        box.setInformativeText(
            "The Screen Recording permission is probably missing. System Settings › Privacy & "
            "Security › Screen & System Audio Recording: turn on the app that runs "
            f"{APP_NAME} (e.g. Terminal), then quit {APP_NAME} and start it again."
            + (f"\n\nDetails: {detail}" if detail else "")
        )
        open_button = box.addButton("Open Settings", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        bring_to_front(box)
        box.exec()
        if box.clickedButton() is open_button:
            permissions.open_settings(permissions.SCREEN_RECORDING_URL)

    def _show_error(self, text: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, text)
        bring_to_front(box)
        box.exec()

    def show_about(self) -> None:
        box = QMessageBox()
        box.setWindowTitle(f"About {APP_NAME}")
        box.setIconPixmap(icons.app_icon_pixmap(96))
        box.setText(f"<h3>{APP_NAME}</h3>Version {VERSION}")
        box.setInformativeText(f"Screenshot and annotation tool for macOS.<br><br>{COPYRIGHT}")
        box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        bring_to_front(box)
        box.exec()

    def show_settings(self) -> None:
        if self._settings_dialog is not None:
            bring_to_front(self._settings_dialog)
            return
        dialog = SettingsDialog()
        self._settings_dialog = dialog
        bring_to_front(dialog)
        dialog.exec()
        self._settings_dialog = None

    def open_editor(self, image: QImage) -> None:
        editor = EditorWindow(image)
        editor.closed.connect(lambda e=editor: self._editor_closed(e))
        # Closed editors sit in reference cycles and hold full-size images: free them right away.
        editor.destroyed.connect(lambda *_: QTimer.singleShot(0, gc.collect))
        self._editors.append(editor)
        set_dock_icon_visible(True)  # before activation, so the window gets the focus
        bring_to_front(editor)

    def _editor_closed(self, editor: EditorWindow) -> None:
        if editor in self._editors:
            self._editors.remove(editor)
        # The window is still closing here: update the Dock once it is gone.
        QTimer.singleShot(0, self._update_dock_icon)
        self._quit_if_done()

    def _update_dock_icon(self) -> None:
        set_dock_icon_visible(bool(self._editors))

    def _app_state_changed(self, state: Qt.ApplicationState) -> None:
        """A Dock click raises the open editors by itself; if all are minimized, restore them."""
        if state != Qt.ApplicationState.ApplicationActive or not self._editors:
            return
        if all(editor.isMinimized() for editor in self._editors):
            for editor in self._editors:
                editor.setWindowState(editor.windowState() & ~Qt.WindowState.WindowMinimized)

    def _quit_if_done(self) -> None:
        if self.once and not self._editors and self._process is None and not self._busy:
            QTimer.singleShot(0, self.app.quit)


def build_app_menu(controller: BeneScreen) -> QMenuBar:
    """macOS menu bar shown while an editor is open: puts "About BeneScreen" into the app menu."""
    menu_bar = QMenuBar()  # no parent: it becomes the app's global menu bar on macOS
    help_menu = menu_bar.addMenu("Help")
    about = QAction(f"About {APP_NAME}", menu_bar)
    about.setMenuRole(QAction.MenuRole.AboutRole)  # Qt moves it to the BeneScreen menu
    about.triggered.connect(controller.show_about)
    help_menu.addAction(about)
    preferences = QAction("Settings…", menu_bar)
    preferences.setShortcut("Ctrl+,")  # ⌘, on macOS
    preferences.setMenuRole(QAction.MenuRole.PreferencesRole)  # Qt moves it to the BeneScreen menu
    preferences.triggered.connect(controller.show_settings)
    help_menu.addAction(preferences)
    return menu_bar


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} – screenshots with annotations")
    parser.add_argument("--once", action="store_true", help="take one screenshot right away, then quit")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C in the terminal quits
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setQuitOnLastWindowClosed(False)
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)  # title bar, dialogs and menus too
    set_dock_icon_visible(False)

    if not args.once and not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, APP_NAME, "The menu bar is not available.")
        return 1

    controller = BeneScreen(app, once=args.once)  # noqa: F841 – keeps it alive
    menu_bar = build_app_menu(controller)  # noqa: F841 – keeps it alive
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

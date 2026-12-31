#!/usr/bin/env python3
"""BeneScreen: fn+F1 → select an area → it goes to the clipboard → highlight it in the editor.

Runs as a menu bar app; the Dock icon only appears while an editor window is open.
The screenshot is taken inside the app with ScreenCaptureKit (see capture.py), and the hotkey uses the
system's hot key service (see hotkey.py), so the app needs only the
Screen Recording permission, which it asks for the first time a screenshot is taken.

    python benescreen.py          # menu bar app, waits for fn+F1
    python benescreen.py --once   # one capture right away, quits when the editor closes
"""
from __future__ import annotations

import argparse
import gc
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QAction, QImage
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMenuBar, QMessageBox, QSystemTrayIcon

from appinfo import APP_NAME, COPYRIGHT, VERSION

import clipboard
import icons
import loginitem
import permissions
import settings
from capture import CaptureError, SelectionSession, grab_screens
from editor import EditorWindow
from hotkey import F1_KEYCODE, GlobalHotkey
from settings_dialog import SettingsDialog

HOTKEY_LABEL = "fn+F1"


def set_dock_icon_visible(visible: bool) -> bool:
    """Switch between a regular app (Dock icon, ⌘Tab) and a menu bar only app. True if it changed."""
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
            return False
        app.setActivationPolicy_(policy)
        if visible and not getattr(sys, "frozen", False):
            # Run from source the Dock would show Python's icon; use ours if it has been built.
            icon = NSImage.alloc().initWithContentsOfFile_(str(Path(__file__).parent / "build" / f"{APP_NAME}.icns"))
            if icon is not None:
                app.setApplicationIconImage_(icon)
        return True
    except Exception as exc:
        print(f"{APP_NAME}: Dock icon error: {exc}")
        return False


def activate_dock() -> bool:
    """Make the Dock the active app for a moment, so that BeneScreen can be activated anew.

    An app that is already active when it gets its Dock icon does not get the menu bar: its menus are shown
    but do not open. macOS hands the menu bar over only when the app becomes active again.
    """
    try:
        from AppKit import NSRunningApplication

        dock = NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.apple.dock")
        return bool(dock) and bool(dock[0].activateWithOptions_(0))
    except Exception as exc:
        print(f"{APP_NAME}: menu bar error: {exc}")
        return False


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


def modal_window_open() -> bool:
    """Whether a dialog that has to be answered first (e.g. Save) is open: no other window gets input until then."""
    if QApplication.activeModalWidget() is not None:
        return True
    try:
        from AppKit import NSApplication

        return NSApplication.sharedApplication().modalWindow() is not None
    except Exception as exc:
        print(f"{APP_NAME}: modal window check error: {exc}")
        return False


class BeneScreen(QObject):
    def __init__(self, app: QApplication, once: bool = False):
        super().__init__()
        self.app = app
        self.once = once
        self._busy = False
        self._session: SelectionSession | None = None
        self._editors: list[EditorWindow] = []
        self.tray: QSystemTrayIcon | None = None
        self.hotkey: GlobalHotkey | None = None
        self._dialogs: dict[str, QDialog] = {}  # open About, How to Use and Settings windows
        app.applicationStateChanged.connect(self._app_state_changed)

        if once:
            QTimer.singleShot(0, self.capture)
        else:
            self._setup_tray()
            self._setup_hotkey()
            if not settings.welcome_shown():
                QTimer.singleShot(300, self.show_welcome)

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
        welcome_action = QAction(f"How to Use {APP_NAME}", menu)
        welcome_action.triggered.connect(self.show_welcome)
        menu.addAction(welcome_action)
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
            self.hotkey_status.setText(f"{HOTKEY_LABEL}: active")
            print(f"{APP_NAME} is running. {HOTKEY_LABEL}: screenshot, quit: menu bar icon › Quit (or Ctrl+C).")
        else:
            # The menu item still works; the user is told why the key does not.
            self.hotkey_status.setText(f"{HOTKEY_LABEL}: not available ({self.hotkey.error})")
            print(f"{APP_NAME}: the {HOTKEY_LABEL} hotkey is not available: {self.hotkey.error}")

    # ---- capture

    def capture(self) -> None:
        if self._busy or self._session is not None:
            return
        if modal_window_open():
            # The selection would cover the whole screen without getting any clicks or keys, not even Esc.
            QApplication.beep()
            self._notify("Screenshot not taken", f"Close the open {APP_NAME} dialog first, then try again.")
            return
        if not permissions.has_screen_recording() and not settings.screen_permission_requested():
            # The very first time: macOS shows its own prompt and adds BeneScreen to the list in
            # System Settings. Our own explanation would only cover it, so it is not shown now.
            settings.set_screen_permission_requested()
            if not permissions.request_screen_recording():
                self._quit_if_done()
                return
        # The capture is tried even when the check above says "no": macOS answers that check from a
        # value cached when the app started, so right after the permission is granted it is still "no".
        # ScreenCaptureKit itself reports a missing permission, and only then is the explanation shown.
        self._busy = True
        try:
            snapshot = grab_screens()
        except CaptureError as exc:
            self._busy = False
            print(f"{APP_NAME}: capture failed: {exc} (permission check: {permissions.has_screen_recording()})")
            if exc.denied:
                self._permission_needed()
            else:
                self._show_error(f"The screenshot was not taken.\n\nDetails: {exc}")
            self._quit_if_done()
            return
        self._busy = False
        print(f"{APP_NAME}: starting selection…")
        session = SelectionSession(snapshot)
        session.finished.connect(self._selection_finished)
        self._session = session
        bring_to_front(session.show())

    def _selection_finished(self, image: QImage | None) -> None:
        self._session = None
        if image is None or image.isNull():
            print(f"{APP_NAME}: no image (the selection was cancelled).")
            self._quit_if_done()
            return
        data = clipboard.qimage_to_png(image)
        clipboard.copy_png(data)
        print(f"{APP_NAME}: {image.width()}×{image.height()} px on the clipboard, opening the editor.")
        try:
            # Read back from the PNG, exactly like the clipboard copy (same DPI, same colour profile).
            self.open_editor(QImage.fromData(data, "PNG"))
        except Exception as exc:
            import traceback

            traceback.print_exc()
            self._show_error(f"Could not open the editor: {exc}")

    def _permission_needed(self) -> None:
        print(f"{APP_NAME}: the Screen Recording permission is missing.")
        # Run from source, macOS gives the permission to the app that started Python, not to BeneScreen.
        frozen = getattr(sys, "frozen", False)
        target = APP_NAME if frozen else f"the app that runs {APP_NAME} (e.g. Terminal)"
        restart = "choose Quit and Reopen" if frozen else "quit that app and start it again"
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(APP_NAME)
        box.setText(f"{APP_NAME} needs permission to take screenshots.")
        box.setInformativeText(
            f"Open System Settings › Privacy & Security › Screen & System Audio Recording and turn on "
            f"{target}. If it is already on, turn it off and on again. Then {restart}: "
            f"macOS applies the permission only at launch.\n\n"
            f"{APP_NAME} only reads the screen when you take a screenshot, and the image never leaves your Mac."
        )
        open_button = box.addButton("Open System Settings", QMessageBox.ButtonRole.AcceptRole)
        reopen_button = None
        if frozen:  # only the built app can reopen itself
            reopen_button = box.addButton("Quit and Reopen", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Not Now", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(open_button)
        bring_to_front(box)
        box.exec()
        if box.clickedButton() is open_button:
            permissions.open_settings(permissions.SCREEN_RECORDING_URL)
        elif reopen_button is not None and box.clickedButton() is reopen_button:
            self._relaunch()

    def _relaunch(self) -> None:
        """Start a fresh copy of the app and quit this one: macOS applies a new permission only at launch."""
        try:
            from AppKit import NSBundle, NSWorkspace, NSWorkspaceOpenConfiguration

            config = NSWorkspaceOpenConfiguration.configuration()
            config.setCreatesNewApplicationInstance_(True)
            NSWorkspace.sharedWorkspace().openApplicationAtURL_configuration_completionHandler_(
                NSBundle.mainBundle().bundleURL(), config, None
            )
        except Exception as exc:
            self._show_error(f"Could not reopen {APP_NAME}: {exc}\n\nPlease start it again yourself.")
            return
        if self.hotkey is not None:
            self.hotkey.stop()  # free fn+F1 for the new copy at once
        QTimer.singleShot(0, self.app.quit)

    def _show_error(self, text: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, text)
        bring_to_front(box)
        box.exec()

    def _show_dialog(self, name: str, create) -> None:
        """Show a window that does not block the others, so that it can be in a screenshot too. One of each kind."""
        dialog = self._dialogs.get(name)
        if dialog is None:
            dialog = create()
            dialog.setWindowModality(Qt.WindowModality.NonModal)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.finished.connect(lambda _result: self._dialogs.pop(name, None))
            self._dialogs[name] = dialog
        bring_to_front(dialog)

    def show_welcome(self) -> None:
        """First-launch window: a menu bar app has no window, so this tells where it is and how to use it."""
        settings.set_welcome_shown()
        self._show_dialog("welcome", self._welcome_box)

    def _welcome_box(self) -> QMessageBox:
        box = QMessageBox()
        box.setWindowTitle(f"Welcome to {APP_NAME}")
        box.setIconPixmap(icons.app_icon_pixmap(96))
        box.setText(f"<h3>{APP_NAME} is running in the menu bar</h3>")
        box.setInformativeText(
            f"Press <b>{HOTKEY_LABEL}</b> (or F1, if your function keys work without fn), or choose "
            "<b>Take Screenshot</b> from the menu bar icon, then drag out an area. The screenshot goes "
            "to the clipboard and opens in the editor, where you can add arrows, boxes, text, "
            "numbered steps and pixelation.<br><br>"
            "The first time, macOS asks for the Screen Recording permission."
        )
        take = box.addButton("Take Screenshot", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("OK", QMessageBox.ButtonRole.RejectRole)
        take.clicked.connect(lambda: QTimer.singleShot(200, self.capture))  # let the window disappear first
        return box

    def show_about(self) -> None:
        self._show_dialog("about", self._about_box)

    def _about_box(self) -> QMessageBox:
        box = QMessageBox()
        box.setWindowTitle(f"About {APP_NAME}")
        box.setIconPixmap(icons.app_icon_pixmap(96))
        box.setText(f"<h3>{APP_NAME}</h3>Version {VERSION}")
        box.setInformativeText(f"Screenshot and annotation tool for macOS.<br><br>{COPYRIGHT}")
        box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        return box

    def show_settings(self) -> None:
        self._show_dialog("settings", SettingsDialog)

    def open_editor(self, image: QImage) -> None:
        editor = EditorWindow(image)
        editor.closed.connect(lambda e=editor: self._editor_closed(e))
        # Closed editors sit in reference cycles and hold full-size images: free them right away.
        editor.destroyed.connect(lambda *_: QTimer.singleShot(0, gc.collect))
        self._editors.append(editor)
        # The Dock icon comes before activation, so the window gets the focus.
        if set_dock_icon_visible(True) and activate_dock():
            editor.show()
            QTimer.singleShot(150, lambda: self._focus_editor(editor))  # once the Dock is active
        else:
            bring_to_front(editor)

    def _focus_editor(self, editor: EditorWindow) -> None:
        if editor in self._editors:  # not closed in the meantime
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
        if self.once and not self._editors and self._session is None and not self._busy:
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
    how_to = QAction(f"How to Use {APP_NAME}", menu_bar)
    how_to.triggered.connect(controller.show_welcome)
    help_menu.addAction(how_to)
    return menu_bar


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} – screenshots with annotations")
    parser.add_argument("--once", action="store_true", help="take one screenshot right away, then quit")
    args, _unknown = parser.parse_known_args()  # macOS may pass its own arguments (e.g. -psn_…)

    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C in the terminal quits
    try:
        sys.stdout.reconfigure(line_buffering=True)  # messages show at once, also from the built app
    except (AttributeError, ValueError):
        pass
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

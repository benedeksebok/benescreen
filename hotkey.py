"""Global hotkey for macOS through the system's hot key service (Carbon RegisterEventHotKey).

Unlike an event tap this needs no permission (no Input Monitoring) and works in the App Sandbox,
because the app does not see any other key presses: macOS only tells it when its own key is pressed.

On Mac keyboards fn+F1 sends a plain F1 key (key code 122) when the top row is set to its default
"special features" mode, so registering F1 catches fn+F1. The handler runs on the main thread,
from the Cocoa event loop that Qt runs.
"""
from __future__ import annotations

import ctypes
from typing import Callable

F1_KEYCODE = 122

_SIGNATURE = int.from_bytes(b"BnSc", "big")  # identifies this app's hot keys
_EVENT_CLASS_KEYBOARD = int.from_bytes(b"keyb", "big")
_EVENT_HOT_KEY_PRESSED = 5
_HOT_KEY_EXISTS = -9878  # eventHotKeyExistsErr: another app already uses this key


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
_carbon.GetApplicationEventTarget.argtypes = []
_carbon.InstallEventHandler.restype = ctypes.c_int32
_carbon.InstallEventHandler.argtypes = [
    ctypes.c_void_p, _HANDLER, ctypes.c_ulong, ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
]
_carbon.RemoveEventHandler.restype = ctypes.c_int32
_carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]
_carbon.RegisterEventHotKey.restype = ctypes.c_int32
_carbon.RegisterEventHotKey.argtypes = [
    ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)
]
_carbon.UnregisterEventHotKey.restype = ctypes.c_int32
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]


class GlobalHotkey:
    def __init__(self, keycode: int, callback: Callable[[], None], modifiers: int = 0):
        self._keycode = keycode
        self._modifiers = modifiers
        self._callback = callback
        self._handler = _HANDLER(self._handle)  # kept here: Carbon holds only a raw pointer to it
        self._handler_ref = ctypes.c_void_p()
        self._hotkey_ref = ctypes.c_void_p()
        self.error = ""

    @property
    def active(self) -> bool:
        return bool(self._hotkey_ref.value)

    def start(self) -> bool:
        """Register the key. Returns False (and sets `error`) if macOS refused it."""
        if self.active:
            return True
        target = _carbon.GetApplicationEventTarget()
        if not self._handler_ref.value:
            spec = _EventTypeSpec(_EVENT_CLASS_KEYBOARD, _EVENT_HOT_KEY_PRESSED)
            status = _carbon.InstallEventHandler(target, self._handler, 1, ctypes.byref(spec), None,
                                                 ctypes.byref(self._handler_ref))
            if status != 0:
                self.error = f"the hot key handler could not be installed (error {status})"
                return False
        status = _carbon.RegisterEventHotKey(self._keycode, self._modifiers, _EventHotKeyID(_SIGNATURE, 1), target, 0,
                                             ctypes.byref(self._hotkey_ref))
        if status != 0:
            self._hotkey_ref = ctypes.c_void_p()
            self.error = "another app already uses this key" if status == _HOT_KEY_EXISTS else f"error {status}"
            return False
        self.error = ""
        return True

    def stop(self) -> None:
        if self.active:
            _carbon.UnregisterEventHotKey(self._hotkey_ref)
            self._hotkey_ref = ctypes.c_void_p()
        if self._handler_ref.value:
            _carbon.RemoveEventHandler(self._handler_ref)
            self._handler_ref = ctypes.c_void_p()

    def _handle(self, _call_ref, _event, _user_data) -> int:
        try:
            # Return to macOS quickly; run the action from the event loop.
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, self._callback)
        except Exception as exc:  # never let an exception escape into Carbon
            print(f"BeneScreen: hotkey error: {exc}")
        return 0

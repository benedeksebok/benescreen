"""Global hotkey for macOS via a Quartz event tap.

On Mac keyboards fn+F1 sends a plain F1 key-down event (key code 122) when the
top row is set to its default "special features" mode, so listening for F1
catches fn+F1. The tap is attached to the main run loop, which Qt's Cocoa event
loop also runs, so the callback fires on the GUI thread.

A listen-only tap needs the "Input Monitoring" permission for the app that
started Python (Terminal, iTerm, VS Code, or Python itself under launchd).
"""
from __future__ import annotations

from typing import Callable

import Quartz

F1_KEYCODE = 122

_BLOCKING_MODIFIERS = (
    Quartz.kCGEventFlagMaskCommand
    | Quartz.kCGEventFlagMaskControl
    | Quartz.kCGEventFlagMaskAlternate
    | Quartz.kCGEventFlagMaskShift
)


class GlobalHotkey:
    def __init__(self, keycode: int, callback: Callable[[], None]):
        self._keycode = keycode
        self._callback = callback
        self._tap = None
        self._source = None

    @property
    def active(self) -> bool:
        return self._tap is not None

    def start(self) -> bool:
        """Install the event tap. Returns False if macOS refused it (no permission)."""
        if self._tap is not None:
            return True
        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly,
            Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown),
            self._handle,
            None,
        )
        if tap is None:
            return False
        source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetMain(), source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        self._tap, self._source = tap, source
        return True

    def stop(self) -> None:
        if self._tap is None:
            return
        Quartz.CGEventTapEnable(self._tap, False)
        Quartz.CFRunLoopRemoveSource(Quartz.CFRunLoopGetMain(), self._source, Quartz.kCFRunLoopCommonModes)
        self._tap = self._source = None

    def _handle(self, proxy, event_type, event, refcon):
        try:
            if event_type in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                if self._tap is not None:
                    Quartz.CGEventTapEnable(self._tap, True)
            elif event_type == Quartz.kCGEventKeyDown:
                code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
                repeat = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat)
                flags = Quartz.CGEventGetFlags(event)
                if code == self._keycode and not repeat and not (flags & _BLOCKING_MODIFIERS):
                    # Return to macOS quickly; run the action from the event loop.
                    from PySide6.QtCore import QTimer

                    QTimer.singleShot(0, self._callback)
        except Exception as exc:  # never let an exception escape into the tap
            print(f"BeneScreen: hotkey error: {exc}")
        return event

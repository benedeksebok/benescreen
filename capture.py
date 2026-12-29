"""Screen capture inside the app, with ScreenCaptureKit.

1. ScreenCaptureKit takes a picture of every display (`grab_screens`).
2. A frozen copy of each display is shown full screen, and the user drags out an area on it
   (`SelectionSession`). Space switches to window mode, where a click takes one window on its own
   (`grab_window`), even if other windows cover part of it. Return takes the whole display, Esc cancels.

The same module is used by the Mac App Store edition, where the App Sandbox does not allow running macOS's
own `screencapture` tool. The older CGWindowList/CGDisplay capture functions are obsolete.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QColorSpace, QFont, QGuiApplication, QImage, QKeyEvent, QPainter, QPen, QPixmap, QScreen
from PySide6.QtWidgets import QWidget

from appinfo import APP_NAME

# Loaded before ScreenCaptureKit is used: PyObjC can only turn the CGImage it returns into a usable
# object when the Quartz types are known, otherwise it hands back a bare pointer.
import Quartz  # noqa: E402,F401

TIMEOUT = 10.0  # seconds to wait for ScreenCaptureKit
MIN_DRAG = 3  # a smaller drag counts as a click
SELECTION_BLUE = QColor("#1e88e5")  # the editor's "Blue" preset colour

HINT_AREA = "Drag to select an area  ·  Space: window  ·  Return: whole screen  ·  Esc: cancel"
HINT_WINDOW = "Click a window  ·  Space: area  ·  Esc: cancel"


class CaptureError(Exception):
    """The displays could not be captured. `denied` is True when the permission is missing."""

    def __init__(self, message: str, denied: bool = False):
        super().__init__(message)
        self.denied = denied


# ---- 1. ScreenCaptureKit


def _wait(start) -> tuple:
    """Run an API that reports through a completion handler, and wait for its result.

    ScreenCaptureKit calls the handler on its own queue, so waiting here on the main thread is safe.
    """
    done = threading.Event()
    result: list = []

    def handler(*args):
        result.extend(args)
        done.set()

    start(handler)
    if not done.wait(TIMEOUT):
        raise CaptureError("ScreenCaptureKit did not answer in time.")
    return tuple(result)


def _error_text(error) -> str:
    if error is None:
        return "unknown error"
    return f"{error.localizedDescription()} ({error.domain()} {error.code()})"


def _is_denied(error) -> bool:
    # SCStreamErrorUserDeclined = -3801: the Screen Recording permission is missing.
    return error is not None and int(error.code()) == -3801


def _to_qimage(cg_image) -> QImage:
    """CGImage → QImage, converted to sRGB in a pixel layout that Qt reads directly (BGRA, premultiplied)."""
    width, height = Quartz.CGImageGetWidth(cg_image), Quartz.CGImageGetHeight(cg_image)
    space = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)
    info = Quartz.kCGImageAlphaPremultipliedFirst | Quartz.kCGBitmapByteOrder32Little
    context = Quartz.CGBitmapContextCreate(None, width, height, 8, width * 4, space, info)
    if context is None:
        raise CaptureError("Could not create an image buffer.")
    Quartz.CGContextDrawImage(context, Quartz.CGRectMake(0, 0, width, height), cg_image)
    converted = Quartz.CGBitmapContextCreateImage(context)
    data = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(converted)))
    stride = Quartz.CGImageGetBytesPerRow(converted)
    image = QImage(data, width, height, stride, QImage.Format.Format_ARGB32_Premultiplied).copy()  # own the pixels
    image.setColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))
    return image


def _matching_screen(frame, screens: list[QScreen], index: int) -> QScreen:
    """The QScreen for an SCDisplay: both use points with the origin at the top left of the main display."""
    x, y = round(frame.origin.x), round(frame.origin.y)
    w, h = round(frame.size.width), round(frame.size.height)
    for screen in screens:
        if screen.geometry() == QRect(x, y, w, h):
            return screen
    return screens[min(index, len(screens) - 1)]


@dataclass
class WindowInfo:
    """A window on screen: its frame in global points (origin at the top left of the main display)."""

    frame: QRect
    sc_window: object  # SCWindow


@dataclass
class Snapshot:
    frames: list[tuple[QScreen, QImage]]  # every display's picture
    windows: list[WindowInfo]  # ordinary app windows, front to back


def _windows_front_to_back(content) -> list[WindowInfo]:
    """Ordinary app windows (layer 0) in on-screen order; ScreenCaptureKit itself gives no order."""
    by_id = {int(w.windowID()): w for w in content.windows()}
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    result = []
    for info in Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or []:
        sc_window = by_id.get(int(info.get("kCGWindowNumber", 0)))
        bounds = info.get("kCGWindowBounds") or {}
        if sc_window is None or int(info.get("kCGWindowLayer", -1)) != 0:
            continue
        frame = QRect(round(bounds.get("X", 0)), round(bounds.get("Y", 0)),
                      round(bounds.get("Width", 0)), round(bounds.get("Height", 0)))
        if frame.width() > 1 and frame.height() > 1:
            result.append(WindowInfo(frame, sc_window))
    return result


def _screenshot(SCK, content_filter, width_points: float, height_points: float) -> QImage:
    scale = float(content_filter.pointPixelScale()) or 1.0
    config = SCK.SCStreamConfiguration.alloc().init()
    config.setWidth_(max(1, round(width_points * scale)))
    config.setHeight_(max(1, round(height_points * scale)))
    config.setShowsCursor_(False)
    config.setCaptureResolution_(SCK.SCCaptureResolutionBest)
    cg_image, error = _wait(
        lambda h: SCK.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(
            content_filter, config, h
        )
    )
    return _finished_image(cg_image, error, scale)


def _display_screenshot(SCK, content_filter, width_points: float, height_points: float) -> QImage:
    """One display's picture, with the shadows of the windows on it.

    The older call in `_screenshot` leaves the shadows out of display pictures (seen on macOS 27, even with
    ignoreShadowsDisplay = False). The screenshot API of macOS 26 keeps them, but only when asked to.
    """
    if not hasattr(SCK, "SCScreenshotConfiguration"):  # macOS 14 and 15
        return _screenshot(SCK, content_filter, width_points, height_points)
    scale = float(content_filter.pointPixelScale()) or 1.0
    size = (max(1, round(width_points * scale)), max(1, round(height_points * scale)))
    return _screenshot_with_shadows(SCK, content_filter, size)


def _screenshot_with_shadows(SCK, content_filter, size: tuple[int, int] | None = None) -> QImage:
    """The screenshot API of macOS 26. Without a size, macOS picks the full resolution, shadow included."""
    scale = float(content_filter.pointPixelScale()) or 1.0
    config = SCK.SCScreenshotConfiguration.alloc().init()
    if size is not None:
        config.setWidth_(size[0])
        config.setHeight_(size[1])
    config.setShowsCursor_(False)
    config.setIgnoreShadows_(False)
    output, error = _wait(
        lambda h: SCK.SCScreenshotManager.captureScreenshotWithFilter_configuration_completionHandler_(
            content_filter, config, h
        )
    )
    return _finished_image(None if output is None else output.sdrImage(), error, scale)


def _finished_image(cg_image, error, scale: float) -> QImage:
    if cg_image is None:
        raise CaptureError(_error_text(error), denied=_is_denied(error))
    image = _to_qimage(cg_image)
    # Stored as dots per metre in the PNG: the editor and other apps show it at its on-screen size.
    dots_per_metre = round(72 * scale / 0.0254)
    image.setDotsPerMeterX(dots_per_metre)
    image.setDotsPerMeterY(dots_per_metre)
    return image


def grab_window(window: WindowInfo) -> QImage:
    """One window on its own, at full resolution, even where other windows cover it.

    From macOS 26 on, its shadow is included on a transparent background, like in `screencapture`.
    """
    import ScreenCaptureKit as SCK

    content_filter = SCK.SCContentFilter.alloc().initWithDesktopIndependentWindow_(window.sc_window)
    if hasattr(SCK, "SCScreenshotConfiguration"):
        # No size given: the picture is larger than the window, and a fixed size would shrink the window.
        return _screenshot_with_shadows(SCK, content_filter)
    frame = window.sc_window.frame()  # macOS 14 and 15: without the shadow
    return _screenshot(SCK, content_filter, frame.size.width, frame.size.height)


def grab_screens() -> Snapshot:
    """A picture of every display at full (Retina) resolution, without the mouse pointer, and the window list."""
    try:
        import ScreenCaptureKit as SCK
    except ImportError as exc:  # pragma: no cover - only without the PyObjC package
        raise CaptureError(f"ScreenCaptureKit is not available: {exc}") from exc

    content, error = _wait(
        lambda h: SCK.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
            False, True, h
        )
    )
    if content is None:
        raise CaptureError(_error_text(error), denied=_is_denied(error))

    screens = QGuiApplication.screens()
    frames: list[tuple[QScreen, QImage]] = []
    for index, display in enumerate(content.displays()):
        content_filter = SCK.SCContentFilter.alloc().initWithDisplay_excludingWindows_(display, [])
        frame = display.frame()
        image = _display_screenshot(SCK, content_filter, frame.size.width, frame.size.height)
        frames.append((_matching_screen(frame, screens, index), image))
    if not frames:
        raise CaptureError("No display was found.")
    try:
        windows = _windows_front_to_back(content)
    except Exception as exc:  # window mode is optional: area and whole-screen selection still work
        print(f"{APP_NAME}: window list error: {exc}")
        windows = []
    return Snapshot(frames, windows)


# ---- 2. Selecting the area


def _float_above_everything(widget: QWidget) -> None:
    """Put the window above the menu bar and the Dock, on every Space, also next to full-screen apps."""
    try:
        import objc
        from AppKit import (
            NSScreenSaverWindowLevel,
            NSWindowCollectionBehaviorCanJoinAllSpaces,
            NSWindowCollectionBehaviorFullScreenAuxiliary,
            NSWindowCollectionBehaviorStationary,
        )

        window = objc.objc_object(c_void_p=int(widget.winId())).window()
        if window is not None:
            window.setLevel_(NSScreenSaverWindowLevel)
            window.setCollectionBehavior_(
                NSWindowCollectionBehaviorCanJoinAllSpaces
                | NSWindowCollectionBehaviorFullScreenAuxiliary
                | NSWindowCollectionBehaviorStationary
            )
            window.setHasShadow_(False)
    except Exception as exc:
        print(f"{APP_NAME}: overlay window level error: {exc}")


class SelectionOverlay(QWidget):
    """One display's frozen picture, on which an area is dragged out or a window is clicked."""

    def __init__(self, session: "SelectionSession", screen: QScreen, image: QImage):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.session = session
        self.image = image
        self.pixmap = QPixmap.fromImage(image)
        self.pixmap.setDevicePixelRatio(image.width() / max(1, screen.geometry().width()))
        self._origin: QPoint | None = None
        self._current: QPoint | None = None
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        _float_above_everything(self)

    @property
    def scale(self) -> float:
        return self.image.width() / max(1, self.width())

    def area(self) -> QRect:
        if self._origin is None or self._current is None:
            return QRect()
        a, b = self._origin, self._current
        # From corner to corner, the end point excluded: a 200-point drag selects 200 points.
        area = QRect(min(a.x(), b.x()), min(a.y(), b.y()), abs(b.x() - a.x()), abs(b.y() - a.y()))
        return area.intersected(self.rect())

    def _window_at(self, local: QPoint | None) -> WindowInfo | None:
        return None if local is None else self.session.window_at(self.geometry().topLeft() + local)

    # -- events

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activateWindow()
            self._origin = self._current = event.position().toPoint()
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            self.session.cancel()

    def mouseMoveEvent(self, event) -> None:
        self._current = event.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        self._current = event.position().toPoint()
        if self.session.window_mode:
            window = self._window_at(self._current)
            if window is not None:
                self.session.select_window(window)
            return
        area = self.area()
        if area.width() < MIN_DRAG or area.height() < MIN_DRAG:
            self._origin = None  # a click: wait for a real drag
            self.update()
            return
        self.session.select_area(self, area)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.session.cancel()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.session.select_area(self, self.rect())
        elif event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._origin = None
            self.session.toggle_window_mode()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        from PySide6.QtGui import QCursor

        local = self.mapFromGlobal(QCursor.pos())
        self._current = local if self.rect().contains(local) else None  # for window mode: highlight from the first moment

    def leaveEvent(self, event) -> None:
        if self._origin is None:  # the pointer went to another display: no highlight here
            self._current = None
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        """The screen as it was, undimmed; while dragging, the selection's outline and its size."""
        p = QPainter(self)
        p.drawPixmap(0, 0, self.pixmap)
        if self.session.window_mode:
            window = self._window_at(self._current)
            if window is not None:
                frame = window.frame.translated(-self.geometry().topLeft())
                tint = QColor(SELECTION_BLUE)
                tint.setAlpha(60)
                p.fillRect(frame, tint)
                p.setPen(QPen(SELECTION_BLUE, 2))
                p.drawRect(frame.adjusted(1, 1, -1, -1))
                self._draw_label(p, f"{round(frame.width() * self.scale)} × {round(frame.height() * self.scale)}",
                                 self._current)
            self._draw_label(p, HINT_WINDOW, None)
            p.end()
            return
        area = self.area()
        if self._origin is None or area.isEmpty():
            if self._origin is None:
                self._draw_label(p, HINT_AREA, None)
        else:
            # While dragging: only the selection's outline, and its size in pixels next to the pointer.
            self._outline(p, area)
            self._draw_label(p, f"{round(area.width() * self.scale)} × {round(area.height() * self.scale)}",
                             self._current)
        p.end()

    @staticmethod
    def _outline(p: QPainter, area: QRect) -> None:
        """The selection's border, in the editor's blue."""
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(SELECTION_BLUE, 2))
        p.drawRect(QRectF(area).adjusted(1, 1, -1, -1))

    def _draw_label(self, p: QPainter, text: str, at: QPoint | None) -> None:
        """A dark rounded label: centred near the top (at=None) or next to the pointer."""
        font = QFont()
        font.setPointSize(13)
        p.setFont(font)
        box = p.fontMetrics().boundingRect(text).adjusted(-10, -6, 10, 6)
        if at is None:
            box.moveCenter(QPoint(self.width() // 2, 60))
        else:
            # Below right of the pointer; flipped to the other side near the edges of the display.
            box.moveTopLeft(at + QPoint(16, 16))
            if box.right() > self.width() - 4:
                box.moveRight(at.x() - 16)
            if box.bottom() > self.height() - 4:
                box.moveBottom(at.y() - 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 180))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor(255, 255, 255))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class SelectionSession(QObject):
    """Shows an overlay on every display; `finished` gives the selected picture, or None if cancelled."""

    finished = Signal(object)  # QImage | None

    def __init__(self, snapshot: Snapshot):
        super().__init__()
        self.windows = snapshot.windows
        self.window_mode = False
        self.overlays = [SelectionOverlay(self, screen, image) for screen, image in snapshot.frames]
        self._done = False

    def show(self) -> SelectionOverlay:
        """Shows the overlays; returns the one under the mouse pointer, which should get the keyboard."""
        from PySide6.QtGui import QCursor

        for overlay in self.overlays:
            overlay.show()
        cursor = QCursor.pos()
        for overlay in self.overlays:
            if overlay.geometry().contains(cursor):
                return overlay
        return self.overlays[0]

    def window_at(self, point: QPoint) -> WindowInfo | None:
        """The frontmost window under a point in global coordinates."""
        return next((w for w in self.windows if w.frame.contains(point)), None)

    def toggle_window_mode(self) -> None:
        if not self.windows:
            return
        self.window_mode = not self.window_mode
        for overlay in self.overlays:
            overlay.update()

    def cancel(self) -> None:
        self._finish(None)

    def select_area(self, overlay: SelectionOverlay, area: QRect) -> None:
        s = overlay.scale
        pixels = QRect(round(area.x() * s), round(area.y() * s), round(area.width() * s), round(area.height() * s))
        image = overlay.image.copy(pixels.intersected(overlay.image.rect()))
        image.setDotsPerMeterX(overlay.image.dotsPerMeterX())
        image.setDotsPerMeterY(overlay.image.dotsPerMeterY())
        image.setColorSpace(overlay.image.colorSpace())
        self._finish(image)

    def select_window(self, window: WindowInfo) -> None:
        self._close_overlays()
        try:
            image = grab_window(window)
        except CaptureError as exc:
            print(f"{APP_NAME}: the window could not be captured: {exc}")
            image = None
        self._finish(image)

    def _close_overlays(self) -> None:
        for overlay in self.overlays:
            overlay.close()
        self.overlays = []

    def _finish(self, image: QImage | None) -> None:
        if self._done:
            return
        self._done = True
        self._close_overlays()
        self.finished.emit(image)

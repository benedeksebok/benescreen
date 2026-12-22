"""Icons drawn in code, so the app needs no image files."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

SIZE = 64


def _canvas(size: int = SIZE) -> tuple[QPixmap, QPainter]:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    return pixmap, painter


def _pen(color: QColor, width: float) -> QPen:
    return QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def tool_icon(name: str, fg: QColor) -> QIcon:
    pixmap, p = _canvas()
    p.setPen(_pen(fg, 5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name == "select":
        p.setPen(_pen(fg, 3.5))
        p.drawPolygon(QPolygonF([QPointF(18, 8), QPointF(18, 50), QPointF(28, 40), QPointF(36, 56),
                                 QPointF(43, 53), QPointF(35, 37), QPointF(49, 37)]))
    elif name == "step":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fg)
        p.drawEllipse(QPointF(32, 32), 25, 25)
        font = QFont()
        font.setBold(True)
        font.setPixelSize(34)
        p.setFont(font)
        bg = QColor(255, 255, 255) if fg.lightnessF() < 0.5 else QColor(0, 0, 0)
        p.setPen(bg)
        p.drawText(QRectF(0, 0, SIZE, SIZE), Qt.AlignmentFlag.AlignCenter, "1")
    elif name == "pixelate":
        p.setPen(Qt.PenStyle.NoPen)
        shades = [0.25, 0.6, 0.4, 0.85, 0.5, 0.3, 0.7, 0.45, 0.9]
        for i, alpha in enumerate(shades):
            c = QColor(fg)
            c.setAlphaF(alpha)
            p.setBrush(c)
            p.drawRect(QRectF(8 + (i % 3) * 16, 8 + (i // 3) * 16, 16, 16))
    elif name == "line":
        p.drawLine(QPointF(12, 52), QPointF(52, 12))
    elif name == "arrow":
        p.drawLine(QPointF(12, 52), QPointF(42, 22))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fg)
        p.drawPolygon(QPolygonF([QPointF(55, 9), QPointF(34, 15), QPointF(49, 30)]))
    elif name == "rect":
        p.drawRoundedRect(QRectF(9, 16, 46, 32), 3, 3)
    elif name == "ellipse":
        p.drawEllipse(QRectF(7, 13, 50, 38))
    elif name == "pen":
        path = QPainterPath(QPointF(8, 46))
        path.cubicTo(QPointF(18, 8), QPointF(30, 62), QPointF(42, 26))
        path.quadTo(QPointF(48, 12), QPointF(56, 20))
        p.drawPath(path)
    elif name == "highlight":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 214, 0))
        p.drawRect(QRectF(6, 22, 52, 20))
        p.setPen(_pen(fg, 3))
        p.drawLine(QPointF(12, 32), QPointF(52, 32))
    elif name == "text":
        font = QFont()
        font.setBold(True)
        font.setPixelSize(46)
        p.setFont(font)
        p.setPen(fg)
        p.drawText(QRectF(0, 0, SIZE, SIZE), Qt.AlignmentFlag.AlignCenter, "T")
    elif name == "undo" or name == "redo":
        if name == "redo":
            p.translate(SIZE, 0)
            p.scale(-1, 1)
        path = QPainterPath(QPointF(16, 26))
        path.cubicTo(QPointF(30, 12), QPointF(56, 16), QPointF(52, 40))
        path.quadTo(QPointF(50, 50), QPointF(40, 54))
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fg)
        p.drawPolygon(QPolygonF([QPointF(8, 28), QPointF(24, 12), QPointF(28, 34)]))
    elif name == "delete":
        p.drawLine(QPointF(12, 16), QPointF(52, 16))
        p.drawLine(QPointF(26, 16), QPointF(28, 9))
        p.drawLine(QPointF(28, 9), QPointF(36, 9))
        p.drawLine(QPointF(36, 9), QPointF(38, 16))
        p.drawPolygon(QPolygonF([QPointF(17, 22), QPointF(47, 22), QPointF(44, 56), QPointF(20, 56)]))
    elif name == "copy":
        p.drawPolyline(QPolygonF([QPointF(17, 44), QPointF(8, 44), QPointF(8, 8), QPointF(40, 8), QPointF(40, 17)]))
        p.drawRoundedRect(QRectF(24, 20, 32, 36), 5, 5)
    elif name == "save":
        p.drawLine(QPointF(32, 8), QPointF(32, 38))
        p.drawPolyline(QPolygonF([QPointF(20, 27), QPointF(32, 39), QPointF(44, 27)]))
        p.drawPolyline(QPolygonF([QPointF(10, 40), QPointF(10, 54), QPointF(54, 54), QPointF(54, 40)]))
    p.end()
    return QIcon(pixmap)


def color_icon(color: QColor) -> QIcon:
    pixmap, p = _canvas()
    p.setPen(QPen(QColor(255, 255, 255, 110), 3))  # keeps black visible on the dark toolbar
    p.setBrush(color)
    p.drawRoundedRect(QRectF(8, 8, 48, 48), 12, 12)
    p.end()
    return QIcon(pixmap)


def tray_icon() -> QIcon:
    """Template icon: macOS tints it to match a light or dark menu bar."""
    pixmap, p = _canvas()
    p.setPen(_pen(QColor(0, 0, 0), 6))
    corner = 16
    for x, y, dx, dy in ((8, 8, 1, 1), (56, 8, -1, 1), (8, 56, 1, -1), (56, 56, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + dx * corner, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + dy * corner))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0))
    p.drawEllipse(QPointF(32, 32), 8, 8)
    p.end()
    icon = QIcon(pixmap)
    icon.setIsMask(True)
    return icon


def app_icon_image(size: int = 1024) -> QImage:
    """The app icon: also drawn into the .icns by packaging/make_icon.py."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 1024

    # macOS icon grid: 824 px rounded square centred on a 1024 canvas
    body = QRectF(100 * s, 100 * s, 824 * s, 824 * s)
    gradient = QLinearGradient(body.topLeft(), body.bottomRight())
    gradient.setColorAt(0, QColor("#2f80ed"))
    gradient.setColorAt(1, QColor("#1b4fa8"))
    path = QPainterPath()
    path.addRoundedRect(body, 185 * s, 185 * s)
    p.fillPath(path, gradient)

    # selection corners
    pen = QPen(QColor("white"), 56 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    lo, hi, arm = 250 * s, 774 * s, 150 * s
    for x, y, dx, dy in ((lo, lo, 1, 1), (hi, lo, -1, 1), (lo, hi, 1, -1), (hi, hi, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + dx * arm, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + dy * arm))

    # yellow highlighter stroke
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(253, 216, 53, 230))
    p.drawRoundedRect(QRectF(330 * s, 470 * s, 300 * s, 84 * s), 20 * s, 20 * s)

    # red arrow
    red = QColor("#e53935")
    p.setPen(QPen(red, 52 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(400 * s, 660 * s), QPointF(600 * s, 460 * s))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(red)
    p.drawPolygon(QPolygonF([QPointF(700 * s, 360 * s), QPointF(540 * s, 400 * s), QPointF(660 * s, 520 * s)]))
    p.end()
    return image


def app_icon_pixmap(size: int) -> QPixmap:
    """The app icon at `size` points, sharp on Retina screens."""
    ratio = 2.0
    image = app_icon_image(round(size * ratio))
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap

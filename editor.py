"""BeneScreen editor window: draw highlights on top of a screenshot."""
from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLineF, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
    QUndoCommand,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
)

import clipboard
import icons
import settings
from appinfo import APP_NAME

# (id, label, shortcut key)
TOOLS = [
    ("select", "Select / Move", "V"),
    ("arrow", "Arrow", "A"),
    ("line", "Line", "L"),
    ("rect", "Rectangle", "R"),
    ("ellipse", "Ellipse", "E"),
    ("pen", "Freehand Pen", "P"),
    ("highlight", "Highlighter", "H"),
    ("text", "Text", "T"),
    ("step", "Step Marker (numbered circle)", "N"),
    ("pixelate", "Pixelate (sensitive data)", "X"),
]
TOOL_KEYS = {getattr(Qt.Key, f"Key_{key}"): tool for tool, _, key in TOOLS}

PRESET_COLORS = [
    ("Red", "#e53935"),
    ("Orange", "#fb8c00"),
    ("Yellow", "#fdd835"),
    ("Green", "#43a047"),
    ("Blue", "#1e88e5"),
    ("Black", "#000000"),
    ("White", "#ffffff"),
]
HIGHLIGHT_COLOR = "#fdd835"  # the highlighter starts with the yellow preset
WIDTHS = [2, 3, 4, 6, 8, 12]
DEFAULT_WIDTH = 4

EDITABLE = QGraphicsItem.GraphicsItemFlag.ItemIsMovable | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable

# Dark theme: warm greys with a terracotta accent.
CANVAS_COLOR = "#3b3b3b"
ICON_COLOR = "#d6d3c9"
WINDOW_STYLE = """
QMainWindow, QToolBar, QStatusBar { background: #262624; }
QToolBar { border: 0px solid #3b3a37; spacing: 0px; padding: 3px; }
QToolBar:top { border-bottom-width: 1px; }
QToolBar:left { border-right-width: 1px; }
QToolBar::separator { background: #3b3a37; }
QToolBar::separator:horizontal { width: 1px; margin: 5px 6px; }
QToolBar::separator:vertical { height: 1px; margin: 6px 5px; }
QStatusBar { border-top: 1px solid #3b3a37; color: #a6a39a; }
QStatusBar::item { border: none; }
QToolBar QLabel, QStatusBar QLabel { color: #a6a39a; background: transparent; }
QGraphicsView { border: none; }

QToolBar QToolButton {
    border: 1px solid transparent;
    border-radius: 6px;
    background: transparent;
    color: #d6d3c9;
    padding: 3px;
    margin: 1px;
}
QToolBar QToolButton:hover { background: #363532; border-color: #4a4945; }
QToolBar QToolButton:checked { background: rgba(217, 119, 87, 0.28); border-color: #d97757; }
QToolBar QToolButton:checked:hover { background: rgba(217, 119, 87, 0.38); }
QToolBar QToolButton:pressed { background: #45443f; }
QToolBar QToolButton:disabled { background: transparent; border-color: transparent; color: #6b6963; }

QStatusBar QToolButton {
    border: 1px solid #4a4945;
    border-radius: 6px;
    background: #30302e;
    color: #d6d3c9;
    padding: 2px 10px;
    margin: 0 2px;
}
QStatusBar QToolButton:hover { background: #3d3c39; border-color: #5e5c56; }
QStatusBar QToolButton:pressed { background: #4a4945; }
"""

HIGHLIGHT_Z = -1.0
PIXELATE_Z = -2.0
BACKGROUND_Z = -1000.0


def image_device_pixel_ratio(image: QImage) -> float:
    """screencapture writes 144 DPI on Retina screens: that means 2 pixels per point."""
    dpi = image.dotsPerMeterX() * 0.0254
    ratio = round(dpi / 72.0 * 2) / 2 if dpi > 0 else 1.0  # PNG stores dots/metre: snap 2.0001 to 2
    return ratio if 1.0 <= ratio <= 4.0 else 1.0


def make_pen(color: QColor, width: float) -> QPen:
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


# --------------------------------------------------------------------------- items


def on_white(image: QImage) -> QImage:
    """The image on a white background, without transparency."""
    result = QImage(image.size(), QImage.Format.Format_RGB32)
    result.fill(Qt.GlobalColor.white)
    painter = QPainter(result)
    painter.drawImage(result.rect(), image)
    painter.end()
    result.setDotsPerMeterX(image.dotsPerMeterX())
    result.setDotsPerMeterY(image.dotsPerMeterY())
    result.setColorSpace(image.colorSpace())
    return result


class ArrowItem(QGraphicsItem):
    """An arrow, or with head=False a plain straight line."""

    def __init__(self, start: QPointF, end: QPointF, color: QColor, width: float, head: bool = True):
        super().__init__()
        self._has_head = head
        self._start = QPointF(start)
        self._end = QPointF(end)
        self._color = QColor(color)
        self._width = float(width)
        self.setFlags(EDITABLE)

    def set_end(self, end: QPointF) -> None:
        self.prepareGeometryChange()
        self._end = QPointF(end)
        self.update()

    def set_style(self, color: QColor, width: float) -> None:
        self.prepareGeometryChange()
        self._color = QColor(color)
        self._width = float(width)
        self.update()

    def length(self) -> float:
        return QLineF(self._start, self._end).length()

    def _head_size(self) -> float:
        return max(12.0, self._width * 4.0) if self._has_head else 0.0

    def _geometry(self) -> tuple[QLineF, QPolygonF]:
        length = self.length()
        if length < 0.01 or not self._has_head:
            return QLineF(self._start, self._end), QPolygonF()
        head = min(self._head_size(), length)
        ux = (self._end.x() - self._start.x()) / length
        uy = (self._end.y() - self._start.y()) / length
        base = QPointF(self._end.x() - ux * head, self._end.y() - uy * head)
        half = head * 0.5
        left = QPointF(base.x() - uy * half, base.y() + ux * half)
        right = QPointF(base.x() + uy * half, base.y() - ux * half)
        return QLineF(self._start, base), QPolygonF([self._end, left, right])

    def boundingRect(self) -> QRectF:
        pad = self._head_size() + self._width
        return QRectF(self._start, self._end).normalized().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        shaft, head = self._geometry()
        path = QPainterPath(shaft.p1())
        path.lineTo(shaft.p2())
        stroker = QPainterPathStroker()
        stroker.setWidth(self._width + 8)
        outline = stroker.createStroke(path)
        outline.addPolygon(head)
        return outline

    def paint(self, painter: QPainter, option, widget=None) -> None:
        shaft, head = self._geometry()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(make_pen(self._color, self._width))
        painter.drawLine(shaft)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawPolygon(head)
        if self.isSelected():
            pen = QPen(QColor(30, 136, 229), 1, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.shape().boundingRect())


class HighlightItem(QGraphicsRectItem):
    """Marker-style highlight: multiplies its colour onto the image, so dark text stays readable."""

    def __init__(self, rect: QRectF, color: QColor):
        super().__init__(rect)
        self.setPen(Qt.PenStyle.NoPen)
        self.setFlags(EDITABLE)
        self.setZValue(HIGHLIGHT_Z)
        self.set_color(color)

    def set_color(self, color: QColor) -> None:
        self.setBrush(QColor(color))

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        super().paint(painter, option, widget)
        painter.restore()


class TextItem(QGraphicsTextItem):
    editing_finished = Signal(object)

    def __init__(self, color: QColor, width: float):
        super().__init__()
        self.committed = False
        self.setFlags(EDITABLE)
        self.set_style(color, width)

    def set_style(self, color: QColor, width: float) -> None:
        font = QFont()
        font.setBold(True)
        font.setPixelSize(int(12 + width * 3))
        self.setFont(font)
        self.setDefaultTextColor(QColor(color))

    def is_editing(self) -> bool:
        return bool(self.textInteractionFlags() & Qt.TextInteractionFlag.TextEditable)

    def start_editing(self) -> None:
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.setTextCursor(cursor)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        # Switching to another app is not "done editing".
        if event.reason() in (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
            return
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        self.editing_finished.emit(self)

    def mouseDoubleClickEvent(self, event) -> None:
        if not self.is_editing():
            self.start_editing()
            return
        super().mouseDoubleClickEvent(event)


class StepItem(QGraphicsItem):
    """Numbered filled circle for marking steps 1, 2, 3…"""

    def __init__(self, number: int, center: QPointF, color: QColor, width: float):
        super().__init__()
        self.number = number
        self.setPos(center)
        self.setFlags(EDITABLE)
        self.set_style(color, width)

    def set_style(self, color: QColor, width: float) -> None:
        self.prepareGeometryChange()
        self._color = QColor(color)
        self._radius = 9.0 + width * 2.0
        self.update()

    def boundingRect(self) -> QRectF:
        r = self._radius + 2
        return QRectF(-r, -r, 2 * r, 2 * r)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(QPointF(0, 0), self._radius, self._radius)
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:
        r = self._radius
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 230), 2))
        painter.setBrush(self._color)
        painter.drawEllipse(QPointF(0, 0), r, r)
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(8, int(r * (1.1 if self.number < 10 else 0.85))))
        painter.setFont(font)
        c = self._color  # perceived brightness: yellow and orange get a dark number
        light = (0.299 * c.redF() + 0.587 * c.greenF() + 0.114 * c.blueF()) > 0.6
        painter.setPen(QColor(0, 0, 0) if light else QColor(255, 255, 255))
        painter.drawText(QRectF(-r, -r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, str(self.number))
        if self.isSelected():
            pen = QPen(QColor(30, 136, 229), 1, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.boundingRect())


class PixelateItem(QGraphicsRectItem):
    """Pixelates the screenshot under it, wherever it is moved. Hides text for good, unlike a blur."""

    def __init__(self, rect: QRectF, source: QImage, dpr: float, width: float):
        super().__init__(rect)
        self._source = source
        self._dpr = dpr
        self._cache_key = None
        self._cache: tuple[QImage, QRectF] | None = None
        self.setPen(Qt.PenStyle.NoPen)
        self.setFlags(EDITABLE)
        self.setZValue(PIXELATE_Z)
        self.set_block(width)

    def set_block(self, width: float) -> None:
        self._block = 4.0 + width * 2.0  # block size in points
        self._cache_key = None
        self.update()

    def _pixelated(self) -> tuple[QImage, QRectF] | None:
        scene_rect = self.mapRectToScene(self.rect())
        d = self._dpr
        src = QRectF(scene_rect.x() * d, scene_rect.y() * d, scene_rect.width() * d, scene_rect.height() * d)
        src = src.toAlignedRect().intersected(self._source.rect())
        block_px = max(2, round(self._block * d))
        key = (src.x(), src.y(), src.width(), src.height(), block_px)
        if key != self._cache_key:
            self._cache_key = key
            if src.isEmpty():
                self._cache = None
            else:
                crop = self._source.copy(src)
                small = crop.scaled(
                    max(1, round(crop.width() / block_px)),
                    max(1, round(crop.height() / block_px)),
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                blocks = small.scaled(
                    crop.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation
                )
                target = QRectF(src.x() / d, src.y() / d, src.width() / d, src.height() / d)
                self._cache = (blocks, target)
        return self._cache

    def paint(self, painter: QPainter, option, widget=None) -> None:
        data = self._pixelated()
        if data is not None:
            blocks, scene_target = data
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            target = self.mapRectFromScene(scene_target)
            # A window capture has a see-through shadow, so blocks at the window's edge are see-through too.
            # They must replace the picture, not cover it, or the hidden text would show through them.
            if widget is None:  # drawn into the output image (render_image), which keeps the transparency
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            else:  # on screen the canvas is behind the picture
                painter.fillRect(target, QColor(CANVAS_COLOR))
            painter.drawImage(target, blocks)
            painter.restore()
        if self.isSelected():
            pen = QPen(QColor(30, 136, 229), 1, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect())


def apply_style(item: QGraphicsItem, color: QColor, width: float) -> None:
    if isinstance(item, StepItem):
        item.set_style(color, width)
    elif isinstance(item, PixelateItem):
        item.set_block(width)
    elif isinstance(item, ArrowItem):
        item.set_style(color, width)
    elif isinstance(item, HighlightItem):
        item.set_color(color)
    elif isinstance(item, TextItem):
        item.set_style(color, width)
    elif isinstance(item, (QGraphicsRectItem, QGraphicsEllipseItem, QGraphicsPathItem)):
        item.setPen(make_pen(color, width))


# --------------------------------------------------------------------------- undo


class AddItemsCommand(QUndoCommand):
    def __init__(self, scene: QGraphicsScene, items, text: str):
        super().__init__(text)
        self.scene = scene
        self.items = list(items)

    def _add(self) -> None:
        for item in self.items:
            if item.scene() is None:
                self.scene.addItem(item)

    def _remove(self) -> None:
        for item in self.items:
            if item.scene() is self.scene:
                self.scene.removeItem(item)

    def redo(self) -> None:
        self._add()

    def undo(self) -> None:
        self._remove()


class RemoveItemsCommand(AddItemsCommand):
    def redo(self) -> None:
        self._remove()

    def undo(self) -> None:
        self._add()


# --------------------------------------------------------------------------- canvas


class Canvas(QGraphicsView):
    def __init__(self, editor: "EditorWindow"):
        super().__init__(editor.scene)
        self.editor = editor
        self._item: QGraphicsItem | None = None
        self._origin = QPointF()
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor(CANVAS_COLOR))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if getattr(self.editor, "_fit_mode", False):
            self.editor.zoom_fit()

    def set_tool(self, tool: str) -> None:
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag if tool == "select" else QGraphicsView.DragMode.NoDrag)
        cursor = {
            "select": Qt.CursorShape.ArrowCursor,
            "text": Qt.CursorShape.IBeamCursor,
        }.get(tool, Qt.CursorShape.CrossCursor)
        self.viewport().setCursor(cursor)

    def _text_item_at(self, view_pos) -> TextItem | None:
        for item in self.items(view_pos):
            if isinstance(item, TextItem):
                return item
        return None

    def mousePressEvent(self, event) -> None:
        tool = self.editor.tool
        if tool == "select" or event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        view_pos = event.position().toPoint()
        pos = self.mapToScene(view_pos)
        if tool == "text":
            hit = self._text_item_at(view_pos)
            if hit is not None:
                hit.start_editing()
            else:
                self.scene().setFocusItem(None, Qt.FocusReason.MouseFocusReason)
                self.editor.add_text(pos)
            event.accept()
            return
        self.scene().setFocusItem(None, Qt.FocusReason.MouseFocusReason)
        self.scene().clearSelection()
        if tool == "step":
            self.editor.add_step(pos)
            event.accept()
            return
        self._origin = pos
        self._item = self.editor.begin_shape(tool, pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._item is None:
            super().mouseMoveEvent(event)
            return
        pos = self.mapToScene(event.position().toPoint())
        constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.editor.update_shape(self._item, self._origin, pos, constrain)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._item is None:
            super().mouseReleaseEvent(event)
            return
        item, self._item = self._item, None
        self.editor.finish_shape(item)
        event.accept()

    def keyPressEvent(self, event) -> None:
        focus = self.scene().focusItem()
        if isinstance(focus, TextItem) and focus.is_editing():
            if event.key() == Qt.Key.Key_Escape:
                self.scene().setFocusItem(None, Qt.FocusReason.OtherFocusReason)
                return
            super().keyPressEvent(event)
            return
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        key = event.key()
        if mods == Qt.KeyboardModifier.NoModifier and key in TOOL_KEYS:
            self.editor.set_tool(TOOL_KEYS[key])
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.editor.delete_selected()
            return
        if key == Qt.Key.Key_Escape:
            if self._item is not None:
                self.scene().removeItem(self._item)
                self._item = None
            self.scene().clearSelection()
            return
        super().keyPressEvent(event)


# --------------------------------------------------------------------------- window


class EditorWindow(QMainWindow):
    closed = Signal()

    def __init__(self, image: QImage, device_pixel_ratio: float | None = None):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(APP_NAME)
        self.setStyleSheet(WINDOW_STYLE)

        self.image = image
        self.dpr = device_pixel_ratio or image_device_pixel_ratio(image)
        self.color = QColor(PRESET_COLORS[0][1])
        # The highlighter has its own colour; this holds the one not in use (swapped in set_tool).
        self._other_color = QColor(HIGHLIGHT_COLOR)
        self.width = DEFAULT_WIDTH
        self.tool = "arrow"
        self._fit_mode = False  # "Fit": keep fitting while the window is resized

        self.scene = QGraphicsScene(self)
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(self.dpr)
        self.background = QGraphicsPixmapItem(pixmap)
        self.background.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.background.setZValue(BACKGROUND_Z)
        self.scene.addItem(self.background)
        self.scene.setSceneRect(self.background.boundingRect())

        self.undo_stack = QUndoStack(self)
        self.canvas = Canvas(self)
        self.setCentralWidget(self.canvas)

        self._build_tool_bar()
        self._build_style_bar()
        self._build_shortcuts()
        self.set_tool(self.tool)
        self._build_zoom_bar()
        self._size_window()
        self.statusBar().showMessage("The selected area is on the clipboard. ⌘C: copy the annotated image.", 6000)

    # ---- UI construction

    def _build_tool_bar(self) -> None:
        bar = QToolBar("Tools", self)
        self.tool_bar = bar
        bar.setMovable(False)
        bar.setOrientation(Qt.Orientation.Vertical)
        bar.setIconSize(QSize(20, 20))
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, bar)
        group = QActionGroup(self)
        group.setExclusive(True)
        self.tool_actions: dict[str, QAction] = {}
        fg = QColor(ICON_COLOR)
        for tool, label, key in TOOLS:
            action = QAction(icons.tool_icon(tool, fg), label, self)
            action.setToolTip(f"{label}  ({key})")
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, t=tool: self.set_tool(t))
            group.addAction(action)
            bar.addAction(action)
            self.tool_actions[tool] = action
        bar.addSeparator()

    def _build_style_bar(self) -> None:
        bar = QToolBar("Style", self)
        bar.setMovable(False)
        bar.setIconSize(QSize(22, 22))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)

        self.color_buttons = QButtonGroup(self)
        for index, (name, value) in enumerate(PRESET_COLORS):
            button = QToolButton(self)
            button.setIcon(icons.color_icon(QColor(value)))
            button.setToolTip(name)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.clicked.connect(lambda _=False, v=value: self.set_color(QColor(v)))
            self.color_buttons.addButton(button, index)
            bar.addWidget(button)
        self.color_buttons.button(0).setChecked(True)

        self.custom_color_action = QAction(icons.color_icon(self.color), "Other…", self)
        self.custom_color_action.setToolTip("Choose a custom color")
        self.custom_color_action.triggered.connect(self.pick_custom_color)
        bar.addAction(self.custom_color_action)

        bar.addSeparator()
        bar.addWidget(QLabel(" Width: "))
        self.width_box = QComboBox(self)
        for w in WIDTHS:
            self.width_box.addItem(f"{w} pt", w)
        self.width_box.setCurrentIndex(WIDTHS.index(DEFAULT_WIDTH))
        self.width_box.currentIndexChanged.connect(lambda i: self.set_width(WIDTHS[i]))
        bar.addWidget(self.width_box)

        bar.addSeparator()
        fg = QColor(ICON_COLOR)
        undo = self.undo_stack.createUndoAction(self, "Undo")
        undo.setIcon(icons.tool_icon("undo", fg))
        undo.setShortcut(QKeySequence.StandardKey.Undo)
        redo = self.undo_stack.createRedoAction(self, "Redo")
        redo.setIcon(icons.tool_icon("redo", fg))
        redo.setShortcut(QKeySequence.StandardKey.Redo)
        delete = QAction(icons.tool_icon("delete", fg), "Delete", self)
        delete.triggered.connect(self.delete_selected)
        tips = {undo: "Undo (⌘Z)", redo: "Redo (⇧⌘Z)", delete: "Delete selected items (⌫)"}
        for action, tip in tips.items():
            action.setToolTip(tip)
            self.tool_bar.addAction(action)
            self.tool_bar.widgetForAction(action).setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        spacer = QWidget(self)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)

        copy = QAction(icons.tool_icon("copy", fg), "Copy", self)
        copy.setShortcut(QKeySequence.StandardKey.Copy)
        copy.setToolTip("Copy the annotated image to the clipboard (⌘C)")
        copy.triggered.connect(self.copy_to_clipboard)
        save = QAction(icons.tool_icon("save", fg), "Save…", self)
        save.setShortcut(QKeySequence.StandardKey.Save)
        save.setToolTip("Save to file (⌘S)")
        save.triggered.connect(self.save_to_file)
        bar.addAction(copy)
        bar.addAction(save)

    def _build_shortcuts(self) -> None:
        def add(seq, handler) -> None:
            action = QAction(self)
            action.setShortcut(seq)
            action.triggered.connect(handler)
            self.addAction(action)

        add(QKeySequence.StandardKey.Close, self.close)
        add(QKeySequence.StandardKey.ZoomIn, lambda: self.zoom(1.25))
        add(QKeySequence("Ctrl+="), lambda: self.zoom(1.25))
        add(QKeySequence.StandardKey.ZoomOut, lambda: self.zoom(0.8))
        add(QKeySequence("Ctrl+0"), self.zoom_actual)
        add(QKeySequence("Ctrl+9"), self.zoom_fit)
        add(QKeySequence.StandardKey.SelectAll, self.select_all)

    def _build_zoom_bar(self) -> None:
        """Zoom buttons in the bottom-right corner of the status bar."""
        bar = self.statusBar()

        def button(text: str, tip: str, handler) -> QToolButton:
            b = QToolButton(self)
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(handler)
            bar.addPermanentWidget(b)
            return b

        button("−", "Zoom out (⌘−)", lambda: self.zoom(0.8))
        self.zoom_label = QLabel(self)
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar.addPermanentWidget(self.zoom_label)
        button("+", "Zoom in (⌘+)", lambda: self.zoom(1.25))
        button("100%", "Actual size (⌘0)", self.zoom_actual)
        button("Fit", "Fit to window (⌘9)", self.zoom_fit)
        self._update_zoom_label()

    def _update_zoom_label(self) -> None:
        self.zoom_label.setText(f"{round(self.canvas.transform().m11() * 100)}%")

    def _size_window(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        logical = self.background.boundingRect()
        width = int(min(max(logical.width() + 110, 820), avail.width() * 0.92))
        height = int(min(max(logical.height() + 130, 660), avail.height() * 0.9))
        self.resize(width, height)
        self.move(avail.center().x() - width // 2, avail.center().y() - height // 2)

    # ---- tools and style

    def set_tool(self, tool: str) -> None:
        if (tool == "highlight") != (self.tool == "highlight"):
            self.color, self._other_color = self._other_color, self.color
            self._show_color()
        self.tool = tool
        self.tool_actions[tool].setChecked(True)
        self.canvas.set_tool(tool)
        if tool != "select":
            self.scene.clearSelection()

    def set_color(self, color: QColor) -> None:
        self.color = QColor(color)
        self._show_color()
        self._restyle_selection()

    def _show_color(self) -> None:
        """Show the current colour in the top bar; a custom colour leaves every preset unchecked."""
        self.custom_color_action.setIcon(icons.color_icon(self.color))
        self.color_buttons.setExclusive(False)
        for button, (_, value) in zip(self.color_buttons.buttons(), PRESET_COLORS):
            button.setChecked(self.color == QColor(value))
        self.color_buttons.setExclusive(True)

    def pick_custom_color(self) -> None:
        color = QColorDialog.getColor(self.color, self, "Choose Color")
        if color.isValid():
            self.set_color(color)

    def set_width(self, width: int) -> None:
        self.width = width
        self._restyle_selection()

    def _annotations(self, selected_only: bool = False) -> list[QGraphicsItem]:
        items = self.scene.selectedItems() if selected_only else self.scene.items()
        return [item for item in items if item is not self.background and item.parentItem() is None]

    def _restyle_selection(self) -> None:
        selected = self._annotations(selected_only=True)
        for item in selected:
            apply_style(item, self.color, self.width)
        if selected:
            self.undo_stack.resetClean()

    # ---- drawing

    def begin_shape(self, tool: str, pos: QPointF) -> QGraphicsItem:
        color, width = self.color, self.width
        if tool == "arrow":
            item = ArrowItem(pos, pos, color, width)
        elif tool == "line":
            item = ArrowItem(pos, pos, color, width, head=False)
        elif tool == "highlight":
            item = HighlightItem(QRectF(pos, pos), color)
        elif tool == "pixelate":
            item = PixelateItem(QRectF(pos, pos), self.image, self.dpr, width)
        elif tool == "pen":
            item = QGraphicsPathItem()
            item.points = [QPointF(pos)]  # Qt drops a path that is only a start point
            item.setPen(make_pen(color, width))
        elif tool == "ellipse":
            item = QGraphicsEllipseItem(QRectF(pos, pos))
            item.setPen(make_pen(color, width))
        else:
            item = QGraphicsRectItem(QRectF(pos, pos))
            item.setPen(make_pen(color, width))
        if not isinstance(item, (ArrowItem, HighlightItem, PixelateItem)):
            item.setFlags(EDITABLE)
        self.scene.addItem(item)
        return item

    @staticmethod
    def update_shape(item: QGraphicsItem, origin: QPointF, pos: QPointF, constrain: bool) -> None:
        dx, dy = pos.x() - origin.x(), pos.y() - origin.y()
        if isinstance(item, ArrowItem):
            if constrain:
                length = math.hypot(dx, dy)
                angle = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
                pos = QPointF(origin.x() + math.cos(angle) * length, origin.y() + math.sin(angle) * length)
            item.set_end(pos)
        elif isinstance(item, QGraphicsPathItem):
            item.points.append(QPointF(pos))
            path = QPainterPath(item.points[0])
            for point in item.points[1:]:
                path.lineTo(point)
            item.setPath(path)
        else:
            if constrain:
                side = max(abs(dx), abs(dy))
                dx, dy = math.copysign(side, dx), math.copysign(side, dy)
            item.setRect(QRectF(origin, QPointF(origin.x() + dx, origin.y() + dy)).normalized())

    def finish_shape(self, item: QGraphicsItem) -> None:
        if isinstance(item, ArrowItem):
            too_small = item.length() < 4
        elif isinstance(item, QGraphicsPathItem):
            box = item.path().boundingRect()
            too_small = box.width() < 2 and box.height() < 2
        else:
            box = item.rect()
            too_small = box.width() < 3 or box.height() < 3
        if too_small:
            self.scene.removeItem(item)
            return
        self.undo_stack.push(AddItemsCommand(self.scene, [item], "drawing"))

    def add_step(self, pos: QPointF) -> StepItem:
        numbers = [item.number for item in self.scene.items() if isinstance(item, StepItem)]
        item = StepItem(max(numbers, default=0) + 1, pos, self.color, self.width)
        self.undo_stack.push(AddItemsCommand(self.scene, [item], "step marker"))
        return item

    def add_text(self, pos: QPointF) -> TextItem:
        item = TextItem(self.color, self.width)
        item.editing_finished.connect(self._text_finished)
        self.scene.addItem(item)
        item.setPos(pos - QPointF(4, item.boundingRect().height() / 2))
        item.start_editing()
        return item

    def _text_finished(self, item: TextItem) -> None:
        empty = not item.toPlainText().strip()
        if not item.committed:
            if empty:
                self.scene.removeItem(item)
            else:
                item.committed = True
                self.undo_stack.push(AddItemsCommand(self.scene, [item], "text"))
        elif empty:
            self.undo_stack.push(RemoveItemsCommand(self.scene, [item], "delete text"))
        else:
            self.undo_stack.resetClean()

    def delete_selected(self) -> None:
        items = self._annotations(selected_only=True)
        if items:
            self.undo_stack.push(RemoveItemsCommand(self.scene, items, "delete"))

    def select_all(self) -> None:
        self.set_tool("select")
        for item in self._annotations():
            item.setSelected(True)

    # ---- zoom

    def zoom(self, factor: float) -> None:
        self._fit_mode = False
        self.canvas.scale(factor, factor)
        self._update_zoom_label()

    def zoom_actual(self) -> None:
        self._fit_mode = False
        self.canvas.resetTransform()
        self._update_zoom_label()

    def zoom_fit(self) -> None:
        """Scale the image to fill the whole canvas width or height, keeping proportions."""
        self._fit_mode = True
        image = self.background.boundingRect()
        space = self.canvas.maximumViewportSize()  # as if there were no scrollbars
        scale = min(space.width() / image.width(), space.height() / image.height())
        scale = math.floor(scale * 1000) / 1000  # never a pixel too big, or scrollbars appear
        self.canvas.setTransform(QTransform.fromScale(scale, scale))
        self.canvas.centerOn(self.background)
        self._update_zoom_label()

    # ---- output

    def render_image(self) -> QImage:
        """The screenshot with all annotations, at the original pixel resolution.

        The see-through parts of a window capture (its shadow and rounded corners) stay see-through.
        """
        self.scene.setFocusItem(None, Qt.FocusReason.OtherFocusReason)
        selected = self.scene.selectedItems()
        self.scene.clearSelection()
        result = QImage(self.image.size(), QImage.Format.Format_ARGB32_Premultiplied)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.scene.render(painter, QRectF(result.rect()), self.background.boundingRect())
        painter.end()
        for item in selected:
            item.setSelected(True)
        if not self.background.pixmap().hasAlphaChannel():  # area and whole-screen captures: no alpha needed
            result = result.convertToFormat(QImage.Format.Format_RGB32)
        result.setDotsPerMeterX(self.image.dotsPerMeterX())
        result.setDotsPerMeterY(self.image.dotsPerMeterY())
        result.setColorSpace(self.image.colorSpace())  # the display's profile, so the colours stay the same
        return result

    def copy_to_clipboard(self) -> None:
        focus = self.scene.focusItem()
        if isinstance(focus, TextItem) and focus.is_editing() and focus.textCursor().hasSelection():
            QGuiApplication.clipboard().setText(focus.textCursor().selectedText())
            return
        if clipboard.copy_image(self.render_image()):
            self.undo_stack.setClean()
            self.statusBar().showMessage("The annotated image was copied to the clipboard.", 4000)
        else:
            self.statusBar().showMessage("Could not copy to the clipboard.", 4000)

    def save_to_file(self) -> bool:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        default = settings.save_folder() / f"Screenshot_{stamp}.png"
        path, selected_filter = QFileDialog.getSaveFileName(
            self, "Save", str(default), "PNG image (*.png);;JPEG image (*.jpg *.jpeg)"
        )
        if not path:
            return False
        if Path(path).suffix.lower() not in (".png", ".jpg", ".jpeg"):
            path += ".jpg" if selected_filter.startswith("JPEG") else ".png"
        image = self.render_image()
        quality = -1  # PNG is lossless: Qt maps "quality" to compression there, and 95 means none at all
        if Path(path).suffix.lower() != ".png":
            image = on_white(image)  # JPEG has no transparency
            quality = 95
        if not image.save(path, quality=quality):
            QMessageBox.warning(self, "Save", f"Could not save to:\n{path}")
            return False
        self.undo_stack.setClean()
        self.statusBar().showMessage(f"Saved: {path}", 5000)
        return True

    def closeEvent(self, event) -> None:
        self.scene.setFocusItem(None, Qt.FocusReason.OtherFocusReason)
        if not self.undo_stack.isClean():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setText("You have not copied or saved your annotations yet.")
            copy_close = box.addButton("Copy and Close", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Close", QMessageBox.ButtonRole.DestructiveRole)
            cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(copy_close)
            box.exec()
            clicked = box.clickedButton()
            if clicked is cancel:
                event.ignore()
                return
            if clicked is copy_close:
                self.copy_to_clipboard()
        self.closed.emit()
        super().closeEvent(event)

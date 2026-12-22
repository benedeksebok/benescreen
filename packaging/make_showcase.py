"""Render a README screenshot: the real editor window, with every tool used on a sample screen.

Usage: .venv/bin/python packaging/make_showcase.py [--theme dashboard|book] [output.png]
       dashboard: an analytics page   → screenshots/BeneScreen screenshot 02.png
       book:      a proofread chapter → screenshots/BeneScreen screenshot.png

The sample screen is drawn in code, so the picture shows no real data. The editor is rendered
off-screen at Retina resolution, then framed with a macOS-style title bar and shadow.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPixmap  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
)

from appinfo import APP_NAME  # noqa: E402

SCALE = 2  # Retina
PAGE_W, PAGE_H = 1000, 600  # the sample screen, in points
TITLE_BAR = 28
CORNER = 10
MARGIN = 50  # room for the shadow

SANS = QFont().family()


def font(size: float, bold: bool = False, family: str = SANS) -> QFont:
    f = QFont(family)
    f.setPixelSize(int(size))
    f.setBold(bold)
    return f


def text(p: QPainter, x: float, y: float, s: str, size: float = 13, color: str = "#1f2933", bold: bool = False):
    p.setFont(font(size, bold))
    p.setPen(QColor(color))
    p.drawText(QPointF(x, y), s)


def card(p: QPainter, rect: QRectF, fill: str = "#ffffff", border: str = "#e3e7ee", radius: float = 10):
    p.setPen(QColor(border))
    p.setBrush(QColor(fill))
    p.drawRoundedRect(rect, radius, radius)


def blank_screen(fill: str) -> tuple[QImage, QPainter]:
    image = QImage(PAGE_W * SCALE, PAGE_H * SCALE, QImage.Format.Format_RGB32)
    image.setDotsPerMeterX(round(72 * SCALE / 0.0254))  # like screencapture on a Retina screen
    image.setDotsPerMeterY(round(72 * SCALE / 0.0254))
    image.fill(QColor(fill))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(SCALE, SCALE)
    return image, p


def helpers(editor):
    """Drawing the way a person would: drag a shape, type a label, click a step marker."""
    from editor import AddItemsCommand, TextItem

    def shape(tool, color, width, points):
        editor.color, editor.width = QColor(color), width
        item = editor.begin_shape(tool, QPointF(*points[0]))
        for point in points[1:]:
            editor.update_shape(item, QPointF(*points[0]), QPointF(*point), False)
        editor.finish_shape(item)

    def label(x, y, s, color, width):
        item = TextItem(QColor(color), width)
        item.setPlainText(s)
        item.committed = True
        item.setPos(x, y)
        editor.undo_stack.push(AddItemsCommand(editor.scene, [item], "text"))

    def step(x, y, color, width=4):
        editor.color, editor.width = QColor(color), width
        editor.add_step(QPointF(x, y))

    return shape, label, step


def finish(editor) -> None:
    """Leave the toolbar the way it looks mid-work: arrow tool, red, 4 pt."""
    import icons

    editor.color, editor.width = QColor("#e53935"), 4
    editor.width_box.setCurrentIndex(2)
    editor.color_buttons.button(0).setChecked(True)
    editor.custom_color_action.setIcon(icons.color_icon(editor.color))
    editor.set_tool("arrow")


# --------------------------------------------------------------------------- theme: dashboard


def dashboard_screen() -> QImage:
    """A made-up analytics page with something worth pointing at, and something to hide."""
    image, p = blank_screen("#f4f6fa")

    # top bar
    p.fillRect(QRectF(0, 0, PAGE_W, 56), QColor("#1b2a41"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#4f8cff"))
    p.drawRoundedRect(QRectF(24, 16, 24, 24), 6, 6)
    text(p, 58, 34, "Northwind Analytics", 16, "#ffffff", bold=True)
    for x, label in ((300, "Dashboard"), (395, "Reports"), (478, "Customers"), (575, "Settings")):
        text(p, x, 34, label, 13, "#ffffff" if label == "Dashboard" else "#9fb0c8", bold=label == "Dashboard")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffb020"))
    p.drawRoundedRect(QRectF(842, 14, 130, 28), 14, 14)
    text(p, 865, 33, "Upgrade plan", 12, "#1b2a41", bold=True)

    # heading
    text(p, 32, 98, "Monthly report – November", 24, "#111827", bold=True)
    text(p, 32, 122, "All workspaces · updated 5 minutes ago", 13, "#6b7280")

    # KPI cards
    kpis = [("Revenue", "$48,200", "+12.4%", "#16a34a"), ("New customers", "1,284", "+3.1%", "#16a34a"),
            ("Churn rate", "2.1%", "−0.4%", "#16a34a")]
    for i, (label, value, delta, color) in enumerate(kpis):
        r = QRectF(32 + i * 205, 142, 190, 92)
        card(p, r)
        text(p, r.x() + 16, r.y() + 28, label, 13, "#6b7280")
        text(p, r.x() + 16, r.y() + 64, value, 26, "#111827", bold=True)
        text(p, r.x() + 132, r.y() + 62, delta, 13, color, bold=True)

    # bar chart
    chart = QRectF(32, 252, 600, 316)
    card(p, chart)
    text(p, chart.x() + 16, chart.y() + 30, "Revenue by month", 15, "#111827", bold=True)
    values = [22, 25, 24, 29, 31, 30, 34, 33, 37, 41, 48, 0]
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    base_y, top_h = chart.bottom() - 38, 210
    for i, (v, m) in enumerate(zip(values, months)):
        x = chart.x() + 34 + i * 47
        h = top_h * v / 50
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4f8cff" if m != "Nov" else "#1f5fd6"))
        if v:
            p.drawRoundedRect(QRectF(x, base_y - h, 28, h), 4, 4)
        text(p, x + 2, base_y + 20, m, 11, "#6b7280")
    p.setPen(QColor("#e3e7ee"))
    p.drawLine(QPointF(chart.x() + 20, base_y), QPointF(chart.right() - 20, base_y))

    # account panel
    panel = QRectF(652, 142, 316, 426)
    card(p, panel)
    text(p, panel.x() + 20, panel.y() + 34, "Account", 17, "#111827", bold=True)
    fields = [("Name", "Jane Doe"), ("Email", "jane.doe@example.com"), ("Card", "4242 4242 4242 4242"),
              ("API key", "sk-live-8f3a91c2d7e04b6a")]
    for i, (label, value) in enumerate(fields):
        y = panel.y() + 70 + i * 66
        text(p, panel.x() + 20, y, label, 12, "#6b7280")
        card(p, QRectF(panel.x() + 20, y + 8, 276, 34), "#f9fafb", "#d8dde6", 7)
        text(p, panel.x() + 32, y + 30, value, 14, "#111827")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1f5fd6"))
    button = QRectF(panel.x() + 20, panel.bottom() - 62, 140, 38)
    p.drawRoundedRect(button, 8, 8)
    text(p, button.x() + 26, button.y() + 24, "Save changes", 14, "#ffffff", bold=True)
    p.end()
    return image


def annotate_dashboard(editor) -> None:
    shape, label, step = helpers(editor)

    # 1 — the record month: rectangle + arrow + text
    shape("rect", "#e53935", 3, [(538, 304), (580, 532)])
    shape("arrow", "#e53935", 4, [(452, 318), (530, 352)])
    label(214, 286, "Best month ever!", "#e53935", 5)

    # 2 — revenue growth: highlighter + ellipse
    shape("highlight", "#fdd835", 4, [(161, 188), (222, 210)])
    shape("ellipse", "#fb8c00", 3, [(38, 175), (234, 233)])

    # 3 — hide the sensitive fields
    shape("pixelate", "#000000", 3, [(674, 289), (946, 318)])
    shape("pixelate", "#000000", 3, [(674, 355), (946, 384)])
    shape("pixelate", "#000000", 3, [(674, 421), (946, 450)])
    label(812, 456, "hidden", "#1e88e5", 2)

    # 4 — the button to press: freehand check mark
    pen = [(812, 524 + 0)]
    for t in range(1, 25):
        pen.append((812 + t * 0.9, 524 + t * 0.9) if t <= 10 else (821 + (t - 10) * 1.9, 533 - (t - 10) * 2.6))
    shape("pen", "#43a047", 5, pen)

    # heading underline, "Upgrade" circled
    shape("line", "#1e88e5", 3, [(32, 108), (334, 108)])
    shape("ellipse", "#43a047", 3, [(830, 6), (986, 50)])

    for x, y, color in ((226, 158, "#e53935"), (594, 296, "#e53935"), (940, 262, "#1e88e5"), (650, 520, "#43a047")):
        step(x, y, color)


# --------------------------------------------------------------------------- theme: book

SERIF = "Georgia"
WORDS: dict[str, QRectF] = {}  # tagged words on the book page, for placing the marks
LINES: list[float] = []  # baseline of each body line

CHAPTERS = ["Arrival", "The Keeper's Log", "Storm Season", "Salt and Iron", "Letters from Shore",
            "The Second Light", "Fog", "What the Tide Left", "The Inspector", "Low Water", "The Last Watch",
            "Elias Was Never Lost"]

# Body text, with the mistakes a proofreader would catch. {tag:text} marks a word to annotate.
PARAGRAPHS = [
    ["The storm arrived just after midnight, exactly as",
     "Mara had predicted. She climbed {dup:the} the spiral stairs",
     "two at a time, her lantern throwing shadows across {typo:teh}",
     "curved stone walls. Below, the sea was a living thing."],
    ["For eleven years her father had kept this light burning,",
     "and in all that time {tense:he never once let it fail}. Tonight",
     "she would not be the first to let it go dark."],
    ["The lens was cold under her fingers. Somewhere far out",
     "in the dark a ship's horn sounded, once, {comma:twice} and then",
     "nothing at all. Mara held her breath and listened."],
]


def draw_tagged(p: QPainter, x: float, y: float, line: str, f: QFont, color: str) -> None:
    """Draw one line of text and remember where its {tag:words} ended up."""
    import re

    metrics = QFontMetricsF(f)
    p.setFont(f)
    p.setPen(QColor(color))
    for part in re.split(r"(\{[a-z]+:[^}]*\})", line):
        tag = None
        if part.startswith("{"):
            tag, part = part[1:-1].split(":", 1)
        p.drawText(QPointF(x, y), part)
        width = metrics.horizontalAdvance(part)
        if tag:
            WORDS[tag] = QRectF(x, y - metrics.ascent(), width, metrics.ascent() + metrics.descent())
        x += width


def book_screen() -> QImage:
    """A manuscript editor with a chapter in proof, and a spoiler in the table of contents."""
    image, p = blank_screen("#e8e3d9")

    # toolbar
    p.fillRect(QRectF(0, 0, PAGE_W, 48), QColor("#faf8f4"))
    p.fillRect(QRectF(0, 48, PAGE_W, 1), QColor("#ddd6c9"))
    text(p, 24, 30, "The Lighthouse Keeper", 15, "#2b2620", bold=True)
    text(p, 214, 30, "Draft 3 · in proof", 13, "#8a8072")
    text(p, 700, 30, "84,312 words", 12, "#8a8072")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e9e1d3"))
    p.drawRoundedRect(QRectF(806, 14, 170, 22), 11, 11)
    p.setBrush(QColor("#c0392b"))
    p.drawEllipse(QPointF(822, 25), 4, 4)
    text(p, 834, 30, "Track changes: on", 12, "#5b5247")

    # table of contents
    p.fillRect(QRectF(0, 49, 220, PAGE_H), QColor("#f3efe7"))
    p.fillRect(QRectF(220, 49, 1, PAGE_H), QColor("#ddd6c9"))
    text(p, 24, 82, "CONTENTS", 11, "#8a8072", bold=True)
    for i, title in enumerate(CHAPTERS):
        y = 112 + i * 38
        if i == 2:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#e4d9c6"))
            p.drawRoundedRect(QRectF(12, y - 20, 196, 30), 6, 6)
        text(p, 24, y, f"{i + 1}", 13, "#a39a8c")
        text(p, 50, y, title, 13, "#2b2620", bold=i == 2)
        if i == len(CHAPTERS) - 1:
            WORDS["spoiler"] = QRectF(46, y - 16, 160, 22)

    # the page, scrolled a little: it runs off the bottom
    page = QRectF(262, 70, 700, PAGE_H)
    for i, alpha in enumerate((18, 10, 5)):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(60, 45, 20, alpha))
        p.drawRect(page.adjusted(-1 - i, -1 - i + 1, 1 + i, 1 + i + 1))
    p.fillRect(page, QColor("#fffdf8"))
    text(p, 312, 118, "CHAPTER THREE", 11, "#a39a8c", bold=True)
    p.setFont(font(32, family=SERIF))
    p.setPen(QColor("#2b2620"))
    p.drawText(QPointF(310, 160), "Storm Season")

    body = font(16.5, family=SERIF)
    y = 206
    for paragraph in PARAGRAPHS:
        for n, line in enumerate(paragraph):
            draw_tagged(p, 312 + (22 if n == 0 and paragraph is not PARAGRAPHS[0] else 0), y, line, body, "#2b2620")
            LINES.append(y)
            y += 28
        y += 10
    p.end()
    return image


def annotate_book(editor) -> None:
    shape, label, step = helpers(editor)
    red, blue, orange, green = "#e53935", "#1e88e5", "#fb8c00", "#43a047"
    note_x = 772  # proofreader's notes go in the right margin

    def note(tag_or_y, s, color, number):
        y = WORDS[tag_or_y].center().y() if isinstance(tag_or_y, str) else tag_or_y
        step(note_x - 6, y, color, 2)
        label(note_x + 10, y - 15, s, color, 2)

    # 1 — repeated word: struck through with the line tool
    dup = WORDS["dup"]
    shape("line", red, 3, [(dup.left() - 2, dup.center().y() + 2), (dup.right() + 2, dup.center().y() + 2)])
    note("dup", "delete", red, 1)

    # 2 — typo: circled, with an arrow from the margin note
    typo = WORDS["typo"].adjusted(-6, -3, 6, 3)
    shape("ellipse", red, 3, [(typo.left(), typo.top()), (typo.right(), typo.bottom())])
    note("typo", "→ the", red, 2)

    # 3 — a sentence to query: highlighter
    tense = WORDS["tense"]
    shape("highlight", "#fdd835", 4, [(tense.left() - 2, tense.top() + 3), (tense.right() + 2, tense.bottom() - 1)])
    note("tense", "had never?", orange, 3)

    # 4 — a paragraph that may belong elsewhere: rectangle
    top, bottom = LINES[-3] - 22, LINES[-1] + 10
    shape("rect", blue, 2, [(302, top), (748, bottom)])
    note(top + 14, "move to ch. 4?", blue, 4)

    # 5 — missing comma: a caret drawn freehand
    comma = WORDS["comma"]
    x, base = comma.right() + 2, comma.bottom() - 2
    caret = [(x - 6, base + 9)] + [(x - 6 + t * 0.6, base + 9 - t * 1.1) for t in range(1, 11)]
    caret += [(x + t * 0.6, base - 2 + t * 1.1) for t in range(1, 11)]
    shape("pen", red, 3, caret)
    note("comma", "insert comma", red, 5)

    # spoiler in the table of contents: pixelated
    spoiler = WORDS["spoiler"]
    shape("pixelate", "#000000", 3, [(spoiler.left(), spoiler.top()), (spoiler.right(), spoiler.bottom())])
    label(74, spoiler.bottom() + 12, "no spoilers!", green, 2)
    shape("arrow", green, 3, [(66, spoiler.bottom() + 30), (82, spoiler.bottom() + 4)])


def framed(content: QPixmap) -> QImage:
    """Add a macOS-style title bar, rounded corners and a drop shadow."""
    ratio = content.devicePixelRatio()
    w = content.width() / ratio
    h = content.height() / ratio + TITLE_BAR

    window = QImage(round(w * ratio), round(h * ratio), QImage.Format.Format_ARGB32_Premultiplied)
    window.setDevicePixelRatio(ratio)
    window.fill(Qt.GlobalColor.transparent)
    p = QPainter(window)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), CORNER, CORNER)
    p.setClipPath(clip)
    p.fillRect(QRectF(0, 0, w, TITLE_BAR), QColor("#2f2f2d"))
    p.fillRect(QRectF(0, TITLE_BAR - 1, w, 1), QColor("#1c1c1b"))
    p.setPen(Qt.PenStyle.NoPen)
    for i, color in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(18 + i * 20, TITLE_BAR / 2), 6, 6)
    p.setFont(font(13, bold=True))
    p.setPen(QColor("#d6d3c9"))
    p.drawText(QRectF(0, 0, w, TITLE_BAR), Qt.AlignmentFlag.AlignCenter, APP_NAME)
    p.drawPixmap(QPointF(0, TITLE_BAR), content)
    p.setClipping(False)
    p.setPen(QColor(255, 255, 255, 40))  # thin light edge, like a dark-mode window
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), CORNER, CORNER)
    p.end()

    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(window))
    shadow = QGraphicsDropShadowEffect()
    shadow.setBlurRadius(60)
    shadow.setOffset(0, 18)
    shadow.setColor(QColor(0, 0, 0, 120))
    item.setGraphicsEffect(shadow)
    scene.addItem(item)

    out = QImage(round((w + 2 * MARGIN) * ratio), round((h + 2 * MARGIN) * ratio), QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    source = QRectF(-MARGIN, -MARGIN, w + 2 * MARGIN, h + 2 * MARGIN)  # points: the pixmap has DPR 2
    scene.render(p, QRectF(out.rect()), source)
    p.end()
    out.setDotsPerMeterX(round(72 * ratio / 0.0254))
    out.setDotsPerMeterY(round(72 * ratio / 0.0254))
    return out


THEMES = {
    "dashboard": (dashboard_screen, annotate_dashboard, f"{APP_NAME} screenshot 02.png"),
    "book": (book_screen, annotate_book, f"{APP_NAME} screenshot.png"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--theme", choices=THEMES, default="dashboard")
    parser.add_argument("output", nargs="?", type=Path)
    args = parser.parse_args()
    make_screen, annotate, filename = THEMES[args.theme]
    output = args.output or ROOT / "screenshots" / filename
    app = QApplication(sys.argv[:1])
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    from editor import EditorWindow

    editor = EditorWindow(make_screen(), device_pixel_ratio=SCALE)
    editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    editor.resize(PAGE_W + 52, PAGE_H + 86)
    annotate(editor)
    finish(editor)
    editor.show()
    for _ in range(5):
        app.processEvents()
    editor.zoom_actual()
    editor.canvas.centerOn(editor.background)
    app.processEvents()

    content = editor.grab()
    if content.devicePixelRatio() < SCALE:  # non-Retina display: render at 2× anyway
        content = QPixmap(editor.size() * SCALE)
        content.setDevicePixelRatio(SCALE)
        editor.render(content)
    image = framed(content)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(output)):
        sys.exit(f"Could not write {output}")
    print(f"✓ {output}  ({image.width()}×{image.height()} px)")
    editor.undo_stack.setClean()
    editor.close()


if __name__ == "__main__":
    main()

"""Put images on the macOS clipboard.

PNG bytes go straight to NSPasteboard, together with a TIFF copy for older
apps. Unlike QClipboard.setImage this keeps the PNG's DPI, so a Retina capture
pastes at its on-screen size instead of double size.
"""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QGuiApplication, QImage


def qimage_to_png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data.data())


def copy_png(data: bytes, pasteboard=None) -> bool:
    """Copy PNG bytes to the clipboard. Returns True on success."""
    try:
        import objc
        from AppKit import NSBitmapImageRep, NSPasteboard, NSPasteboardTypePNG, NSPasteboardTypeTIFF
        from Foundation import NSData
    except ImportError:
        image = QImage.fromData(data, "PNG")
        QGuiApplication.clipboard().setImage(image)
        return not image.isNull()

    with objc.autorelease_pool():  # the decoded bitmap and the TIFF are full-size: free them now
        pb = pasteboard or NSPasteboard.generalPasteboard()
        ns_data = NSData.dataWithBytes_length_(data, len(data))
        rep = NSBitmapImageRep.imageRepWithData_(ns_data)
        pb.clearContents()
        pb.declareTypes_owner_([NSPasteboardTypePNG, NSPasteboardTypeTIFF], None)
        ok = bool(pb.setData_forType_(ns_data, NSPasteboardTypePNG))
        if rep is not None:
            pb.setData_forType_(rep.TIFFRepresentation(), NSPasteboardTypeTIFF)
    return ok


def copy_image(image: QImage, pasteboard=None) -> bool:
    return copy_png(qimage_to_png(image), pasteboard)

# PyInstaller spec for BeneScreen.app – run through build_app.sh.
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from appinfo import APP_NAME, COPYRIGHT, VERSION  # noqa: E402

a = Analysis(
    [os.path.join(ROOT, "benescreen.py")],
    pathex=[ROOT],
    hiddenimports=["AppKit", "Foundation", "Quartz", "ScreenCaptureKit", "ServiceManagement", "objc"],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    argv_emulation=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME)

app = BUNDLE(
    coll,
    name=f"{APP_NAME}.app",
    icon=os.path.join(ROOT, "build", f"{APP_NAME}.icns"),
    bundle_identifier="local.benescreen",
    version=VERSION,
    info_plist={
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSUIElement": True,  # starts without a Dock icon; benescreen.py shows it while an editor is open
        "LSMinimumSystemVersion": "14.4",  # the bundled Qt needs it
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": COPYRIGHT,
    },
)

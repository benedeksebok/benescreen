# BeneScreen

Screenshot and annotation tool for macOS.

[Download for macOS (BeneScreen.dmg)](https://github.com/benedeksebok/benescreen/releases)


Press **fn+F1** and select an area with the mouse. The image goes **straight to the clipboard**, and an editor opens where you can mark it up with arrows, frames, numbered step markers, a highlighter and text, or hide sensitive data by pixelating it.

![The BeneScreen editor window on a book chapter in proof: a struck-out repeated word, a circled typo, a highlighted sentence, a boxed paragraph, a freehand caret for a missing comma, numbered margin notes and a pixelated chapter title in the table of contents](screenshots/BeneScreen%20screenshot%2001.png)

The same tools work just as well on a dashboard: point out the numbers that matter and hide personal data.

![The BeneScreen editor window on a sample dashboard: arrow, line, rectangle, ellipse, freehand check mark, highlighter, text, numbered step markers and pixelated personal data](screenshots/BeneScreen%20screenshot%2002.png)

## Features

- **Global hotkey:** fn+F1 from any app.
- **Mouse selection** with macOS's own screenshot tool. Works on every display and at Retina resolution.
- **Automatic copy to the clipboard** after the selection, at the correct Retina size.
- **Editor window** at 100% view, with these tools:
  - arrow and line;
  - rectangle and ellipse;
  - freehand pen and highlighter;
  - text;
  - numbered step marker;
  - pixelate.
- **Color and width:** 7 preset colors plus any custom color, adjustable width. Can be changed later on selected items.
- **Dark interface**, even in macOS light mode.
- **Undo and redo**, moving and deleting items.
- **Zoom:** buttons in the bottom-right corner (−, +, 100%, Fit) and keyboard shortcuts.
- **Output:** copy to the clipboard (⌘C), save as PNG or JPEG (⌘S).
- **Settings:** menu bar icon › Settings… (or ⌘, while an editor is open). Set the default save folder there: the Save dialog opens in it; until you pick one, it is the Desktop.
- **Menu bar app:** the Dock icon only shows while an editor window is open; clicking it brings the windows to the front. Open at Login toggle.
- **About** dialog with the app name and version.
- **Standalone `BeneScreen.app` in a `.dmg`** with a single command.

## Requirements

- macOS 14.4 or later
- Apple silicon for the downloadable BeneScreen.dmg
- Python 3 (tested with 3.14)
- Dependencies: PySide6 and PyObjC (Quartz, ServiceManagement). See [requirements.txt](requirements.txt).

## Install and run

```sh
git clone https://github.com/benedeksebok/benescreen.git BeneScreen
cd BeneScreen
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python benescreen.py
```

You can also double-click `BeneScreen.command`. On the first run it creates the `.venv` folder and installs the dependencies by itself.

```sh
.venv/bin/python benescreen.py          # menu bar icon, waits for fn+F1
.venv/bin/python benescreen.py --once   # one screenshot right away, quits when the editor closes
```

## Permissions

On first launch macOS asks for two permissions. Both are under System Settings › Privacy & Security.

| Permission | Needed for |
|---|---|
| **Input Monitoring** | the fn+F1 hotkey |
| **Screen & System Audio Recording** | taking the screenshot |

Grant the permission to the app that BeneScreen runs from:
- as a script, to Terminal (or iTerm, VS Code…);
- as an app, to **BeneScreen** itself.

The hotkey starts working by itself a few seconds after the permission is granted. After granting Screen Recording, restart BeneScreen. If a screenshot fails, BeneScreen tells you and offers to open the setting.

## Usage

### Selection

- **Drag:** select an area
- **Space:** a whole window
- **Esc:** cancel

### Editor tools

| Tool | Key | Notes |
|---|---|---|
| Select / Move | V | move items, ⌫ deletes |
| Arrow | A | Shift: 45° steps |
| Line | L | Shift: 45° steps |
| Rectangle | R | Shift: square |
| Ellipse | E | Shift: circle |
| Freehand Pen | P | |
| Highlighter | H | marker effect, the text underneath stays readable |
| Text | T | click and type; double-click to edit again |
| Step Marker | N | click for a numbered circle (1, 2, 3…); the number's color adapts to the circle's color |
| Pixelate | X | hides sensitive data; the block size follows the width |

**Color** and **width** are set in the top bar. If items are selected, the change applies to them too.

**Pixelate** covers text with blocks. Small blocks can sometimes be reversed to recover the text, so choose a larger width for sensitive data. If you drag the pixelate rectangle elsewhere, it always hides whatever is underneath it.

### Keyboard shortcuts

| Command | Key |
|---|---|
| Copy annotated image | ⌘C |
| Save as PNG / JPEG | ⌘S |
| Undo / redo | ⌘Z / ⇧⌘Z |
| Zoom in / out | ⌘+ / ⌘− |
| Actual size (100%) | ⌘0 |
| Fit to window | ⌘9 |
| Select all items | ⌘A |
| Close (asks if there are uncopied changes) | ⌘W |

Zoom can also be set with the buttons in the editor's bottom-right corner. **Fit** scales the image to the full width or height and keeps following the window when it is resized.

> **Important:** the image copied to the clipboard on selection is **raw**, without annotations or pixelation. After editing, copy it again with ⌘C, especially if you pixelated something.

### fn+F1

By default F1 controls brightness and fn+F1 sends the real F1 key: that is what BeneScreen listens for. If you set F1, F2 etc. to work as standard function keys in Keyboard settings, F1 alone starts it too.

## Building the macOS app (BeneScreen.dmg)

```sh
./build_app.sh            # builds dist/BeneScreen.dmg
./build_app.sh --install  # builds it and also copies the app to the Applications folder
```

The script uses PyInstaller to build a standalone app with its own icon and a local (ad-hoc) signature, then packs it into a disk image with an Applications shortcut, so it can be installed by dragging. The disk image window has a background picture with the app, an arrow and the Applications folder ([packaging/make_dmg.sh](packaging/make_dmg.sh)); Finder arranges it during the build, so the first time macOS asks whether the terminal may control Finder: allow it. The version number is set in [appinfo.py](appinfo.py).

The two screenshots at the top of this README are generated from the real editor: `.venv/bin/python packaging/make_showcase.py --theme book` makes the book chapter, without `--theme` you get the dashboard.

- The app runs as a **menu bar app**; it only has a Dock icon while an editor window is open. No Terminal needed.
- **Open at Login:** toggle it in the menu bar icon's menu. It uses macOS Login Items, so it is only available in BeneScreen.app.
- **After a rebuild** macOS treats it as a new app, so the permissions have to be granted again. Remove the old BeneScreen entry in Settings (−), then allow it again.
- **On another Mac**, open it the first time with right-click › Open. The app has no Apple developer certificate.

## Project layout

| File | Contents |
|---|---|
| [benescreen.py](benescreen.py) | entry point: menu bar icon, hotkey, screenshot, clipboard, About dialog |
| [appinfo.py](appinfo.py) | app name, version and copyright |
| [editor.py](editor.py) | editor window and drawing tools |
| [hotkey.py](hotkey.py) | global hotkey (Quartz event tap) |
| [clipboard.py](clipboard.py) | image to the clipboard, keeping the Retina resolution |
| [permissions.py](permissions.py) | macOS privacy permission checks |
| [loginitem.py](loginitem.py) | Open at Login (SMAppService) |
| [icons.py](icons.py) | icons drawn in code, including the app icon |
| [settings.py](settings.py) | saved user settings (default save folder) |
| [settings_dialog.py](settings_dialog.py) | the Settings window |
| [build_app.sh](build_app.sh) | builds BeneScreen.app and packs it into a .dmg |
| [packaging/](packaging/) | PyInstaller spec, the app icon exporter, the README screenshot generator and the disk image window design |
| [BeneScreen.command](BeneScreen.command) | start with a double-click |

© Benedek Sebők

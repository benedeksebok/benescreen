#!/bin/zsh
# Builds dist/BeneScreen.dmg. Usage: ./build_app.sh [--install]   (--install also copies the app to /Applications)
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install -q -r requirements.txt pyinstaller

APP_NAME=$(.venv/bin/python -c 'import appinfo; print(appinfo.APP_NAME)')
DMG="dist/${APP_NAME}.dmg"

echo "› Building the icon…"
rm -rf build/BeneScreen.iconset
mkdir -p build
.venv/bin/python packaging/make_icon.py build/BeneScreen.iconset
iconutil -c icns build/BeneScreen.iconset -o build/BeneScreen.icns

echo "› Building the app…"
.venv/bin/pyinstaller --noconfirm --clean --log-level WARN \
  --distpath dist --workpath build/pyinstaller packaging/BeneScreen.spec

# Ad-hoc signature for the whole bundle, so macOS can remember its permissions.
codesign --force --deep --sign - "dist/${APP_NAME}.app"

echo "› Building the disk image…"
# The window gets a background picture with the app, an arrow and the Applications shortcut.
packaging/make_dmg.sh "dist/${APP_NAME}.app" "$DMG" "$APP_NAME" "Screenshot and annotation tool for macOS"

echo "✓ Done: $(pwd)/$DMG"

if [[ "${1:-}" == "--install" ]]; then
  osascript -e "quit app \"$APP_NAME\"" 2>/dev/null || true
  rm -rf "/Applications/${APP_NAME}.app"
  cp -R "dist/${APP_NAME}.app" /Applications/
  echo "✓ Installed: /Applications/${APP_NAME}.app"
fi

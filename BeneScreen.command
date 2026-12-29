#!/bin/zsh
# Double-click to start BeneScreen (it opens in Terminal; closing that window quits BeneScreen).
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "First run: installing dependencies…"
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || exit 1
elif ! .venv/bin/python -c 'import ScreenCaptureKit' 2>/dev/null; then
  echo "Installing new dependencies…"  # a .venv made by an older version
  .venv/bin/pip install -q -r requirements.txt || exit 1
fi
exec .venv/bin/python benescreen.py "$@"

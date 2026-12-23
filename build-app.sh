#!/bin/bash
# Builds Ridegears.app on this Mac, puts it in ~/Applications and opens it.
# With --build-only it stops after building and leaves the app in dist/.
set -euo pipefail
cd "$(dirname "$0")"
[ "$(uname)" = Darwin ] || { echo "Run this on a Mac."; exit 1; }
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  echo "Python 3.9 or newer is needed. Run: xcode-select --install"; exit 1
fi
if [ "${1:-}" != --build-only ] && pgrep -f 'ridegears.py|Ridegears.app/Contents/MacOS' >/dev/null; then
  echo "Ridegears is still running. Quit it first (q in Terminal, or Cmd+Q), then run this again."; exit 1
fi
echo "1/3 Getting the building blocks..."
[ -x .venv-app/bin/python ] || python3 -m venv .venv-app
.venv-app/bin/python -m pip install --quiet --upgrade pip
.venv-app/bin/python -m pip install --quiet bleak pywebview pyinstaller
echo "2/3 Building the app..."
if ! .venv-app/bin/python -m PyInstaller --noconfirm --clean --log-level WARN Ridegears.spec >build.log 2>&1; then
  tail -30 build.log; echo "Build failed. The full output is in $(pwd)/build.log"; exit 1
fi
if [ "${1:-}" = --build-only ]; then echo "Built dist/Ridegears.app"; exit 0; fi
echo "3/3 Installing in ~/Applications..."
mkdir -p ~/Applications
rm -rf ~/Applications/Ridegears.app
ditto dist/Ridegears.app ~/Applications/Ridegears.app
rm -rf build dist
# every build counts as a new app to macOS, so have it ask for Bluetooth afresh
tccutil reset BluetoothAlways local.ridegears >/dev/null 2>&1 || true
open ~/Applications/Ridegears.app
echo "Done. Ridegears is in ~/Applications; drag it to the Dock to keep it handy."

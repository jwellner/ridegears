#!/bin/bash
# Sets up on first run, then starts. Extra options are passed on, e.g. ./start.sh --chainring 42 --cog 14
set -e
cd "$(dirname "$0")"
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  echo "Python 3.9 or newer is needed. Run: xcode-select --install"; exit 1
fi
if [ ! -f .venv/ready ]; then
  echo "First run: installing the Bluetooth library..."
  python3 -m venv .venv
  .venv/bin/pip install --quiet bleak
  touch .venv/ready
fi
exec caffeinate -i .venv/bin/python ridegears.py "$@"

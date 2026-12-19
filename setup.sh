#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  # Apple's system Python works with the pinned dependency set on macOS.
  if [ "$(uname -s)" = Darwin ] && [ -x /usr/bin/python3 ]; then
    /usr/bin/python3 -m venv .venv
  else
    python3 -m venv .venv
  fi
fi
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python scripts/bootstrap_tools.py --with-validation
npm --prefix frontend ci
npm --prefix frontend run build
echo 'Ready. Start with: .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8787'
echo 'On macOS, you can also double-click start.command.'

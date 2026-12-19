#!/bin/zsh
set -e
cd "${0:A:h}"
if [[ ! -x .venv/bin/python || ! -f frontend/dist/index.html ]]; then
  echo 'Run ./setup.sh first to install Iqra.'
  exit 1
fi
if .venv/bin/python -c 'import json,urllib.request; assert json.load(urllib.request.urlopen("http://127.0.0.1:8787/api/health",timeout=2)).get("app") in ("Iqra", "Folio")' 2>/dev/null; then
  echo 'Iqra is already running. Opening your library.'
  open http://127.0.0.1:8787
  exit 0
fi
echo 'Iqra is opening at http://127.0.0.1:8787'
(sleep 2; open http://127.0.0.1:8787) &
exec .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8787

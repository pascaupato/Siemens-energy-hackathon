#!/usr/bin/env bash
# One command to run the Field Safety Assistant server:   ./start.sh
#   - creates .venv (first run) and installs requirements.txt into it
#   - picks a free port from 8000 up (PORT=... to force one)
#   - FSA_KEYS is used if you set it; otherwise server.py prints the keys saved in keys.local.json (git-ignored)
#   - prints the local and the Wi-Fi (LAN) address to open on a phone
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || { echo "Needs Python 3.10+ ($PY not found)"; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "== First run: creating .venv and installing requirements.txt"
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
fi

port_busy() { .venv/bin/python - "$1" <<'PYEOF'
import socket, sys
s = socket.socket()
try:
    s.bind(("0.0.0.0", int(sys.argv[1])))
except OSError:
    sys.exit(0)      # busy
finally:
    s.close()
sys.exit(1)          # free
PYEOF
}
if [ -n "${PORT:-}" ]; then
  port_busy "$PORT" && { echo "Port $PORT is already in use. Stop the other server or unset PORT."; exit 1; }
else
  PORT=8000
  while port_busy "$PORT"; do echo "Port $PORT is busy, trying $((PORT + 1))"; PORT=$((PORT + 1)); done
fi
export PORT PYTHONUNBUFFERED=1   # keys and URLs show up at once, also when the output goes to a log

LAN="$(ipconfig getifaddr en0 2>/dev/null || true)"
[ -z "$LAN" ] && LAN="$(ipconfig getifaddr en1 2>/dev/null || true)"
[ -z "$LAN" ] && LAN="$( (hostname -I 2>/dev/null || true) | awk '{print $1}')"
echo "== Field Safety Assistant"
echo "   On this computer: http://localhost:$PORT/"
[ -n "$LAN" ] && echo "   On a phone (same Wi-Fi): http://$LAN:$PORT/"
[ -n "${FSA_KEYS:-}" ] && echo "   Keys: from FSA_KEYS" || echo "   Keys: keys.local.json (created on first run, not in git)"
exec .venv/bin/python server.py

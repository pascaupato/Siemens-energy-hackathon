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
export FSA_DEMO_LOGIN="${FSA_DEMO_LOGIN:-1}"   # demo: after the site manager's key once, switch user with one tap; 0 = off
export PORT PYTHONUNBUFFERED=1   # keys and URLs show up at once, also when the output goes to a log

LAN="$(ipconfig getifaddr en0 2>/dev/null || true)"
[ -z "$LAN" ] && LAN="$(ipconfig getifaddr en1 2>/dev/null || true)"
[ -z "$LAN" ] && LAN="$( (hostname -I 2>/dev/null || true) | awk '{print $1}')"
echo "== Field Safety Assistant"
echo "   On this computer: http://localhost:$PORT/"
[ -n "$LAN" ] && echo "   On a phone (same Wi-Fi): http://$LAN:$PORT/"
[ -n "${FSA_KEYS:-}" ] && echo "   Keys: from FSA_KEYS" || echo "   Keys: keys.local.json (created on first run, not in git)"
# AI for /api/chat and /api/explain: the demo runs on a LOCAL model, Ollama (on this computer, or an ssh tunnel to a
# GPU box) when it answers on OLLAMA_BASE_URL. Cloud keys (GROQ_/ANTHROPIC_/OPENAI_API_KEY) are optional and win if set. OLLAMA_MODEL picks the model: default qwen2.5:7b-instruct if Ollama has it,
# otherwise the largest one it has.
OLLAMA_URL="${OLLAMA_BASE_URL:-http://localhost:11434/v1}"
if [ -n "${GROQ_API_KEY:-}${ANTHROPIC_API_KEY:-}${OPENAI_API_KEY:-}" ]; then
  echo "   AI: cloud key set (${AI_PROVIDER:-first configured})"
elif curl -s -m 2 "${OLLAMA_URL%/v1}/api/tags" >/dev/null 2>&1; then
  if [ -z "${OLLAMA_MODEL:-}" ]; then
    OLLAMA_MODEL="$(curl -s -m 2 "${OLLAMA_URL%/v1}/api/tags" | .venv/bin/python -c 'import json,sys; m=json.load(sys.stdin).get("models") or []; n=[x["name"] for x in m]; print("qwen2.5:7b-instruct" if "qwen2.5:7b-instruct" in n else (max(m, key=lambda x: x.get("size", 0))["name"] if m else ""))')"
  fi
  if [ -n "$OLLAMA_MODEL" ]; then export OLLAMA_MODEL; echo "   AI: ollama/$OLLAMA_MODEL ($OLLAMA_URL)"
  else echo "   !! WARNING: Ollama answers but has no model: ollama pull qwen2.5:7b-instruct"; fi
else
  echo ""
  echo "   !! WARNING: Ollama is not running at ${OLLAMA_URL%/v1}: the server AI is OFF (the phone still answers with its rules)."
  echo "   !! Start it, then run ./start.sh again:"
  echo "   !!   OLLAMA_NUM_PARALLEL=4 OLLAMA_KEEP_ALIVE=30m ollama serve      (first time: ollama pull qwen2.5:7b-instruct)"
  echo ""
fi
exec .venv/bin/python server.py

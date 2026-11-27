"""
Demo server (standard library only).

  python server.py                 → http://localhost:8000  (phone app)   http://localhost:8000/ground.html  (control room)
                                     http://localhost:8000/eval.html  (agent stress test on this computer's GPU)
  GROQ_API_KEY=... python server.py  → also enables the cloud understanding path (/api/intent). The key stays here, never on the phone.

Endpoints
  POST /api/intent   {text, system, schema}  → one tool call as JSON (cloud LLM, used only when the phone has signal)
  POST /api/event    phone → ground events (job start, alerts, "I'm down", reports, escalations)
  GET  /api/events?since=N                    ground view polls this
  GET  /api/pack?lat=&lon=&now=               rebuild the forecast pack from the organisers' API (needs internet)
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "app")
EVENTS: list[dict] = []
LOCK = threading.Lock()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")


def groq_intent(body: dict) -> dict | None:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return None
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps({
            "model": GROQ_MODEL, "temperature": 0, "max_tokens": 150,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": body.get("system", "") + "\nJSON keys: tool, task, day, time, hours, hazard, lang."},
                         {"role": "user", "content": body.get("text", "")}],
        }).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        out = json.load(r)
    return json.loads(out["choices"][0]["message"]["content"])


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=APP, **k)

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            sys.stderr.write("%s\n" % (fmt % args))

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_POST(self):
        u = urlparse(self.path)
        if u.path.endswith("/api/event"):
            ev = self._body()
            ev["server_at"] = time.time()
            with LOCK:
                EVENTS.append(ev)
            return self._json(200, {"ok": True})
        if u.path.endswith("/api/intent"):
            try:
                it = groq_intent(self._body())
            except Exception as e:  # noqa: BLE001 — the phone falls back to on-device understanding
                return self._json(502, {"error": str(e)})
            return self._json(200, it or {"tool": None, "note": "no cloud model configured"})
        self._json(404, {"error": "not found"})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path.endswith("/api/events"):
            since = int(parse_qs(u.query).get("since", ["0"])[0])
            with LOCK:
                return self._json(200, {"events": EVENTS[since:], "next": len(EVENTS)})
        if u.path.endswith("/api/pack"):
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            sys.path.insert(0, ROOT)
            from build_pack import build
            try:
                pack, out, _ = build(float(q.get("lat", 52.27)), float(q.get("lon", 8.444)), q.get("name", "Wind farm"),
                                     q.get("now", "2025-06-04 06:00"), int(q.get("days", 10)))
                return self._json(200, pack)
            except Exception as e:  # noqa: BLE001
                return self._json(502, {"error": str(e)})
        return super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", sys.argv[1] if len(sys.argv) > 1 else 8000))
    print(f"Phone app      http://localhost:{port}/\nGround control http://localhost:{port}/ground.html\nAgent eval     http://localhost:{port}/eval.html")
    print("Cloud understanding:", "ON (" + GROQ_MODEL + ")" if os.environ.get("GROQ_API_KEY") else "off (set GROQ_API_KEY to enable)")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()

"""
Demo server (standard library only).

  python server.py                 → http://localhost:8000  (phone app)   http://localhost:8000/ground.html  (control room)
                                     http://localhost:8000/eval.html  (agent stress test on this computer's GPU)
  GROQ_API_KEY=... python server.py  → also enables the cloud understanding path (/api/intent). The key stays here, never on the phone.

Access keys (header X-FSA-Key) — one key per person, so the server knows who is talking:
  technicians ana, ben, carla, david → may send their own events and receive calls addressed to them
  manager                            → sees every event (ground control) and may call technicians
  Keys come from FSA_KEYS="ana=...,ben=...,manager=..." or keys.local.json (git-ignored). If neither exists,
  random keys are generated on first start, saved to keys.local.json and printed here. Never commit them.
  This is a demo gate (shared secrets over plain HTTP), not real authentication: use HTTPS + proper login in production.

Endpoints (all need a key; static files do not, so the app still opens offline)
  GET  /api/me                              → {id, name, role}
  POST /api/intent   {text, system, schema}  → one tool call as JSON (cloud LLM, used only when the phone has signal)
  POST /api/event    phone → ground events (job start, alerts, "I'm down", reports, escalations)
  GET  /api/events?since=N                    ground view polls this
  GET  /api/pack?lat=&lon=&now=&pack=name      rebuild the forecast pack from the organisers' API (needs internet)
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "app")
EVENTS: list[dict] = []
DROPPED = 0                 # events removed from the front; offsets (since/next) stay absolute
MAX_EVENTS = int(os.environ.get("FSA_MAX_EVENTS", 500))
MAX_BODY = int(os.environ.get("FSA_MAX_BODY", 16 * 1024))
LOCK = threading.Lock()
KEYS_FILE = os.path.join(ROOT, "keys.local.json")
PEOPLE = {"ana": ("Ana", "tech"), "ben": ("Ben", "tech"), "carla": ("Carla", "tech"), "david": ("David", "tech"),
          "manager": ("Site manager", "manager")}
PACK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")   # a pack name, never a path
RESERVED_PACKS = {"index"}                                   # app/packs/index.json is the scenario list
MANAGER_ONLY = {"call"}     # event types only ground control may send


def load_keys() -> dict[str, str]:
    """Return {key: person_id}. Order: FSA_KEYS env → keys.local.json → generate and save."""
    env = os.environ.get("FSA_KEYS")
    if env:
        pairs = dict(p.split("=", 1) for p in env.split(",") if "=" in p)
    elif os.path.exists(KEYS_FILE):
        with open(KEYS_FILE) as f:
            pairs = json.load(f)
    else:
        pairs = {pid: secrets.token_urlsafe(6) for pid in PEOPLE}
        with open(KEYS_FILE, "w") as f:
            json.dump(pairs, f, indent=1)
    return {k.strip(): pid.strip() for pid, k in pairs.items() if pid.strip() in PEOPLE and k.strip()}


KEYS = load_keys()


def who(key: str | None) -> dict | None:
    if not key:
        return None
    for k, pid in KEYS.items():
        if hmac.compare_digest(k.encode(), key.encode()):
            name, role = PEOPLE[pid]
            return {"id": pid, "name": name, "role": role}
    return None


def official_packs() -> set[str]:
    try:
        with open(os.path.join(APP, "packs", "index.json"), encoding="utf-8") as f:
            return {s["id"] for s in json.load(f)["scenarios"]}
    except (OSError, ValueError, KeyError):
        return set()


def pack_name(raw: str) -> str:
    """A valid name for a rebuilt pack, or BadRequest(400): no paths, not the scenario list, not an official scenario."""
    if not PACK_NAME.fullmatch(raw or ""):
        raise BadRequest(400, "pack must match [A-Za-z0-9][A-Za-z0-9_-]{0,63}")
    if raw.lower() in {r.lower() for r in RESERVED_PACKS} or raw.lower() in {o.lower() for o in official_packs()}:
        raise BadRequest(400, "that pack name is reserved")
    return raw


class BadRequest(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code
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
        if args and "/api/" in str(args[0]):
            sys.stderr.write("%s\n" % (fmt % args))

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise BadRequest(400, "bad Content-Length")
        if n > MAX_BODY:
            raise BadRequest(413, f"body over {MAX_BODY} bytes")
        raw = self.rfile.read(n) if n > 0 else b""
        try:
            obj = json.loads(raw or b"{}")
        except (ValueError, UnicodeDecodeError):
            raise BadRequest(400, "body is not valid JSON")
        if not isinstance(obj, dict):
            raise BadRequest(400, "body must be a JSON object")
        return obj

    def _user(self):
        """The person behind the X-FSA-Key header, or None after sending 401."""
        u = who(self.headers.get("X-FSA-Key"))
        if not u:
            self.close_connection = True   # do not read an unauthenticated body
            self._json(401, {"error": "missing or wrong X-FSA-Key"})
        return u

    def do_POST(self):
        global DROPPED
        u = urlparse(self.path)
        if not u.path.startswith("/api/"):
            return self._json(404, {"error": "not found"})
        user = self._user()
        if not user:
            return
        try:
            body = self._body()
        except BadRequest as e:
            self.close_connection = True
            return self._json(e.code, {"error": str(e)})
        if u.path.endswith("/api/event"):
            if body.get("type") in MANAGER_ONLY and user["role"] != "manager":
                return self._json(403, {"error": "only the site manager can send " + str(body.get("type"))})
            body["from"] = user["id"]            # the server says who sent it: nobody can post as someone else
            body["from_name"] = user["name"]
            body["role"] = user["role"]
            body["server_at"] = time.time()
            with LOCK:
                EVENTS.append(body)
                if len(EVENTS) > MAX_EVENTS:     # keep the newest; offsets stay absolute so pollers never re-read or skip
                    cut = len(EVENTS) - MAX_EVENTS
                    del EVENTS[:cut]
                    DROPPED += cut
            return self._json(200, {"ok": True})
        if u.path.endswith("/api/intent"):
            try:
                it = groq_intent(body)
            except Exception as e:  # noqa: BLE001 — the phone falls back to on-device understanding
                return self._json(502, {"error": str(e)})
            return self._json(200, it or {"tool": None, "note": "no cloud model configured"})
        self._json(404, {"error": "not found"})

    def do_GET(self):
        u = urlparse(self.path)
        if not u.path.startswith("/api/"):
            return super().do_GET()
        user = self._user()
        if not user:
            return
        if u.path.endswith("/api/me"):
            return self._json(200, user)
        if u.path.endswith("/api/events"):
            try:
                since = max(0, int(parse_qs(u.query).get("since", ["0"])[0]))
            except ValueError:
                return self._json(400, {"error": "since must be a number"})
            with LOCK:
                start = max(since, DROPPED)
                evs = EVENTS[start - DROPPED:]
                nxt = DROPPED + len(EVENTS)
            if user["role"] != "manager":        # a technician only gets what is addressed to them (calls)
                evs = [e for e in evs if e.get("to") == user["id"]]
            return self._json(200, {"events": evs, "next": nxt, "missed": start > since})
        if u.path.endswith("/api/pack"):
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                name = pack_name(q.get("pack", "live"))
            except BadRequest as e:
                return self._json(e.code, {"error": str(e)})
            sys.path.insert(0, ROOT)
            from build_pack import build
            try:   # never app/pack.json (the static demo pack): only app/packs/<name>.json
                pack, out, _ = build(float(q.get("lat", 52.27)), float(q.get("lon", 8.444)), q.get("name", "Wind farm"),
                                     q.get("now", "2025-06-04 06:00"), int(q.get("days", 10)),
                                     out=os.path.join(APP, "packs", name + ".json"))
                return self._json(200, pack)
            except Exception as e:  # noqa: BLE001
                return self._json(502, {"error": str(e)})
        return self._json(404, {"error": "not found"})

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", sys.argv[1] if len(sys.argv) > 1 else 8000))
    print(f"Phone app      http://localhost:{port}/\nGround control http://localhost:{port}/ground.html\nAgent eval     http://localhost:{port}/eval.html")
    if not os.environ.get("FSA_KEYS"):
        print(f"Access keys (from {os.path.basename(KEYS_FILE)}, not in git):")
        for k, pid in KEYS.items():
            print(f"  {PEOPLE[pid][0]:<13} {PEOPLE[pid][1]:<8} {k}")
    print("Cloud understanding:", "ON (" + GROQ_MODEL + ")" if os.environ.get("GROQ_API_KEY") else "off (set GROQ_API_KEY to enable)")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()

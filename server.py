"""
Demo server (standard library only).

  python server.py                 → http://localhost:8000  (phone app)   http://localhost:8000/ground.html  (control room)
                                     http://localhost:8000/eval.html  (agent stress test on this computer's GPU)
  GROQ_API_KEY=... python server.py  → also enables the cloud understanding path (/api/intent). The key stays here, never on the phone.
  ANTHROPIC_API_KEY / GROQ_API_KEY / OPENAI_API_KEY → the server agent (/api/chat, ai/agent.py) uses the model of the
                                     key that is set (FSA_AGENT_PROVIDER picks one if several are). See ai/providers.py.

Access keys (header X-FSA-Key) — one key per person, so the server knows who is talking:
  technicians ana, ben, carla, david → may send their own events and receive calls addressed to them
  manager                            → sees every event (ground control) and may call technicians
  Keys come from FSA_KEYS="ana=...,ben=...,manager=..." or keys.local.json (git-ignored). If neither exists,
  random keys are generated on first start, saved to keys.local.json and printed here. Never commit them.
  This is a demo gate (shared secrets over plain HTTP), not real authentication: use HTTPS + proper login in production.

Endpoints (all need a key except /api/health; static files do not, so the app still opens offline)
  GET  /api/health                          → {ok, contract, agent_providers, agent_models}   (no key)
  POST /api/chat     {messages, provider?, now?, site?} → one new assistant message from the server agent (INTERFACES §10)
  GET  /api/checker?job=a,b&site=&now=&from=&to=|hours=&refresh=1 → rows of the checker's can-start matrix S + go (now)
  GET  /api/solver?job=a,b&site=&now=&from=&to=&refresh=1  → rows of the solver's conditions-met matrix OK
  GET  /api/reasons?job=a,b&site=&now=&from=&hours=24      → per job the first failing condition per step + raw forecast
  GET  /api/me                              → {id, name, role}
  POST /api/explain  {site, now, job, start, lang} → 2-4 sentences from the server agent on one verdict (503 without a model)
  POST /api/chat/stream, /api/explain/stream  same bodies → text/event-stream: cards (at once), delta (guarded sentences), done
  POST /api/refine/stream {question, rules_text, card, cards, now, site, lang} → the same events: the phone's rules
       answer rebuilt with the server's cards (they win if they differ) and a fuller guarded answer (2-4 sentences)
  POST /api/intent   {text, system, schema}  → one tool call as JSON (cloud LLM, used only when the phone has signal)
  POST /api/event    phone → ground events (job start, alerts, "I'm down", reports, escalations,
                     "conditions": hazard seen on site, optionally with one photo ≤ FSA_MAX_PHOTO_BODY)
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
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "app")
EVENTS: list[dict] = []
DROPPED = 0                 # events removed from the front; offsets (since/next) stay absolute
MAX_EVENTS = int(os.environ.get("FSA_MAX_EVENTS", 500))
MAX_BODY = int(os.environ.get("FSA_MAX_BODY", 16 * 1024))
MAX_PHOTO_BODY = int(os.environ.get("FSA_MAX_PHOTO_BODY", 600 * 1024))   # a "conditions" event may carry one shrunk JPEG
MAX_PHOTOS_KEPT = int(os.environ.get("FSA_MAX_PHOTOS_KEPT", 30))          # older events keep their text, lose the image
PHOTO_PREFIXES = ("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")
MAX_CHAT_BODY = int(os.environ.get("FSA_MAX_CHAT_BODY", 128 * 1024))   # /api/chat carries the whole conversation
STARTED = time.time()
LOCK = threading.Lock()
KEYS_FILE = os.path.join(ROOT, "keys.local.json")
PEOPLE = {"ana": ("Ana", "tech"), "ben": ("Ben", "tech"), "carla": ("Carla", "tech"), "david": ("David", "tech"),
          "manager": ("Site manager", "manager")}
PACK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")   # a pack name, never a path
RESERVED_PACKS = {"index"}                                   # app/packs/index.json is the scenario list
MANAGER_ONLY = {"call"}     # event types only ground control may send
EXPLAIN_CACHE: dict = {}    # (site, now, job, start, lang) -> /api/explain answer; the forecast for one `now` is fixed
MAX_EXPLAIN_CACHE = 512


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



def check_event_size(body: dict, n: int):
    """None if the event may be stored, else (status, {"error": ...}).

    Only a "conditions" event (photo from a technician) may be larger than MAX_BODY, and only because of its
    "photo": one image data URL (JPEG/PNG/WebP), at most MAX_PHOTO_BODY bytes. Every other event keeps the 16 KB limit."""
    photo = body.get("photo")
    if photo is not None:
        if body.get("type") != "conditions":
            return 400, {"error": "only a conditions event may carry a photo"}
        if not isinstance(photo, str) or not photo.startswith(PHOTO_PREFIXES):
            return 400, {"error": "photo must be an image data URL (jpeg, png or webp)"}
    elif n > MAX_BODY:
        return 413, {"error": f"body over {MAX_BODY} bytes"}
    return None


def drop_old_photos(events: list) -> None:
    """Keep the image only in the newest MAX_PHOTOS_KEPT events (memory bound); older ones keep their text."""
    with_photo = [e for e in events if e.get("photo")]
    for e in with_photo[:max(0, len(with_photo) - MAX_PHOTOS_KEPT)]:
        e.pop("photo", None)
        e["photo_dropped"] = True

class BadRequest(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")


class Server(ThreadingHTTPServer):
    """One thread per request. request_queue_size is the listen() backlog: the stdlib default (5) drops / delays
    connections once ~100 phones poll at once (measured 208 req/s, p99 2.7 s); 128 gives ~1,700 req/s, p99 < 85 ms."""
    request_queue_size = 128
    daemon_threads = True


def groq_intent(body: dict) -> dict | None:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return None
    from ai.providers import groq_models, model_rejected
    for model in groq_models():
        try:
            return _groq_intent(key, model, body)
        except urllib.error.HTTPError as e:
            if not model_rejected(e.code, e.read().decode("utf-8", "replace")):
                raise
    return None


def _groq_intent(key: str, model: str, body: dict) -> dict:
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps({
            "model": model, "temperature": 0, "max_tokens": 150,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": body.get("system", "") + "\nJSON keys: tool, task, day, time, hours, hazard, lang."},
                         {"role": "user", "content": body.get("text", "")}],
        }).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        out = json.load(r)
    return json.loads(out["choices"][0]["message"]["content"])


_SITES: dict = {}
_SITES_LOCK = threading.Lock()


def sites():
    """The server's Sites (core/sites.py): per site one LogicSolver (OK) + one Checker (S), kept while the server runs.
    Thread-safe: every request thread shares it; the solver and the checker lock per row."""
    sys.path.insert(0, ROOT)
    with _SITES_LOCK:
        if "s" not in _SITES:
            from core.sites import Sites
            _SITES["s"] = Sites()
        return _SITES["s"]


def now_param(value: str | None) -> str:
    from core.sites import Sites
    try:
        return Sites.now(value)
    except ValueError:
        raise BadRequest(400, "now must be an ISO 8601 date-time")


def agent_context(user: dict, now: str | None, site: str | None = None):
    """A context per /api/chat request over the shared Sites."""
    from ai.tools import Context
    ss = sites()
    try:
        key = ss.key(site)
    except KeyError as e:
        raise BadRequest(400, str(e.args[0]))
    return Context(ss, key, now_param(now), "manager" if user["role"] == "manager" else "tech")


def explain(user: dict, body: dict, stream: bool = False) -> tuple[int, dict]:
    """POST /api/explain: the server agent explains one verdict (job at start) with a fixed prompt and the read-only
    checker tools (ai.agent.explain). Cached per (site, now, job, start, lang). A technician may ask only for
    technician jobs. 503 without a model key: the phone shows its rules-based text instead."""
    from ai import agent, providers
    from core.logic_engine import job_specs
    from ai.tools import JOBS_DIR
    job, lang = body.get("job"), body.get("lang") or "en"
    specs = job_specs(JOBS_DIR)
    if not isinstance(job, str) or job not in specs:
        raise BadRequest(400, "job must be one of: " + ", ".join(specs))
    if user["role"] != "manager" and specs[job].get("role") != "technician":
        raise BadRequest(403, "technicians can ask only about technician jobs")
    if lang not in agent.LANGS:
        raise BadRequest(400, "lang must be one of: " + ", ".join(agent.LANGS))
    ctx = agent_context(user, body.get("now"), body.get("site"))
    start = now_param(body.get("start") or ctx.now)
    if stream:
        return job, start, lang, ctx
    key = (ctx.site, ctx.now, job, start, lang, ctx.role)
    with LOCK:
        hit = EXPLAIN_CACHE.get(key)
    if hit:
        return 200, {**hit, "cached": True}
    try:
        out = agent.explain(job, start, lang, ctx)
    except providers.NoProvider as e:
        return 503, {"error": str(e)}
    except ValueError as e:
        return 400, {"error": str(e)}
    except Exception as e:  # noqa: BLE001 — the model API failed; the phone keeps its own text
        return 502, {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    out.update({"site": ctx.site, "now": ctx.now, "job": job, "start": start})
    with LOCK:
        if len(EXPLAIN_CACHE) >= MAX_EXPLAIN_CACHE:
            EXPLAIN_CACHE.pop(next(iter(EXPLAIN_CACHE)))
        EXPLAIN_CACHE[key] = out
    return 200, {**out, "cached": False}


def reasons(q: dict) -> dict:
    """GET /api/reasons: why each job is / is not OK, from `from` (default now) for `hours` (default 24), plus the raw
    forecast of every variable the jobs use. The phone stores it and answers "why" / "what's the weather" offline."""
    from core.interfaces import CONTRACT_VERSION
    from core import workhours
    from core.logic_engine import job_specs, step_index, step_time
    ss = sites()
    try:
        key = ss.key(q.get("site"))
    except KeyError as e:
        raise BadRequest(400, str(e.args[0]))
    now = now_param(q.get("now"))
    c = ss.checker(key, now)
    jobs = [j for j in (q.get("job") or "").split(",") if j] or list(c.jobs)
    unknown = [j for j in jobs if j not in c.jobs]
    if unknown:
        raise BadRequest(400, f"unknown job(s) {unknown}; jobs: {', '.join(c.jobs)}")
    try:
        h = float(q.get("hours", 24))
        assert 0 < h <= 240
    except (ValueError, AssertionError):
        raise BadRequest(400, "hours must be a number in (0, 240]")
    try:
        a = c.col(step_time(step_index(q.get("from") or now)))
    except Exception:  # noqa: BLE001
        raise BadRequest(400, "from must be an ISO 8601 date-time")
    b = a + int(h * 6)
    specs = job_specs(os.path.join(ROOT, "config", "jobs"))
    with open(os.path.join(ROOT, "config", "variables.json"), encoding="utf-8") as f:
        units = {k: v.get("unit", "") for k, v in json.load(f).items() if not k.startswith("_")}
    variables = sorted({cd["variable"] for j in jobs for cd in specs[j]["conditions"]})
    r = c.solver.reasons(jobs, a, b, variables)
    a0 = max(0, a)
    n = len(next(iter(r["fail"].values()))) if r["fail"] else 0
    out = {"site": key, "now": now, "contract": CONTRACT_VERSION, "t0": step_time(c.k0 + a0).isoformat(),
           "step_min": 10, "n": n, "data_until": step_time(c.k0 + c.solver.n_data).isoformat(),
           "codes": {".": "every condition holds", "0-9,a-z": "index of the first failing condition",
                     "w": "outside working hours (working_hours)", "?": "no forecast for that step"},
           "working_hours": workhours.load(),
           "var_codes": {"1": "the variable meets all its conditions", "0": "it fails one", "?": "no forecast"},
           "jobs": {j: {"fail": r["fail"][j], "vars": r["vars"][j], "var_order": list(r["vars"][j]),
                        "min_hours": specs[j]["min_hours"],
                        "conditions": [{"i": i, **cd, "unit": units.get(cd["variable"], "")}
                                       for i, cd in enumerate(specs[j]["conditions"])]} for j in jobs},
           "weather": {v: {"unit": units.get(v, ""), "values": r["weather"][v]} for v in variables}}
    return out


def matrix_rows(q: dict, kind: str) -> dict:
    """GET /api/checker and /api/solver. q: job (comma list, default all), site, now, from, to, refresh=1."""
    from core.interfaces import CONTRACT_VERSION
    ss = sites()
    try:
        key = ss.key(q.get("site"))
    except KeyError as e:
        raise BadRequest(400, str(e.args[0]))
    now = now_param(q.get("now"))
    c = ss.checker(key, now)
    jobs = [j for j in (q.get("job") or "").split(",") if j] or list(c.jobs)
    unknown = [j for j in jobs if j not in c.jobs]
    if unknown:
        raise BadRequest(400, f"unknown job(s) {unknown}; jobs: {', '.join(c.jobs)}")
    for j in jobs:
        if q.get("refresh") == "1":
            c.refresh(j, now)            # the phone has coverage and asks for a fresh row before it decides
        else:
            c.ensure(j, now)
    a, b = q.get("from"), q.get("to")
    if q.get("hours"):                   # hours=24 (technician) / 120 (manager): from now (or `from`) for that long
        from core.logic_engine import step_index, step_time
        try:
            h = float(q["hours"])
            assert 0 < h <= 240
        except (ValueError, AssertionError):
            raise BadRequest(400, "hours must be a number in (0, 240]")
        a = a or now
        try:
            b = step_time(step_index(a) + int(h * 6)).isoformat()
        except Exception:  # noqa: BLE001
            raise BadRequest(400, "from must be an ISO 8601 date-time")
    try:
        rows = (c.rows if kind == "checker" else c.ok_rows)(jobs, a, b)
    except Exception as e:  # noqa: BLE001 — pandas raises several types for a bad from/to
        raise BadRequest(400, f"from/to must be ISO 8601 date-times ({type(e).__name__})")
    if kind == "checker":
        for r in rows:
            r["go"] = c.can_start(r["job"], now)        # GO now? true / false / null (no data)
    return {"site": key, "now": now, "contract": CONTRACT_VERSION, "rows": rows}


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=APP, **k)

    def log_message(self, fmt, *args):
        if args and "/api/" in str(args[0]):
            sys.stderr.write("%s\n" % (fmt % args))

    def _sse(self, first, gen):
        """text/event-stream: "event: cards|delta|done\ndata: <json>\n\n", flushed one by one; the connection closes
        after done (HTTP/1.0). A failure mid-stream sends event: error (the phone falls back to /api/chat)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def send(ev, data):
            self.wfile.write(f"event: {ev}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()
        try:
            send(*first)
            for ev in gen:
                send(*ev)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:  # noqa: BLE001
            try:
                send("error", {"error": f"{type(e).__name__}: {str(e)[:200]}"})
            except OSError:
                pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self, limit: int = MAX_BODY) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise BadRequest(400, "bad Content-Length")
        if n > limit:
            raise BadRequest(413, f"body over {limit} bytes")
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
            body = self._body(MAX_CHAT_BODY if u.path.endswith("/api/chat") else MAX_PHOTO_BODY if u.path.endswith("/api/event") else MAX_BODY)
        except BadRequest as e:
            self.close_connection = True
            return self._json(e.code, {"error": str(e)})
        if u.path.endswith("/api/event"):
            if body.get("type") in MANAGER_ONLY and user["role"] != "manager":
                return self._json(403, {"error": "only the site manager can send " + str(body.get("type"))})
            err = check_event_size(body, int(self.headers.get("Content-Length") or 0))
            if err:
                return self._json(*err)
            body["from"] = user["id"]            # the server says who sent it: nobody can post as someone else
            body["from_name"] = user["name"]
            body["role"] = user["role"]
            body["server_at"] = time.time()
            with LOCK:
                EVENTS.append(body)
                drop_old_photos(EVENTS)
                if len(EVENTS) > MAX_EVENTS:     # keep the newest; offsets stay absolute so pollers never re-read or skip
                    cut = len(EVENTS) - MAX_EVENTS
                    del EVENTS[:cut]
                    DROPPED += cut
            return self._json(200, {"ok": True})
        if u.path.endswith("/api/chat/stream") or u.path.endswith("/api/explain/stream") or u.path.endswith("/api/refine/stream"):
            from ai import agent, fast, providers
            try:
                if u.path.endswith("/api/refine/stream"):   # the phone's rules answer, made fuller by the model
                    ctx = agent_context(user, body.get("now"), body.get("site"))
                    q = body.get("question")
                    if not isinstance(q, str) or not q.strip() or not isinstance(body.get("card"), dict):
                        raise ValueError("question (text) and card {kind, ...} are required")
                    p = providers.get(body["provider"]) if body.get("provider") else providers.get()
                    lang = body.get("lang") if body.get("lang") in agent.LANGS else None
                    gen = fast.refine_stream(q[:4000], str(body.get("rules_text") or "")[:2000], body["card"],
                                             body.get("cards"), ctx, p, lang)
                elif u.path.endswith("/api/chat/stream"):
                    ctx = agent_context(user, body.get("now"), body.get("site"))
                    p = providers.get(body["provider"]) if body.get("provider") else None
                    gen = agent.reply_stream(body.get("messages"), ctx, p, lang=body.get("lang") if body.get("lang") in agent.LANGS else None)
                else:
                    job, start, lang, ctx = explain(user, body, stream=True)
                    gen = agent.explain_stream(job, start, lang, ctx)
                first = next(gen)                       # errors before the first event are plain JSON errors
            except BadRequest as e:
                return self._json(e.code, {"error": str(e)})
            except providers.NoProvider as e:
                return self._json(503, {"error": str(e)})
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                return self._json(502, {"error": f"{type(e).__name__}: {str(e)[:200]}"})
            return self._sse(first, gen)
        if u.path.endswith("/api/chat"):
            from ai import agent, providers
            from core.interfaces import CONTRACT_VERSION
            try:
                ctx = agent_context(user, body.get("now"), body.get("site"))
                p = providers.get(body["provider"]) if body.get("provider") else None
                out = agent.reply(body.get("messages"), ctx, p, lang=body.get("lang") if body.get("lang") in agent.LANGS else None)
            except BadRequest as e:
                return self._json(e.code, {"error": str(e)})
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except providers.NoProvider as e:
                return self._json(503, {"error": str(e)})
            except Exception as e:  # noqa: BLE001 — the model API failed; the phone falls back to its own agent
                return self._json(502, {"error": f"{type(e).__name__}: {str(e)[:200]}"})
            out["contract"] = CONTRACT_VERSION
            return self._json(200, out)
        if u.path.endswith("/api/explain"):
            try:
                code, out = explain(user, body)
            except BadRequest as e:
                return self._json(e.code, {"error": str(e)})
            return self._json(code, out)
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
        if u.path.endswith("/api/health"):                 # no key: says only that it is up and which models exist
            sys.path.insert(0, ROOT)
            from ai import providers
            from core.interfaces import CONTRACT_VERSION
            return self._json(200, {"ok": True, "contract": CONTRACT_VERSION, "uptime_s": round(time.time() - STARTED),
                                    "agent_providers": providers.available(), "agent_models": providers.models()})
        user = self._user()
        if not user:
            return
        if u.path.endswith("/api/me"):
            return self._json(200, user)
        if u.path.endswith("/api/demo-users"):
            # Demo user switch (FSA_DEMO_LOGIN=1, start.sh's default): the SITE MANAGER's key, entered once on a demo
            # device, lists the users with their keys, so the app can switch user with one tap. Not for technicians,
            # never without a key. Every other request is still authenticated with the picked user's own key, and
            # the role checks are unchanged. Turn it off (FSA_DEMO_LOGIN=0) for real use.
            if os.environ.get("FSA_DEMO_LOGIN", "0").lower() not in ("1", "true", "yes", "on"):
                return self._json(404, {"error": "not found"})
            if user["role"] != "manager":
                return self._json(403, {"error": "site manager only"})
            order = list(PEOPLE)
            users = sorted(({"id": pid, "name": PEOPLE[pid][0], "role": PEOPLE[pid][1], "key": k} for k, pid in KEYS.items()),
                           key=lambda x: order.index(x["id"]))
            return self._json(200, {"users": users})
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
        if u.path.endswith("/api/reasons"):
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                return self._json(200, reasons(q))
            except BadRequest as e:
                return self._json(e.code, {"error": str(e)})
        if u.path.endswith("/api/checker") or u.path.endswith("/api/solver"):
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                return self._json(200, matrix_rows(q, "checker" if u.path.endswith("/api/checker") else "solver"))
            except BadRequest as e:
                return self._json(e.code, {"error": str(e)})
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
    sys.path.insert(0, ROOT)
    from ai.providers import available
    print("Server agent (/api/chat):", ", ".join(available()) or "off (start Ollama and run ./start.sh; cloud keys are optional)")
    Server(("0.0.0.0", port), H).serve_forever()

"""python tests/test_server.py — bugs #2 (keys per person: technician A–D or manager) and #3 (body limit, bad JSON, event cap).

Starts server.py on a free port with throwaway test keys (FSA_KEYS), so no real key is needed or written."""
from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = {"ana": "k-ana", "ben": "k-ben", "carla": "k-carla", "david": "k-david", "manager": "k-boss"}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()
env = dict(os.environ, FSA_KEYS=",".join(f"{p}={k}" for p, k in KEYS.items()), FSA_MAX_EVENTS="5", FSA_MAX_PHOTOS_KEPT="2", PORT=str(PORT),
           FSA_OFFLINE="1", FSA_NOW="2025-02-22T06:00:00Z")
for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
    env.pop(k, None)
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def req(method, path, body=None, key=None, raw=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    h = dict(headers or {})
    if key:
        h["X-FSA-Key"] = key
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if data is not None:
        h["Content-Type"] = "application/json"
    try:
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        txt = r.read()
    except (ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected):
        return 0, None   # server closed early (allowed for oversized bodies) — caller decides
    finally:
        c.close()
    try:
        return r.status, json.loads(txt)
    except ValueError:
        return r.status, txt


for _ in range(50):
    try:
        req("GET", "/index.html")
        break
    except OSError:
        time.sleep(0.1)

results = []


def check(name, fn):
    try:
        fn()
        results.append(True)
        print("ok  ", name)
    except AssertionError as e:
        results.append(False)
        print("FAIL", name, "—", e)


def t2_keys_required():
    for m, p, b in [("POST", "/api/event", {"type": "start"}), ("GET", "/api/events?since=0", None),
                    ("GET", "/api/me", None), ("POST", "/api/intent", {"text": "hola"})]:
        s, _ = req(m, p, b)
        assert s == 401, f"{m} {p} without key → {s}"
        s, _ = req(m, p, b, key="wrong")
        assert s == 401, f"{m} {p} wrong key → {s}"
    s, _ = req("GET", "/index.html")
    assert s == 200, "the app itself must still load without a key (offline PWA)"


def t2_roles():
    s, me = req("GET", "/api/me", key="k-ana")
    assert s == 200 and me == {"id": "ana", "name": "Ana", "role": "tech"}, me
    s, me = req("GET", "/api/me", key="k-david")
    assert me["id"] == "david" and me["role"] == "tech", me
    s, me = req("GET", "/api/me", key="k-boss")
    assert me["role"] == "manager", me
    # a technician cannot pretend to be someone else: the server stamps who sent it
    s, _ = req("POST", "/api/event", {"type": "start", "from": "ben", "task": "inspection"}, key="k-ana")
    assert s == 200
    # a technician cannot call people (ground-control action) …
    s, _ = req("POST", "/api/event", {"type": "call", "to": "ben"}, key="k-ana")
    assert s == 403, f"tech sending a call → {s}"
    # … the manager can
    s, _ = req("POST", "/api/event", {"type": "call", "to": "ana", "text": "call me"}, key="k-boss")
    assert s == 200
    # manager sees everything, with the real sender
    s, j = req("GET", "/api/events?since=0", key="k-boss")
    assert s == 200
    starts = [e for e in j["events"] if e.get("type") == "start"]
    assert starts and starts[-1]["from"] == "ana" and starts[-1]["from_name"] == "Ana", starts
    # a technician only receives what is addressed to them
    s, j = req("GET", "/api/events?since=0", key="k-ana")
    assert s == 200 and [e["type"] for e in j["events"]] == ["call"], j["events"]
    s, j = req("GET", "/api/events?since=0", key="k-ben")
    assert j["events"] == [], "Ben must not see Ana's start or Ana's call"


def t3_limits():
    s, j = req("POST", "/api/event", raw=b'{"type": "start", "pad": "' + b"x" * 20000 + b'"}', key="k-ana")
    assert s in (413, 0), f"20 KB body → {s}"
    s, j = req("POST", "/api/event", raw=b"{not json", key="k-ana")
    assert s == 400, f"bad JSON → {s}"
    s, j = req("POST", "/api/event", raw=b"[1, 2]", key="k-ana")
    assert s == 400, f"JSON array → {s}"
    s, j = req("POST", "/api/event", raw=b'{"type": "\xff\xfe"}', key="k-ana")
    assert s == 400, f"broken UTF-8 → {s}"
    s, j = req("GET", "/api/events?since=abc", key="k-boss")
    assert s == 400, f"since=abc → {s}"
    s, _ = req("GET", "/api/me", key="k-ana")
    assert s == 200, "server still alive after bad requests"


def t_conditions():
    """Photo from a technician → "conditions" event for ground: bigger than 16 KB allowed only for that, image data URL only."""
    photo = "data:image/jpeg;base64," + "A" * 60000          # ~60 KB, like a shrunk 800 px JPEG
    s, _ = req("POST", "/api/event", {"type": "conditions", "hazard": "ice", "label": "Ice on the blade", "photo": photo}, key="k-ana")
    assert s == 200, f"technician photo → {s}"
    s, j = req("GET", "/api/events?since=0", key="k-boss")
    c = [e for e in j["events"] if e.get("type") == "conditions"]
    assert c and c[-1]["photo"] == photo and c[-1]["from"] == "ana" and c[-1]["hazard"] == "ice", "ground gets the photo, stamped with the sender"
    s, _ = req("POST", "/api/event", {"type": "report", "hazard": "ice", "photo": photo}, key="k-ana")
    assert s == 400, f"photo on a non-conditions event → {s}"
    s, _ = req("POST", "/api/event", {"type": "conditions", "photo": "javascript:alert(1)"}, key="k-ana")
    assert s == 400, f"photo that is not an image data URL → {s}"
    s, _ = req("POST", "/api/event", {"type": "conditions", "hazard": "ice", "pad": "x" * 20000}, key="k-ana")
    assert s == 413, f"20 KB conditions event without photo → {s}"
    s, _ = req("POST", "/api/event", {"type": "conditions", "photo": "data:image/jpeg;base64," + "A" * 700000}, key="k-ana")
    assert s in (413, 0), f"700 KB photo → {s}"
    s, _ = req("POST", "/api/event", {"type": "report", "hazard": "lightning"}, key="k-ben")
    assert s == 200, "a report without photo still goes through"
    for _ in range(2):
        assert req("POST", "/api/event", {"type": "conditions", "hazard": "ice", "photo": photo}, key="k-ana")[0] == 200
    s, j = req("GET", "/api/events?since=0", key="k-boss")
    c = [e for e in j["events"] if e.get("type") == "conditions"]
    assert sum(1 for e in c if e.get("photo")) == 2 and any(e.get("photo_dropped") for e in c), "only the newest 2 photos kept"


def t3_event_cap():
    s, j = req("GET", "/api/events?since=0", key="k-boss")
    base = j["next"]
    for i in range(12):
        assert req("POST", "/api/event", {"type": "info", "n": i}, key="k-carla")[0] == 200
    s, j = req("GET", "/api/events?since=0", key="k-boss")
    assert len(j["events"]) == 5, f"cap 5 → kept {len(j['events'])}"
    assert [e["n"] for e in j["events"]] == [7, 8, 9, 10, 11], "keeps the newest"
    assert j["next"] == base + 12 and j["missed"] is True, j
    # a poller that is up to date gets nothing twice and nothing skipped
    nxt = j["next"]
    s, j = req("GET", f"/api/events?since={nxt}", key="k-boss")
    assert j["events"] == [] and j["next"] == nxt and j["missed"] is False, j
    req("POST", "/api/event", {"type": "info", "n": 12}, key="k-carla")
    s, j = req("GET", f"/api/events?since={nxt}", key="k-boss")
    assert [e["n"] for e in j["events"]] == [12] and j["next"] == nxt + 1, j


def t_agent_endpoints():
    s, j = req("GET", "/api/health")
    assert s == 200 and j["ok"] and j["agent_providers"] == [] and "contract" in j, (s, j)
    s, _ = req("POST", "/api/chat", {"messages": [{"role": "user", "content": "hola"}]})
    assert s == 401, f"chat without key → {s}"
    s, j = req("POST", "/api/chat", {"messages": [{"role": "user", "content": "ya estoy abajo"}]}, key="k-ana")
    assert s == 200 and j["guard"] == "down" and j["provider"] is None, (s, j)
    s, j = req("POST", "/api/chat", {"messages": [{"role": "user", "content": "me he caído"}]}, key="k-ana")
    assert s == 200 and j["guard"] == "emergency" and "112" in j["message"]["content"], (s, j)
    s, j = req("POST", "/api/chat", {"messages": [{"role": "user", "content": "crane at 8?"}]}, key="k-ana")
    assert s == 503 and "API_KEY" in j["error"], f"no model configured → {s} {j}"
    s, j = req("POST", "/api/chat", {"messages": [{"role": "assistant", "content": "hi"}]}, key="k-ana")
    assert s == 400, f"bad conversation → {s}"
    s, j = req("POST", "/api/chat", {"messages": [{"role": "user", "content": "x"}], "now": "nope"}, key="k-ana")
    assert s == 400, f"bad now → {s}"
    big = {"messages": [{"role": "user", "content": "a" * 3000}, {"role": "assistant", "content": "b" * 3000}] * 3 + [{"role": "user", "content": "I'm down"}]}
    s, j = req("POST", "/api/chat", big, key="k-ana")
    assert s == 200, f"a 20 KB conversation fits the chat limit → {s}"



def t_matrix_endpoints():
    s, _ = req("GET", "/api/checker?job=crane")
    assert s == 401, f"checker without key → {s}"
    s, j = req("GET", "/api/checker?job=crane&site=suderdeich&now=2025-02-22T08:00:00Z&refresh=1", key="k-ana")
    assert s == 200 and j["site"] == "suderdeich" and j["contract"] == "2.1" and len(j["rows"]) == 1, (s, j)
    r = j["rows"][0]
    assert r["job"] == "crane" and r["kind"] == "can_start" and r["go"] is False and r["updated"], r
    t = (8 * 60 + 30) // 10           # 08:30 from the day's 00:00 (window starts at the day)
    assert r["t0"].startswith("2025-02-22T00:00") and r["starts"][t] == "1" and r["starts"][t - 1] == "0", r["starts"][40:60]
    s, j = req("GET", "/api/checker?job=crane&now=2025-02-22T08:30:00Z", key="k-ana")
    assert s == 200 and j["rows"][0]["go"] is True, j["rows"][0]["go"]
    s, j = req("GET", "/api/checker?from=2025-02-22T08:00:00Z&to=2025-02-22T12:00:00Z", key="k-boss")
    assert s == 200 and len(j["rows"]) == 6 and all(r["n"] == 24 for r in j["rows"]), (s, [r["n"] for r in j["rows"]])
    s, j = req("GET", "/api/solver?job=crane,inspection&from=2025-02-22T08:00:00Z&to=2025-02-22T12:00:00Z", key="k-boss")
    assert s == 200 and [r["kind"] for r in j["rows"]] == ["conditions_ok"] * 2 and "go" not in j["rows"][0], j
    s1, j1 = req("GET", "/api/checker?job=crane", key="k-boss")
    s2, j2 = req("GET", "/api/solver?job=crane", key="k-boss")
    S, OK = j1["rows"][0]["starts"], j2["rows"][0]["ok"]
    assert all(o == "1" for s_, o in zip(S, OK) if s_ == "1"), "S ⊆ OK"
    s, j = req("GET", "/api/checker?job=crane&now=2025-02-22T08:00:00Z&hours=24", key="k-ana")
    r = j["rows"][0]
    assert s == 200 and r["t0"].startswith("2025-02-22T08:00") and r["n"] == 144 and r["starts"][3] == "1", r
    for bad in ["/api/checker?hours=0", "/api/checker?hours=x", "/api/checker?job=grua", "/api/checker?site=madrid", "/api/checker?now=nope", "/api/solver?from=ayer"]:
        s, j = req("GET", bad, key="k-ana")
        assert s == 400 and "error" in j, (bad, s, j)


def t_reasons():
    s, j = req("GET", "/api/reasons?job=crane,site_access&now=2025-02-22T06:00:00Z", key="k-ana")
    assert s == 200 and j["n"] == 144 and j["t0"].startswith("2025-02-22T06:00"), (s, j.get("n"), j.get("t0"))
    c = j["jobs"]["crane"]
    assert len(c["fail"]) == 144 and c["conditions"][0]["unit"] and set(j["weather"]) >= {"wind_speed", "wind_gust"}
    assert "." not in c["fail"][:12], c["fail"][:12]                         # 06:00-08:00 never OK (outside 08-17)
    assert all(ch in "0123456789w?." for ch in c["fail"]), c["fail"]
    ok = req("GET", "/api/solver?job=crane&from=2025-02-22T06:00:00Z&hours=24&now=2025-02-22T06:00:00Z", key="k-ana")[1]
    assert all((f == ".") == (o == "1") for f, o in zip(c["fail"], ok["rows"][0]["ok"])), "fail '.' == OK bit"
    assert len(j["weather"]["wind_speed"]["values"]) == 144 and j["weather"]["wind_speed"]["unit"]
    vb = c["vars"]
    assert c["var_order"] == list(vb) and c["var_order"][-1] == "work_hours" and set(j["var_codes"]) == set("01?")
    assert {cd["variable"] for cd in c["conditions"]} <= set(vb), (list(vb), c["conditions"])
    assert all(len(b) == 144 for b in vb.values()) and vb["work_hours"][:12] == "0" * 12      # 06:00-08:00
    assert all((f == ".") == all(b[t] == "1" for b in vb.values()) for t, f in enumerate(c["fail"])), "AND vars == OK"
    for bad in ["/api/reasons?hours=0", "/api/reasons?job=grua", "/api/reasons?from=ayer"]:
        s, _ = req("GET", bad, key="k-ana")
        assert s == 400, (bad, s)


def t_parallel_requests():
    """ThreadingHTTPServer: a thread per request; shared solver/checker stay consistent under parallel reads/refreshes."""
    from concurrent.futures import ThreadPoolExecutor
    base = req("GET", "/api/checker?job=crane", key="k-boss")[1]["rows"][0]["starts"]
    paths = [f"/api/checker?job={j}&refresh={i % 2}" for i in range(40)
             for j in ("crane", "inspection", "site_access")] + ["/api/solver"] * 10
    with ThreadPoolExecutor(16) as ex:
        out = list(ex.map(lambda p: req("GET", p, key="k-boss"), paths))
    assert all(s == 200 for s, _ in out), [s for s, _ in out if s != 200][:5]
    crane = [j["rows"][0]["starts"] for (s, j), p in zip(out, paths) if "job=crane" in p]
    assert all(x == base for x in crane), "every parallel read of a row is the same row"


def t_backlog():
    """listen() backlog 128 (stdlib default 5 stalls ~100 simultaneous phones) + a 100-connection burst all answered."""
    import importlib.util
    from concurrent.futures import ThreadPoolExecutor
    spec = importlib.util.spec_from_file_location("server_mod", os.path.join(ROOT, "server.py"))
    src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
    assert "Server((" in src and "ThreadingHTTPServer((" not in src, "main must use Server (backlog 128)"
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    assert m.Server.request_queue_size >= 128 and m.Server.daemon_threads
    with ThreadPoolExecutor(100) as ex:
        out = list(ex.map(lambda _: req("GET", "/api/health")[0], range(300)))
    assert out.count(200) == 300, {s: out.count(s) for s in set(out)}


try:
    check("backlog: listen queue 128, 300 health requests from 100 parallel connections all 200", t_backlog)
    check("checker/solver rows: /api/checker (S + go), /api/solver (OK), refresh, ranges, 400s", t_matrix_endpoints)
    check("reasons: first failing condition + per-variable rows per step + raw forecast for 24 h (offline why / weather)", t_reasons)
    check("parallel: 130 concurrent requests on the threaded server, rows consistent", t_parallel_requests)
    check("server agent: /api/health without key, /api/chat safety bypass, 503 without a model, 400 on bad input", t_agent_endpoints)
    check("#2 every /api/ call needs a valid key; the app page does not", t2_keys_required)
    check("#2 key decides who you are: technician Ana/Ben/Carla/David or manager", t2_roles)
    check("#3 413 for big bodies, 400 for bad JSON / non-object / bad since", t3_limits)
    check("conditions update: technician photo to ground (≤ 600 KB, image only, conditions only, newest photos kept)", t_conditions)
    check("#3 stored events capped, offsets stay correct", t3_event_cap)
finally:
    srv.terminate()
    srv.wait(5)
ok = sum(results)
print(f"bugfixes (server) {ok}/{len(results)}")
sys.exit(0 if ok == len(results) else 1)

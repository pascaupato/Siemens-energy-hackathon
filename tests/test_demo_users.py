"""Demo user switch: GET /api/demo-users (FSA_DEMO_LOGIN). On: the site manager's key lists every user with its key,
a technician gets 403, no key 401; a picked key signs in as that user and the role checks are unchanged. Off: 404
(the app keeps the key screen). Run: python3 tests/test_demo_users.py"""
import http.client, json, os, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
os.environ["FSA_KEYS"] = "ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss"
import server

ok = 0


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


srv = server.Server(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]


def req(method, path, body=None, key=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = {"Content-Type": "application/json"} | ({"X-FSA-Key": key} if key else {})
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    return r.status, json.loads(r.read().decode() or "{}")


os.environ["FSA_DEMO_LOGIN"] = "0"
s, _ = req("GET", "/api/demo-users", key="k-boss")
check(s == 404, "flag off: 404, the app shows the key screen")
os.environ["FSA_DEMO_LOGIN"] = "1"
s, out = req("GET", "/api/demo-users", key="k-boss")
check(s == 200 and [u["id"] for u in out["users"]] == ["ana", "ben", "carla", "david", "manager"], f"flag on: users {out}")
check(all(u["key"] and u["name"] and u["role"] in ("tech", "manager") for u in out["users"]), "name, role and key per user")
s, _ = req("GET", "/api/demo-users", key="k-ana")
check(s == 403, "a technician cannot list the keys")
s, _ = req("GET", "/api/demo-users")
check(s == 401, "no key: 401")
ana = next(u["key"] for u in out["users"] if u["id"] == "ana")
s, me = req("GET", "/api/me", key=ana)
check(s == 200 and me["id"] == "ana" and me["role"] == "tech", "the picked key signs in as Ana")
s, _ = req("POST", "/api/event", {"type": "call", "to": "ben"}, key=ana)
check(s == 403, "role checks unchanged: a technician still cannot call people")
s, _ = req("POST", "/api/event", {"type": "call", "to": "ben"}, key="k-boss")
check(s == 200, "the site manager can")
srv.shutdown()
print(f"demo users: {ok} checks · flag off 404 · manager lists users + keys, technician 403, no key 401 · picked key = that user · roles unchanged")

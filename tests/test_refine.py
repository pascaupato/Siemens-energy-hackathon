"""POST /api/refine/stream: the phone's rules answer -> the server's cards (they win if they differ) + a fuller guarded
answer. Fake streaming model in process, no network. Also the limit-claim guard. Run: python3 tests/test_refine.py"""
import http.client, json, os, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
os.environ["FSA_KEYS"] = "ana=k-ana,manager=k-boss"
for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OLLAMA_MODEL", "AI_PROVIDER", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k, None)
from ai import agent, cards as C, cause, fast, providers, tools as T
from core.sites import Sites
import server

ok = 0


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


class Streamer:
    name, model = "fake", "f"

    def __init__(self, pieces):
        self.pieces, self.calls, self.user = pieces, 0, None

    def say(self, system, user, max_tokens=80):
        return "".join(self.pieces)

    def say_stream(self, system, user, max_tokens=80):
        self.calls, self.user = self.calls + 1, user
        yield from self.pieces


NOW = "2025-03-15T17:00:00+00:00"            # blade_delamination_1: the eve at 17:00, Schonwohld
ctx = T.Context(Sites(), "schonwohld", NOW, "tech")
FROM = "2025-03-16T08:00:00+00:00"
phone = C.build([{"name": "weather", "input": {}, "output": T.weather({"from": FROM, "to": "2025-03-16T17:00:00+00:00",
                                                                      "variables": ["wind_speed", "wind_gust"]}, ctx)}], ctx)
card = {"kind": "weather", "from": FROM, "hours": 9, "variables": ["wind_speed", "wind_gust"], "task": "blade_delamination"}

# ---- the guard on limit claims (gusts 9.3-10.8 of <= 12: within)
facts = cause.limit_facts(phone, T._specs(ctx)["blade_delamination"]["conditions"])
check(facts.get("wind_gust") is True, f"facts: gusts within the blade-repair limit {facts}")
g = agent.SentenceGuard(phone, [{"role": "user", "content": "hace viento?"}], facts)
check(g("Las rachas superan el límite de la reparación.") == "limit", "'gusts exceed the limit' dropped when they don't")
check(g("Las rachas están dentro del límite, pero las próximas horas superarán el umbral.") == "limit", "clause by clause")
check(g("Debes esperar hasta mañana.") == "limit", "'wait' dropped when every value is within (weather answer)")
check(g("No te lo estás inventando, pero las rachas están dentro del límite.") is None, "a true claim passes")

# ---- HTTP
srv = server.Server(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
fake = {"p": None}
real_get, providers.get = providers.get, lambda name=None: fake["p"] if fake["p"] else (_ for _ in ()).throw(providers.NoProvider("no model"))


def sse(body, key="k-ana"):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request("POST", "/api/refine/stream", json.dumps(body), {"X-FSA-Key": key, "Content-Type": "application/json"})
    r = c.getresponse()
    raw = r.read().decode()
    if not r.getheader("Content-Type", "").startswith("text/event-stream"):
        return r.status, json.loads(raw)
    return r.status, [(dict(l.split(": ", 1) for l in b.split("\n"))["event"], json.loads(dict(l.split(": ", 1) for l in b.split("\n"))["data"]))
                      for b in raw.strip().split("\n\n")]


Q = "Sí, estoy pensando en no ir a trabajar hoy pq hace mucho viento, me lo estoy inventando o es verdad?"
base = {"question": Q, "rules_text": "rachas ahora: 5.5 m/s.", "card": card, "now": NOW, "site": "schonwohld", "lang": "es"}
fake["p"] = Streamer(["No te lo estás inventando: mañana sopla más. ", "Las rachas superan el límite. ",
                      "Aun así, las rachas están dentro del límite de la reparación de pala. ", "Puedes trabajar con normalidad."])
code, evs = sse({**base, "cards": phone})
names = [e for e, _ in evs]
check(code == 200 and names[0] == "cards" and names[-1] == "done" and set(names[1:-1]) == {"delta"}, f"events {names}")
check(evs[0][1]["mismatch"] is False and json.dumps(evs[0][1]["cards"], sort_keys=True) == json.dumps(phone, sort_keys=True),
      "same cards as the phone: no mismatch, the cards stay")
done = evs[-1][1]
check("superan" not in done["text"] and "dentro del límite" in done["text"] and done["guard"] == "limit", f"guarded text: {done}")
check(done["path"] == "rules+ai" and done["provider"] == "fake", "path rules+ai, provider named for the footer")
check("WITHIN" in fake["p"].user and "rachas ahora" in fake["p"].user, "the prompt carries the facts and the rules answer")
n0 = len(fast.LOG)
code, evs = sse({**base, "question": Q + " ", "cards": [{**phone[0], "rows": phone[0]["rows"][:2]}]})
check(evs[0][1]["mismatch"] is True and json.dumps(evs[0][1]["cards"], sort_keys=True) == json.dumps(phone, sort_keys=True)
      and len(fast.LOG) == n0 + 1, "phone cards differ: the server's win and the difference is logged")
code, out = sse({**base, "card": {"kind": "nope"}})
check(code == 400, "bad card -> 400")
code, out = sse({**base, "card": {"kind": "job", "task": "no_such", "start": NOW}})
check(code == 400, "unknown job -> 400")
fake["p"] = None
code, out = sse({**base, "cards": phone})
check(code == 503, "no model -> 503 (the phone keeps the rules answer)")
code, out = sse(base, "wrong")
check(code == 401, "no key -> 401")
fake["p"] = Streamer(["Puedes empezar a las 08:00 UTC."])
code, evs = sse({**base, "card": {"kind": "job", "task": "blade_delamination", "start": "2025-03-16T08:00:00+00:00"}})
check(evs[0][1]["cards"][0]["type"] == "verdict", "job card request -> the checker's verdict card")
providers.get = real_get
srv.shutdown()
print(f"refine (server): {ok} checks · /api/refine/stream cards -> delta -> done, server cards win (logged), limit-claim "
      f"guard clause by clause, 400/401/503")

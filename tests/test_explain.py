"""POST /api/explain: the server agent explains one verdict (job at start). Fake models only: no network, no API key.
Run: python3 tests/test_explain.py

1. ai.agent.explain(): fixed prompt, only the read-only checker tools (check_job, job_limits, can_start, checker_rows),
   same number/verdict guards as /api/chat, no answer without a check_job result.
2. server.explain(): auth role (technician -> only technician jobs), bad input, cache per (site, now, job, start, lang).
3. HTTP: 401 without a key, 503 without a model key (the phone then shows its rules-based text)."""
import http.client, json, os, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k, None)
from ai import agent, providers, tools as T
from ai.providers import Call, Turn
from core import consumer
from core.sites import Sites

ok = 0
def check(cond, what):
    global ok
    assert cond, what
    ok += 1


class Scripted:
    """Fake provider: plays a list of turns; each item is text (final answer) or [(tool, args), ...]."""
    name, model = "scripted", "fake"

    def __init__(self, script):
        self.script, self.seen, self.calls = list(script), [], 0

    def start(self, system, messages, tools):
        self.system, self.messages, self.tools = system, messages, [t["name"] for t in tools]
        return {}

    def step(self, st):
        self.calls += 1
        item = self.script.pop(0)
        if isinstance(item, str):
            return Turn(item, [], "end")
        return Turn(None, [Call(f"c{i}", n, a) for i, (n, a) in enumerate(item)], "tool_use")

    def add_results(self, st, turn, results):
        self.seen.append([(c.name, json.loads(out), err) for c, out, err in results])


pack = json.load(open(os.path.join(ROOT, "app", "packs", "crane_1.json")))
site = {"name": "Suderdeich", "lat": pack["site"]["lat"], "lon": pack["site"]["lon"]}
sites = Sites(source=consumer.pack_source(pack), sites={"suderdeich": site}, days=5)
NOW, START = "2025-02-22T06:00:00+00:00", "2025-02-22T08:00:00+00:00"
ctx = T.Context(sites, "suderdeich", NOW, "manager")
GOOD = "DELAY: the crane can start at 08:30 UTC; gusts are over the limit at 08:00 UTC. Watch the gusts."

# ---- 1. agent.explain
p = Scripted([[("check_job", {"job": "crane", "start": START}), ("job_limits", {"job": "crane"})], GOOD])
r = agent.explain("crane", START, "es", ctx, p)
check(p.tools == agent.EXPLAIN_TOOLS and {"check_job", "job_limits", "can_start", "checker_rows"} <= set(p.tools) and "logic_rows" not in p.tools, "only the read-only explain tools offered")
check(r["tool_calls"] == ["check_job", "job_limits"], "tools called and reported")
check(r["guard"] is None and r["text"] == GOOD, "answer from tool numbers passes the guard")
check("Spanish" in p.system and "Spanish" in p.messages[0]["content"] and r["lang"] == "es", "asked in the UI language")
check("crane" in p.messages[0]["content"] and START in p.messages[0]["content"], "task-specific prompt: job + start")
check(p.seen[0][0][1]["status"] == "DELAY", "check_job ran on the server's checker")

p = Scripted([[("logic_rows", {"jobs": ["crane"]})], [("check_job", {"job": "crane", "start": START})], GOOD])
r = agent.explain("crane", START, "en", ctx, p)
check(p.seen[0][0][2] is True and "not available" in p.seen[0][0][1]["error"], "a tool outside the 4 is refused")
check(r["guard"] is None, "…and the model can recover")

r = agent.explain("crane", START, "en", ctx, Scripted(["GO, all fine."]))
check(r["guard"] == "no_check" and "GO, all fine" not in r["text"], "no check_job -> fixed fallback, never the model's guess")
r = agent.explain("crane", START, "en", ctx, Scripted([[("check_job", {"job": "crane", "start": START})], "DELAY until 11:40 UTC, gusts 19 m/s."]))
check(r["guard"] == "numbers" and "11:40" not in r["text"], "invented numbers -> fallback")
r = agent.explain("crane", START, "en", ctx, Scripted([[("check_job", {"job": "crane", "start": START})], "GO: the crane can start at 08:30 UTC."]))
check(r["guard"] == "verdict", "a verdict the checker did not give -> fallback")
r = agent.explain("crane", START, "xx", ctx, Scripted([[("check_job", {"job": "crane", "start": START})], GOOD]))
check(r["lang"] == "en", "unknown language -> English")

# ---- 2. server.explain (in process): roles, input, cache
import server
made = []
def fake_get(name=None):
    s = Scripted([[("check_job", {"job": "crane", "start": START})], GOOD]); made.append(s); return s
real_get, providers.get = providers.get, fake_get
boss, ana = {"id": "manager", "name": "Site manager", "role": "manager"}, {"id": "ana", "name": "Ana", "role": "tech"}
body = {"site": "suderdeich", "now": NOW, "job": "crane", "start": START, "lang": "en"}
code, out = server.explain(boss, body)
check(code == 200 and out["text"] == GOOD and out["cached"] is False and len(made) == 1, "first call runs the agent")
code, out2 = server.explain(boss, body)
check(code == 200 and out2["cached"] is True and out2["text"] == GOOD and len(made) == 1, "same (site, now, job, start, lang): cache hit, no model call")
code, _ = server.explain(boss, {**body, "lang": "de"})
check(code == 200 and len(made) == 2, "another language is another entry")
for bad, want in (({**body, "job": "nope"}, 400), ({**body, "lang": "fr"}, 400), ({**body, "start": "soon"}, 400)):
    try:
        server.explain(boss, bad); check(False, "must fail")
    except server.BadRequest as e:
        check(e.code == want, f"bad input -> {want}")
try:
    server.explain(ana, body); check(False, "technician asking for the crane")
except server.BadRequest as e:
    check(e.code == 403, "technician cannot ask about a site-manager job")
made.clear()
code, out = server.explain(ana, {**body, "job": "inspection", "start": "2025-02-22T09:00:00+00:00"})
check(code == 200 and len(made) == 1, "technician can ask about a technician job")
providers.get = real_get
code, out = server.explain(boss, {**body, "start": "2025-02-22T10:00:00+00:00"})
check(code == 503 and "error" in out, "no model key -> 503")

# ---- 3. HTTP
def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
PORT = free_port()
env = dict(os.environ, FSA_KEYS="ana=k-ana,manager=k-boss", PORT=str(PORT), FSA_OFFLINE="1")
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def post(body, key=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = {"Content-Type": "application/json", **({"X-FSA-Key": key} if key else {})}
    c.request("POST", "/api/explain", body=json.dumps(body).encode(), headers=h)
    r = c.getresponse(); txt = r.read(); c.close()
    return r.status, json.loads(txt or b"{}")
try:
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PORT), 0.2).close(); break
        except OSError:
            time.sleep(0.1)
    check(post(body)[0] == 401, "HTTP: no key -> 401")
    check(post(body, "k-wrong")[0] == 401, "HTTP: wrong key -> 401")
    s, j = post(body, "k-boss")
    check(s == 503 and "error" in j, "HTTP: no model key -> 503")
    check(post({**body, "job": "crane"}, "k-ana")[0] == 403, "HTTP: technician, manager job -> 403")
    check(post({**body, "job": "x"}, "k-boss")[0] == 400, "HTTP: unknown job -> 400")
finally:
    srv.terminate(); srv.wait(5)

print(f"explain: {ok} checks · /api/explain = agent with 4 read-only tools, guards, 401/403/400/503, cache per (site, now, job, start, lang)")

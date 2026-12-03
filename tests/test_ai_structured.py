"""Structured AI answers: providers (Ollama, order, temperature 0), cards, the number guard, the fast path, the
weather / delay_options tools, and that no tool can write or act. No network, no real model.
Run: python3 tests/test_ai_structured.py"""
import builtins, io, json, os, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OLLAMA_MODEL", "AI_PROVIDER", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k, None)
from ai import agent, cards as C, fast, providers, tools as T
from core.sites import Sites

ok = 0


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


sites = Sites()
NOW = "2025-02-22T08:00:00+00:00"                      # crane_1: crane at 08:00 is DELAY, earliest 08:30
ctx = lambda: T.Context(sites, "suderdeich", sites.now(NOW), "tech")
dumps = lambda x: json.dumps(x, sort_keys=True)

# ---- 1. providers: Ollama, order, /api/health models, temperature 0
os.environ["OLLAMA_MODEL"] = "qwen2.5:7b-instruct"
check(providers.available() == ["ollama"], "Ollama alone is configured by OLLAMA_MODEL")
p = providers.get()
check(p.name == "ollama" and p.base == "http://localhost:11434/v1" and p.key == "ollama" and p.model == "qwen2.5:7b-instruct",
      "Ollama defaults: base URL, optional key 'ollama', model from OLLAMA_MODEL")
os.environ["GROQ_API_KEY"] = "x"
check(providers.available() == ["groq", "ollama"], "a cloud key comes before Ollama")
os.environ["AI_PROVIDER"] = "ollama"
check(providers.available()[0] == "ollama", "AI_PROVIDER overrides the order")
check(providers.models()["ollama"] == "qwen2.5:7b-instruct" and "groq" in providers.models(), "/api/health models per provider")
for k in ("GROQ_API_KEY", "AI_PROVIDER"):
    os.environ.pop(k)
sent = []
p._post = lambda body: (sent.append(body), {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})[1]
p.step(p.start("sys", [{"role": "user", "content": "hi"}], [T.TOOLS["check_job"].spec()]))
p.say("sys", "hi", 80)
check(all(b["temperature"] == 0 for b in sent) and sent[1]["max_tokens"] == 80 and "tools" not in sent[1],
      "temperature 0 on the loop and on the fast call; the fast call has no tool schemas")

# ---- 2. tools: weather (hourly by default, 10-min only when asked, NO_DATA outside), delay_options
c = ctx()
w = T.weather({}, c)
check(w["status"] == "OK" and w["step_min"] == 60 and len(w["rows"]) == 24, "weather: hourly rows by default (24 h)")
w10 = T.weather({"step": "10m", "variables": ["wind_gust"]}, c)
check(w10["step_min"] == 10 and len(w10["rows"]) == 18 and w10["variables"] == [{"variable": "wind_gust", "unit": "m/s"}],
      "weather: 10-min rows on request (3 h), with units from config/variables.json")
nd = T.weather({"from": "2025-03-10T08:00:00Z"}, c)
check(nd["status"] == "NO_DATA" and "rows" not in nd and nd["available_to"].startswith("2025-02-27"), "weather outside the data: NO_DATA, no rows")
check(C.build([{"name": "weather", "output": nd}], c)[0]["type"] == "no_data", "-> the no_data card")
past = T.weather({"from": "2025-02-22T05:00:00Z"}, c)
check(past["status"] == "NO_DATA", "before now: NO_DATA too (never guessed)")
try:
    T.run_tool("weather", {"site": "elsewhere"}, c); check(False, "other site refused")
except T.ToolError:
    check(True, "weather: another site is refused")
d = T.delay_options({"job": "crane", "start": NOW}, c)
check(d["status"] == "DELAY" and d["options"], "delay_options: the other windows for a DELAY")
cards = C.job_cards("crane", NOW, c)
check([x["type"] for x in cards] == ["verdict", "window", "options"] and cards[2]["options"] == d["options"],
      "check_job -> verdict + window + options card (= delay_options)")
far = C.job_cards("crane", "2025-03-10T08:00:00Z", ctx())
check([x["type"] for x in far] == ["verdict", "no_data"] and far[0]["status"] == "NO_DATA"
      and far[1]["from"] == "2025-03-10T08:00Z" and far[1]["available_from"] == "2025-02-22T08:00Z",
      "job outside the data: NO_DATA verdict + no_data card with the asked and the available range")
check(dumps(C.job_cards("crane", NOW, ctx())) == dumps(C.job_cards("crane", NOW, ctx())), "cards byte-identical")

# ---- 3. number guard on the text that goes with cards
txt = "Wait until 08:30 UTC before lifting. Gusts will hit 17.9 m/s at noon."
g_text, g = agent.card_guard(txt, cards, [{"role": "user", "content": "crane now?"}], "en")
check(g_text == "Wait until 08:30 UTC before lifting." and g == "numbers", "a sentence with a number not in the cards is removed")
check(agent.card_guard("Wait until 08:30 UTC.", cards, [], "en") == ("Wait until 08:30 UTC.", None), "card numbers pass")
check(agent.card_guard("It is GO, lift now.", cards, [], "es") == (agent.fallback_text(cards, "es"), "verdict"), "another verdict -> fixed sentence")
check(agent.card_guard("Gusts 99 m/s.", cards, [], "de") == (agent.fallback_text(cards, "de"), "numbers"), "nothing left -> fixed sentence (DE)")

# ---- 3b. cause guard: the text may name only the cause the cards give (crane at 08:00: DELAY, cause wind_gust)
cg = lambda t, l="en", cs=cards: agent.card_guard(t, cs, [], l)
check(cg("Rain is the problem. Wait until 08:30 UTC.") == ("Wait until 08:30 UTC.", "cause"), "wrong cause (rain) dropped")
check(cg("The wind is too strong.")[1] == "cause", "wind is not gusts: dropped")
check(cg("Lightning risk. Visibility is poor.") == (agent.fallback_text(cards, "en"), "cause"), "all wrong -> template")
for t, l in (("Gusts are over the limit until 08:30 UTC.", "en"), ("Las rachas de viento superan el límite hasta las 08:30 UTC.", "es"),
             ("Die Böen liegen bis 08:30 UTC über dem Grenzwert.", "de"), ("Windböen bis 08:30 UTC.", "de"), ("Las ráfagas bajan a las 08:30 UTC.", "es")):
    check(cg(t, l) == (t, None), f"the right cause passes ({l}): {t}")
for t, l in (("Mañana llueve.", "es"), ("Es gibt Regen.", "de"), ("Hay riesgo de tormenta.", "es"), ("Kein Eis.", "de")):
    check(cg(t, l)[1] == "cause", f"wrong cause dropped ({l}): {t}")
go = next(C.job_cards("inspection", T.step_time(T.step_index(NOW) + k).isoformat(), ctx()) for k in range(0, 60)
          if C.job_cards("inspection", T.step_time(T.step_index(NOW) + k).isoformat(), ctx())[0]["status"] == "GO")
check(cg("Wind is low, go ahead.", "en", go)[1] == "cause" and cg("Sin problemas con la lluvia.", "es", go)[1] == "cause",
      "GO: naming any weather variable is dropped")
check(cg("You can start now, all limits hold.", "en", go) == ("You can start now, all limits hold.", None), "GO without a variable passes")
check(agent.fallback_text(go, "en").startswith("GO: all limits hold for the whole window") and "UTC" in agent.fallback_text(go, "de"),
      "GO template from the card window")
check(agent.fallback_text(cards, "es") == "ESPERAR: las rachas por encima del límite. Primer inicio a las 08:30 UTC.", "DELAY template (ES)")
check(agent.fallback_text(far, "de") == "KEINE DATEN: für diese Zeit gibt es keine Vorhersage.", "NO_DATA template (DE)")
wcard = C.build([{"name": "weather", "output": T.weather({"variables": ["precipitation"]}, ctx())}], ctx())
check(cg("Rain stays low.", "en", wcard) == ("Rain stays low.", None) and cg("Gusts too.", "en", wcard)[1] == "cause",
      "weather card: the variables asked about may be named, others not")
check(cg("The crane is delayed until 2025-02-22T08:30Z.") == ("The crane is delayed until 08:30 UTC.", None),
      "ISO times and job ids tidied to fixed formats")
check(cg("La vereda es esperar.", "es")[1] == "wording" and "Esperar" in fast.GLOSSARY["es"], "Spanish mistranslation dropped; glossary in the prompt")
check("the cause is wind_gust" in fast.cause.hint(cards) and "Do not name any weather variable" in fast.cause.hint(go), "the prompt names the cause")
worst = [r for r in cards[1]["rows"] if r["variable"] == "wind_gust"][0]["worst"]
check(agent.card_guard(f"Gusts reach {round(worst, 1)} m/s.", cards, [], "en")[1] is None, "the shown (rounded) worst value passes")

# ---- 4. fast path: keywords -> server tools -> one short call; same cards as the agent loop
cl = lambda q: fast.classify(q, ctx())
check(cl("can we use the crane?") == {"kind": "job", "job": "crane", "start": "2025-02-22T08:00Z"}, "EN job now")
check(cl("¿puedo usar la grúa mañana a las 9?")["start"] == "2025-02-23T09:00Z", "ES tomorrow at 9")
check(cl("Kran morgen um 10:30?")["start"] == "2025-02-23T10:30Z", "DE morgen um 10:30")
check(cl("what's the wind like?") == {"kind": "weather", "variables": ["wind_speed", "wind_gust"], "from": "2025-02-22T08:00Z", "step": "1h"},
      "weather: wind + gusts, hourly")
check(cl("lluvia cada 10 minutos")["step"] == "10m", "10-min rows only when asked")
check(cl("tell me a joke") is None and cl("crane or inspection?") is None, "unmapped / several jobs -> the agent loop")


class Say:
    name, model = "fake", "f"

    def __init__(self, text):
        self.text, self.calls = text, []

    def say(self, system, user, max_tokens=80):
        self.calls.append((system, user, max_tokens))
        return self.text


fast.CACHE.clear()
f = Say("DELAY: start at 08:30 UTC. Gusts reach 30.5 m/s.")
r = agent.reply([{"role": "user", "content": "can we use the crane?"}], ctx(), f, lang="en")
check(r["path"] == "fast" and len(f.calls) == 1 and f.calls[0][2] == fast.MAX_TOKENS, "fast path: one short model call")
check(r["text"] == "DELAY: start at 08:30 UTC." and r["guard"] == "numbers", "fast path text passes the number guard")
check(dumps(r["cards"]) == dumps(C.job_cards("crane", NOW, ctx())), "fast path cards == the cards of check_job")
r2 = agent.reply([{"role": "user", "content": "can we use the crane?"}], ctx(), f, lang="en")
check(len(f.calls) == 1 and r2["steps"] == 0 and dumps(r2["cards"]) == dumps(r["cards"]), "same question -> cached, same cards")


class Loop:   # the agent loop with a scripted model (no say): check_job then a sentence
    name, model = "loop", "l"

    def start(self, system, messages, tools):
        return {"n": 0}

    def step(self, st):
        st["n"] += 1
        if st["n"] == 1:
            return providers.Turn(None, [providers.Call("1", "check_job", {"job": "crane", "start": NOW})], "tool_use", None)
        return providers.Turn("DELAY until 08:30 UTC.", [], "end", None)

    def add_results(self, st, turn, results):
        pass


r3 = agent.reply([{"role": "user", "content": "crane?"}], ctx(), Loop(), lang="en")
check(r3["path"] == "agent" and dumps(r3["cards"]) == dumps(r["cards"]), "agent loop and fast path give identical cards")
e = agent.explain("crane", NOW, "es", ctx(), Say("Hay que esperar hasta las 08:30 UTC."))
check(e["path"] == "fast" and e["text"] == "Hay que esperar hasta las 08:30 UTC." and dumps(e["cards"]) == dumps(r["cards"]),
      "/api/explain fast path: same cards, text in the asked language")

# ---- 5. read-only: no tool writes a file, opens a network connection, posts an event or creates an order
calls = {"check_job": {"job": "crane"}, "can_start": {"job": "crane", "time": NOW}, "checker_rows": {}, "logic_rows": {},
         "job_limits": {}, "list_jobs": {}, "list_scenarios": {}, "site_info": {}, "weather": {}, "window_report": {"job": "crane"},
         "best_window": {"job": "crane"}, "delay_options": {"job": "crane"}, "first_failure": {"job": "crane"}, "forecast_age": {}}
check(set(calls) == set(T.TOOLS), f"every tool is exercised: {sorted(set(T.TOOLS) ^ set(calls))}")
real_open, real_urlopen, writes = builtins.open, urllib.request.urlopen, []


def guarded_open(f, mode="r", *a, **k):
    if any(m in mode for m in "wax+"):
        writes.append((f, mode))
        raise PermissionError("tools are read-only")
    return real_open(f, mode, *a, **k)


def no_net(*a, **k):
    writes.append(("network", a[0] if a else None))
    raise PermissionError("tools never call out")


c = ctx()
c.fresh(list(c.checker().jobs))                        # rows loaded before the guard (loading reads the cache)
snap = {k: os.path.getmtime(os.path.join(ROOT, k)) for k in ("config", "app", "tests")}
builtins.open, urllib.request.urlopen = guarded_open, no_net
try:
    for name, args in calls.items():
        out = T.run_tool(name, args, c)
        check(isinstance(out, dict) and json.dumps(out), f"{name} returns JSON")
finally:
    builtins.open, urllib.request.urlopen = real_open, real_urlopen
check(not writes, f"no tool wrote or called out: {writes}")
check(snap == {k: os.path.getmtime(os.path.join(ROOT, k)) for k in snap}, "config/app/tests untouched")
src = real_open(os.path.join(ROOT, "ai", "tools.py"), encoding="utf-8").read() + real_open(os.path.join(ROOT, "ai", "fast.py"), encoding="utf-8").read()
check(not any(w in src for w in ("/api/event", "post_event", "add_event", "create_order", "orders.", "urlopen", "requests.")),
      "tools and the fast path never post events, create orders or call out")
check(not any(n.startswith(("create", "post", "send", "set", "delete", "update", "start", "confirm", "close")) for n in T.TOOLS),
      "no tool name is an action")

print(f"ai structured: {ok} checks · ollama provider + order + temperature 0, cards (verdict/window/options/no_data/weather), "
      f"number guard, fast path = agent loop cards, read-only tools")

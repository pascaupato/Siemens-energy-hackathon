"""Server agent (ai/): loop, tools, guards, providers. Fake models only: no network, no API key.
Run: python3 tests/test_server_agent.py   Contract: docs/INTERFACES.md §10."""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from ai import agent, providers, safety, tools as T
from ai.providers import Call, Turn
from core import consumer, interfaces as I
from core.sites import Sites

pack = json.load(open(os.path.join(ROOT, "app", "packs", "crane_1.json")))
site = {"name": "Suderdeich", "lat": pack["site"]["lat"], "lon": pack["site"]["lon"]}
sites = Sites(source=consumer.pack_source(pack), sites={"suderdeich": site}, days=5)
NOW = "2025-02-22T06:00:00+00:00"
ctx = T.Context(sites, "suderdeich", NOW)
ASK = [{"role": "user", "content": "Can we use the crane today at 8?"}]


class Scripted:
    """Fake provider: plays a list of turns; each item is text (final answer) or [(tool, args), ...]."""
    name, model = "scripted", "fake"

    def __init__(self, script):
        self.script, self.seen, self.calls = list(script), [], 0

    def start(self, system, messages, tools):
        self.system, self.tools = system, tools
        return {"messages": list(messages)}

    def step(self, st):
        self.calls += 1
        item = self.script.pop(0)
        if item == "REFUSE":
            return Turn(None, [], "refusal")
        if isinstance(item, str):
            return Turn(item, [], "end")
        return Turn(None, [Call(f"c{i}", n, a) for i, (n, a) in enumerate(item)], "tool_use")

    def add_results(self, st, turn, results):
        self.seen.append([(c.name, json.loads(out), err) for c, out, err in results])


ok = 0
def check(cond, what):
    global ok
    assert cond, what
    ok += 1

# 0. contract shapes (core/interfaces.py)
check(all(isinstance(t, I.AgentTool) for t in T.TOOLS.values()), "tools satisfy AgentTool")
check(isinstance(Scripted([]), I.ChatProvider) and isinstance(providers.OpenAICompatProvider("x", "k", "http://x", "m"), I.ChatProvider), "providers satisfy ChatProvider")

# 1. the loop: tool call -> result back -> final text that only uses tool numbers and the tool's verdict
p = Scripted([[("check_job", {"job": "crane", "start": "2025-02-22T08:00:00Z"})],
              "DELAY: the crane can start at 08:30 UTC, window until 17:00 UTC."])
r = agent.reply(ASK, ctx, p)
check(r["guard"] is None and r["message"]["content"].startswith("DELAY"), "clean answer passes")
check(r["tool_calls"][0]["output"]["status"] == "DELAY" and r["steps"] == 2, "trace + steps")
check(set(r) == set(I.ChatReply.__annotations__), "reply has exactly the ChatReply keys")
check([t["name"] for t in p.tools][:5] == ["checker_rows", "logic_rows", "can_start", "check_job", "job_limits"]
      and len(p.tools) == 14, "the five checker tools + 9 project tools are offered")
check("logic_matrix" not in p.system and "suderdeich" in p.system, "system prompt names the site and the new tools")
check("2025-02-22T06:00:00" in p.system, "system prompt carries now")

# 2. a number the tools never returned -> fixed template from the checker result
p = Scripted([[("check_job", {"job": "crane", "start": "2025-02-22T08:00:00Z"})], "DELAY, wind will be 9.3 m/s."])
r = agent.reply(ASK, ctx, p)
check(r["guard"] == "numbers" and "9.3" not in r["message"]["content"], "invented number replaced")
check(r["message"]["content"] == agent.fallback_text(r["cards"], "en") == "DELAY: gusts over the limit. Earliest start 08:30 UTC." and r["cards"][0]["status"] == "DELAY" and r["cards"][0]["earliest_start"] == "2025-02-22T08:30Z",
      "replaced text -> the fixed DELAY sentence from the card; the verdict card carries DELAY + earliest start")

# 3. a verdict the checker did not give -> template
p = Scripted([[("check_job", {"job": "crane", "start": "2025-02-22T08:00:00Z"})], "GO, go ahead."])
check(agent.reply(ASK, ctx, p)["guard"] == "verdict", "wrong verdict replaced")
p = Scripted(["GO."])
r = agent.reply(ASK, ctx, p)
check(r["guard"] == "verdict" and "can't answer" in r["message"]["content"], "verdict without any tool replaced")

# 4. bad tool arguments go back to the model as errors; the model can recover
p = Scripted([[("check_job", {"job": "grua", "start": "2025-02-22T08:00:00Z"}), ("drop_table", {})],
              [("check_job", {"job": "crane", "start": "2025-02-22T08:00:00Z"})], "DELAY until 08:30 UTC."])
r = agent.reply(ASK, ctx, p)
check(all(err for _, _, err in p.seen[0]) and "unknown job" in p.seen[0][0][1]["error"], "errors sent back")
check(r["guard"] is None and len(r["tool_calls"]) == 3, "recovered after errors")

# 5. a model that never stops calling tools -> max_steps template
p = Scripted([[("job_limits", {"job": "crane"})]] * 10)
r = agent.reply(ASK, ctx, p, max_steps=3)
check(r["guard"] == "max_steps" and p.calls == 3, "loop is bounded")

# 6. refusal / empty answer -> template
check(agent.reply(ASK, ctx, Scripted(["REFUSE"]))["guard"] == "refusal", "refusal handled")
check(agent.reply(ASK, ctx, Scripted([""]))["guard"] == "no_answer", "empty answer handled")

# 7. numbers from limits and from the user's own message are allowed
p = Scripted([[("job_limits", {"job": "crane"})], "The crane needs wind of at most 11 m/s and gusts of at most 12 m/s, for 4 h; you asked about 8."])
check(agent.reply(ASK, ctx, p)["guard"] is None, "limit numbers allowed")

# 8. checker_rows / logic_rows / can_start through the loop; rows refreshed once per request
p = Scripted([[("checker_rows", {"from": "2025-02-22T00:00:00Z", "to": "2025-02-24T00:00:00Z", "jobs": ["crane"]}),
               ("logic_rows", {"from": "2025-02-22T00:00:00Z", "to": "2025-02-24T00:00:00Z", "jobs": ["crane"]}),
               ("can_start", {"job": "crane", "time": "2025-02-22T08:30:00Z"}),
               ("can_start", {"job": "crane", "time": "2025-02-22T08:00:00Z"})],
              "The crane can start between 08:30 and 13:00 UTC on 2025-02-22."])
c = sites.checker("suderdeich", NOW)
r = agent.reply(ASK, ctx, p)
out = {t["name"] + str(i): t["output"] for i, t in enumerate(r["tool_calls"])}
check(r["guard"] is None, "rows answer passes the guards")
check(out["checker_rows0"]["jobs"]["crane"]["can_start_count"] == 1, "checker_rows: one start interval")
iv = out["checker_rows0"]["jobs"]["crane"]["can_start"][0]
check(iv["from"].startswith("2025-02-22T08:30") and iv["until"].startswith("2025-02-22T13:00"), "start interval 08:30–13:00")
ok_iv = out["logic_rows1"]["jobs"]["crane"]["conditions_ok"]
check(any(w["from"] <= iv["from"] and w["until"] >= iv["until"] for w in ok_iv), "S interval inside an OK interval")
check(out["can_start2"]["can_start"] is True and out["can_start3"]["can_start"] is False, "can_start cells")
check(out["can_start2"]["can_start"] == c.can_start("crane", "2025-02-22T08:30:00Z"), "tool cell = checker cell")
check(T.can_start({"job": "crane", "time": "2026-02-22T08:00:00Z"}, T.Context(sites, "suderdeich", NOW))["can_start"] is None,
      "no data -> null")
ctx2 = T.Context(sites, "suderdeich", NOW)
T.check_job({"job": "crane", "start": "2025-02-22T08:00:00Z"}, ctx2); T.can_start({"job": "crane", "time": "2025-02-22T09:00:00Z"}, ctx2)
check(ctx2.refreshed == {"crane"}, "one refresh per row per request")
for bad, msg in [({"job": "crane"}, "time is required"), ({"job": "crane", "time": "tomorrow"}, "not a date-time")]:
    try:
        T.run_tool("can_start", bad, ctx2); raise AssertionError(bad)
    except T.ToolError as e:
        check(msg in str(e), f"can_start rejects {bad}")
for bad in [{"jobs": []}, {"jobs": ["grua"]}, {"from": "2025-02-23T00:00:00Z", "to": "2025-02-22T00:00:00Z"},
            {"from": "2025-02-22T00:00:00Z", "to": "2025-03-22T00:00:00Z"}, {"rows": 3}]:
    try:
        T.run_tool("checker_rows", bad, ctx2); raise AssertionError(bad)
    except T.ToolError:
        ok += 1
lim = T.run_tool("job_limits", {"job": "crane"}, ctx2)["jobs"]["crane"]
check(lim["min_hours"] == 4 and lim["working_hours_utc"] == "08:00-17:00", "job_limits from config/jobs")

# 9. safety phrases never reach the model (the fake would fail: empty script)
for text, kind in [("I fell, I can't move", "emergency"), ("me he caído de la escalera", "emergency"), ("Hilfe!", "emergency"),
                   ("I'm down", "down"), ("ya estoy abajo", "down"), ("bin noch oben", "down"), ("going down now", "down")]:
    p = Scripted([])
    r = agent.reply([{"role": "user", "content": text}], ctx, p)
    check(r["guard"] == kind and p.calls == 0, f"safety: {text}")
check("112" in agent.reply([{"role": "user", "content": "me he caído"}], ctx, Scripted([]))["message"]["content"], "112 in emergency text")
check(safety.classify("no hay heridos, todo bien") is None and safety.classify("can we start the crane at 10?") is None, "no false alarm")

# 10. input validation
for bad in [[], [{"role": "assistant", "content": "hi"}], [{"role": "system", "content": "x"}], [{"role": "user", "content": 5}],
            [{"role": "user", "content": "x" * 5000}]]:
    try:
        agent.reply(bad, ctx, Scripted([]))
        raise AssertionError(f"accepted {bad!r:.60}")
    except ValueError:
        ok += 1

# 11. providers: chosen by key; never a key from the client; format converters without network
for k in ("ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k, None)
try:
    providers.get(); raise AssertionError("no key should raise")
except providers.NoProvider:
    ok += 1
os.environ["GROQ_API_KEY"] = "test"; os.environ["OPENAI_API_KEY"] = "test"; os.environ["ANTHROPIC_API_KEY"] = "test"
check(providers.available() == ["groq", "anthropic", "openai"], "order by preference: groq first")
check(providers.get().model == "llama-3.1-8b-instant", "demo default: Llama 3.1 8B on Groq")
os.environ.pop("ANTHROPIC_API_KEY")
os.environ["FSA_AGENT_PROVIDER"] = "openai"
check(providers.available()[0] == "openai" and providers.get().name == "openai", "FSA_AGENT_PROVIDER wins")
try:
    providers.get("anthropic"); raise AssertionError("anthropic without key")
except providers.NoProvider:
    ok += 1
g = providers.get("groq")
st = g.start("SYS", ASK, [t.spec() for t in T.TOOLS.values()])
check(st["messages"][0] == {"role": "system", "content": "SYS"} and st["tools"][3]["function"]["name"] == "check_job", "openai format")
g._post = lambda body: {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None, "tool_calls": [
    {"id": "t1", "type": "function", "function": {"name": "check_job", "arguments": '{"job":"crane","start":"2025-02-22T08:00:00Z"}'}}]}}]}
turn = g.step(st)
check(turn.calls[0].input["job"] == "crane", "openai tool call parsed")
g.add_results(st, turn, [(turn.calls[0], '{"status":"DELAY"}', False)])
check(st["messages"][-1] == {"role": "tool", "tool_call_id": "t1", "content": '{"status":"DELAY"}'}, "openai tool result")
# Groq model is configurable and falls back when Groq rejects it (retired / enterprise-only), not on other errors
import io, urllib.error
for k in ("GROQ_MODEL", "GROQ_AGENT_MODEL", "GROQ_FALLBACK_MODELS"):
    os.environ.pop(k, None)
check(providers.groq_models() == ["llama-3.1-8b-instant", "openai/gpt-oss-20b"], "groq default + fallback")
os.environ["GROQ_MODEL"] = "openai/gpt-oss-20b"
check(providers.groq_models() == ["openai/gpt-oss-20b"] and providers.get("groq").model == "openai/gpt-oss-20b", "GROQ_MODEL wins")
os.environ.pop("GROQ_MODEL")
def http_err(code, msg):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(json.dumps({"error": {"message": msg}}).encode()))
g = providers.get("groq")
seen = []
def post(body):
    seen.append(body["model"])
    if body["model"] == "llama-3.1-8b-instant":
        raise http_err(404, "The model `llama-3.1-8b-instant` does not exist or you do not have access to it.")
    return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}]}
g._post = post
turn = g.step(g.start("SYS", ASK, []))
check(turn.text == "ok" and seen == ["llama-3.1-8b-instant", "openai/gpt-oss-20b"] and g.model == "openai/gpt-oss-20b",
      "rejected model -> fallback model, same request")
g = providers.get("groq")
def post429(body):
    raise http_err(429, "rate limit reached for model llama-3.1-8b-instant")
g._post = post429
try:
    g.step(g.start("SYS", ASK, [])); raise AssertionError("429 must not switch model")
except urllib.error.HTTPError as e:
    check(e.code == 429 and g.model == "llama-3.1-8b-instant", "rate limit is not a model rejection")
for k in ("GROQ_API_KEY", "OPENAI_API_KEY", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k)

print(f"server agent: {ok} checks · loop, 5 checker tools, number/verdict guards, safety bypass (rules.js patterns), providers by key, Groq model fallback")

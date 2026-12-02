"""Server agent (ai/): loop, tools, guards, providers. Fake models only: no network, no API key.
Run: python3 tests/test_server_agent.py   Contract: docs/INTERFACES.md §10."""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from ai import agent, providers, safety, tools as T
from ai.providers import Call, Turn
from core import checker, consumer, engine, interfaces as I

pack = json.load(open(os.path.join(ROOT, "app", "packs", "crane_1.json")))
chk = checker.Checker(engine.Engine(consumer.Consumer(consumer.pack_source(pack))))
ctx = T.Context(chk, {"name": "Suderdeich", "lat": 54.2, "lon": 8.9}, "2025-02-22T06:00:00+00:00")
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
check([t["name"] for t in p.tools] == ["logic_matrix", "check_job", "job_limits"], "the three tools are offered")
check("2025-02-22T06:00:00" in p.system, "system prompt carries now")

# 2. a number the tools never returned -> fixed template from the checker result
p = Scripted([[("check_job", {"job": "crane", "start": "2025-02-22T08:00:00Z"})], "DELAY, wind will be 9.3 m/s."])
r = agent.reply(ASK, ctx, p)
check(r["guard"] == "numbers" and "9.3" not in r["message"]["content"], "invented number replaced")
check("DELAY" in r["message"]["content"] and "08:30" in r["message"]["content"], "template has verdict + earliest start")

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

# 8. logic_matrix through the loop
p = Scripted([[("logic_matrix", {"from": "2025-02-22T00:00:00Z", "to": "2025-02-24T00:00:00Z", "jobs": ["crane"]})],
              "The crane can start between 08:30 and 13:00 UTC on 2025-02-22."])
r = agent.reply(ASK, ctx, p)
check(r["guard"] is None and r["tool_calls"][0]["output"]["jobs"]["crane"]["can_start_count"] == 1, "logic_matrix tool")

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
os.environ["GROQ_API_KEY"] = "test"; os.environ["OPENAI_API_KEY"] = "test"
check(providers.available() == ["groq", "openai"], "order by preference")
os.environ["FSA_AGENT_PROVIDER"] = "openai"
check(providers.available()[0] == "openai" and providers.get().name == "openai", "FSA_AGENT_PROVIDER wins")
try:
    providers.get("anthropic"); raise AssertionError("anthropic without key")
except providers.NoProvider:
    ok += 1
g = providers.get("groq")
st = g.start("SYS", ASK, [t.spec() for t in T.TOOLS.values()])
check(st["messages"][0] == {"role": "system", "content": "SYS"} and st["tools"][1]["function"]["name"] == "check_job", "openai format")
g._post = lambda body: {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None, "tool_calls": [
    {"id": "t1", "type": "function", "function": {"name": "check_job", "arguments": '{"job":"crane","start":"2025-02-22T08:00:00Z"}'}}]}}]}
turn = g.step(st)
check(turn.calls[0].input["job"] == "crane", "openai tool call parsed")
g.add_results(st, turn, [(turn.calls[0], '{"status":"DELAY"}', False)])
check(st["messages"][-1] == {"role": "tool", "tool_call_id": "t1", "content": '{"status":"DELAY"}'}, "openai tool result")
for k in ("GROQ_API_KEY", "OPENAI_API_KEY", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k)

print(f"server agent: {ok} checks · loop, 3 tools, number/verdict guards, safety bypass (rules.js patterns), providers by key")

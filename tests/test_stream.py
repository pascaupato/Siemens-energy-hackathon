"""POST /api/chat/stream and /api/explain/stream (server-sent events): cards first, then guarded sentences, then done.
Fake streaming model in process: no network. Run: python3 tests/test_stream.py"""
import http.client, json, os, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
os.environ["FSA_KEYS"] = "ana=k-ana,manager=k-boss"
for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OLLAMA_MODEL", "AI_PROVIDER", "FSA_AGENT_PROVIDER"):
    os.environ.pop(k, None)
from ai import agent, cards as C, fast, providers, tools as T
from core.sites import Sites
import server

ok = 0


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


NOW = "2025-02-22T08:00:00+00:00"


class Streamer:
    name, model = "fake-stream", "s"

    def __init__(self, pieces, fail_after=None):
        self.pieces, self.fail_after, self.calls = pieces, fail_after, 0

    def say(self, system, user, max_tokens=80):
        return "".join(self.pieces)

    def say_stream(self, system, user, max_tokens=80):
        self.calls += 1
        for i, p in enumerate(self.pieces):
            if self.fail_after is not None and i >= self.fail_after:
                raise ConnectionError("model went away")
            yield p


# ---- 1. the guard on sentences split across pieces
cards = C.job_cards("crane", NOW, T.Context(Sites(), "suderdeich", NOW, "tech"))


def run(pieces, lang="en"):
    gen, out = fast.guarded_sentences(iter(pieces), cards, [], lang), []
    while True:
        try:
            out.append(next(gen))
        except StopIteration as s:
            return out, s.value


out, (text, g) = run(["DEL", "AY: wait ", "until 08:", "30 UTC.", " Gusts hit 3", "0.5 m/s. Then"])
check(out == ["DELAY: wait until 08:30 UTC."] and g == "numbers", "a split sentence is joined; one with a new number is dropped")
out, (text, g) = run(["Gusts are too high. ", "Start at 08:30 UTC.", "\nThird sentence is cut."])
check(out == ["Gusts are too high.", "Start at 08:30 UTC."] and g is None, "at most 2 sentences, newline ends a sentence")
out, (text, g) = run(["The rain ", "stops soon. Start at ", "08:30 UTC."])
check(out == ["Start at 08:30 UTC."] and g == "cause", "cause guard per sentence in the stream (rain is not the cause)")
out, (text, g) = run(["It is GO now."])
check(out == [agent.fallback_text(cards, "en")] and g == "verdict", "a verdict the cards do not show -> fixed lead")
out, (text, g) = run(["Check the ", "gusts at 9.3"])
check(out == [agent.fallback_text(cards, "en")] and g == "numbers", "the unfinished last piece is judged too (9.3 not in the cards)")

# ---- 2. HTTP: event order and content
srv = server.Server(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
fake = {"p": None}
real_get, providers.get = providers.get, lambda name=None: fake["p"]


def sse(path, body, key="k-ana"):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request("POST", path, json.dumps(body), {"X-FSA-Key": key, "Content-Type": "application/json"})
    r = c.getresponse()
    raw = r.read().decode()
    if not r.getheader("Content-Type", "").startswith("text/event-stream"):
        return r.status, json.loads(raw)
    evs = []
    for block in raw.strip().split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.split("\n"))
        evs.append((lines["event"], json.loads(lines["data"])))
    return r.status, evs


fast.CACHE.clear()
fake["p"] = Streamer(["DELAY: wait until ", "08:30 UTC. Gusts ", "reach 30.5 m/s."])
code, evs = sse("/api/chat/stream", {"messages": [{"role": "user", "content": "can I use the crane?"}], "now": NOW,
                                     "site": "suderdeich", "lang": "en"}, "k-boss")
names = [e for e, _ in evs]
check(code == 200 and names[0] == "cards" and names[-1] == "done" and set(names[1:-1]) == {"delta"}, f"order cards, delta.., done: {names}")
check(json.dumps(evs[0][1], sort_keys=True) == json.dumps(cards, sort_keys=True), "the streamed cards == the cards of check_job")
check([d for e, d in evs if e == "delta"] == ["DELAY: wait until 08:30 UTC."], "deltas are guarded sentences")
check(evs[-1][1]["text"] == "DELAY: wait until 08:30 UTC." and evs[-1][1]["guard"] == "numbers", "done carries the cleaned text")
code, again = sse("/api/chat/stream", {"messages": [{"role": "user", "content": "can I use the crane?"}], "now": NOW,
                                       "site": "suderdeich", "lang": "en"}, "k-boss")
check(again[0] == evs[0] and again[-1][1]["cached"] and fake["p"].calls == 1, "same question: cached, identical cards")
code, plain = 200, agent.reply([{"role": "user", "content": "can I use the crane?"}], T.Context(Sites(), "suderdeich", NOW, "manager"), fake["p"], lang="en")
check(json.dumps(plain["cards"], sort_keys=True) == json.dumps(evs[0][1], sort_keys=True), "stream and /api/chat give identical cards")

fake["p"] = Streamer(["Hay que esperar ", "hasta las 08:30 UTC."])
code, evs = sse("/api/explain/stream", {"site": "suderdeich", "now": NOW, "job": "inspection", "start": NOW, "lang": "es"})
check(code == 200 and evs[0][0] == "cards" and evs[0][1][0]["job"] == "inspection" and evs[-1][0] == "done", "explain stream: cards first")

fake["p"] = Streamer(["Hello"])
code, evs = sse("/api/chat/stream", {"messages": [{"role": "user", "content": "I'm down"}], "now": NOW, "site": "suderdeich"})
check(code == 200 and evs[-1][1]["path"] == "safety" and fake["p"].calls == 0, "safety phrase: fixed text, no model")

# ---- 3. failures: model dies mid-stream -> what passed + done; errors before the stream -> JSON (phone falls back)
fast.CACHE.clear()
fake["p"] = Streamer(["DELAY: wait until 08:30 UTC. ", "More"], fail_after=1)
code, evs = sse("/api/chat/stream", {"messages": [{"role": "user", "content": "crane now?"}], "now": NOW, "site": "suderdeich"}, "k-boss")
check(evs[-1][0] == "done" and evs[-1][1]["guard"] == "model_error" and evs[-1][1]["text"] == "DELAY: wait until 08:30 UTC.",
      "the model fails mid-stream: the sentences that passed + done (guard model_error)")
providers.get = real_get
code, out = sse("/api/chat/stream", {"messages": [{"role": "user", "content": "crane now?"}], "now": NOW, "site": "suderdeich"}, "k-boss")
check(code == 503 and "error" in out, "no model -> 503 JSON (the phone uses /api/chat, then its rules)")
code, out = sse("/api/chat/stream", {"messages": "nope", "now": NOW, "site": "suderdeich"})
check(code == 400, "bad input -> 400 JSON")
code, out = sse("/api/chat/stream", {"messages": []}, "wrong")
check(code == 401, "no key -> 401")
srv.shutdown()
print(f"stream: {ok} checks · SSE cards -> delta (guarded sentences) -> done, cache, safety, mid-stream failure, 400/401/503")

"""
Server agent for /api/chat, after "How to build an agent" (ampcode.com/notes/how-to-build-an-agent):
one loop, one model, a fixed list of tools.

    reply(messages, ctx) ->
        1. safety.route(last user message)  emergency / "I'm down" -> fixed text, the model is never called
        2. loop  (at most MAX_STEPS rounds)
               turn = model(system, conversation, tools)
               no tool calls -> stop
               run each call (tools.run_tool), send the results back
        3. guard the final text: every number must appear in a tool result or in what the user wrote, and every
           verdict word (GO / DELAY / NO-GO / NO_DATA) must be one the checker returned. Otherwise the answer is
           replaced by a fixed template built from the checker's result.

Stateless: the client sends the whole conversation (user/assistant text) every time and gets back one new assistant
message. Tool rounds stay inside the request. Contract: docs/INTERFACES.md §10.
"""
from __future__ import annotations

import json
import os
import re

from ai import cards as C, cause, fast, providers, safety
from ai.tools import TOOLS, Context, ToolError, run_tool

MAX_STEPS = 6                 # model rounds per request
MAX_MESSAGES = 40             # accepted from the client
KEEP_MESSAGES = 20            # sent to the model (the newest ones)
MAX_CHARS = 4000              # per message
FAST = os.environ.get("FSA_FAST", "1") != "0"   # ai/fast.py: mapped questions skip the tool loop (one short call)

SYSTEM = """You are the field safety assistant of a wind farm (site {site}). Now is {now} (UTC). \
The person you talk to is a {role}.
You answer questions about whether maintenance jobs can be done safely given the weather forecast.
Rules:
- Every verdict and every number comes from a tool. For any "can we / is it safe / when" question call check_job; \
for one time call can_start; for overviews call checker_rows (when a job can start) \
or logic_rows (when all its conditions hold); to explain limits call job_limits. Never guess or compute weather values yourself.
- State the verdict exactly as check_job returns it, in capitals: GO, DELAY, NO-GO or NO_DATA. With DELAY give \
earliest_start. With NO_DATA say there is no forecast for that time.
- Only write numbers and times that appear in tool results or in the user's messages. Write times as HH:MM UTC.
- You cannot confirm that someone is down, close a job or raise an emergency: the app's buttons do that.
- If the job or the time is unclear, ask one short question instead of calling a tool.
- The app shows the verdict, the per-condition table, the other windows and weather values as fixed cards built from \
your tool results. Do NOT repeat them as tables or lists. Write only 1 or 2 short, friendly sentences: what you \
checked and the next step. Answer in the user's language."""

NUM = re.compile(r"\d{1,2}:\d{2}|\d+(?:[.,]\d+)?")
VERDICT = re.compile(r"\b(NO[-_ ]GO|NO[-_ ]DATA|GO|DELAY)\b")


def _norm_num(s: str) -> str:
    if ":" in s:
        h, m = s.split(":")
        return f"{int(h)}:{m}"
    return f"{float(s.replace(',', '.')):g}"


def numbers(text: str) -> set[str]:
    return {_norm_num(x) for x in NUM.findall(text or "")}


def verdicts(text: str) -> set[str]:
    return {re.sub(r"[-_ ]", "_", v) for v in VERDICT.findall(text or "")}


def _fallback(trace: list[dict]) -> str:
    """Fixed answer from the last check_job result (no model wording)."""
    checks = [t["output"] for t in trace if t["name"] == "check_job" and "output" in t]
    if not checks:
        return ("I can't answer that with checked data. Ask me about one job and a time, "
                "e.g. “Can we use the crane tomorrow at 08:00?”.")
    r = checks[-1]
    t = lambda iso: iso[11:16]
    s = f"{r['job_name']}, {r['start'][:10]} {t(r['start'])} UTC: {r['status'].replace('NO_GO', 'NO-GO')}."
    if r["status"] == "DELAY":
        s += f" Earliest start {r['earliest_start'][:10]} {t(r['earliest_start'])} UTC."
    if r["windows"]:
        s += " Windows: " + ", ".join(f"{w['start'][:10]} {t(w['start'])}–{t(w['end'])}" for w in r["windows"][:3]) + " UTC."
    elif r["status"] == "NO_GO":
        s += f" No window of {r['min_hours']:g} h in the next {r['horizon_h']} h."
    return s


def guard(text: str | None, trace: list[dict], messages: list[dict], ctx: Context, strict: bool = True) -> tuple[str, str | None]:
    """(final text, guard name or None). Replaces the model's text when it fails a check. strict=False (the answer has
    cards): numbers are left to card_guard, which removes the sentences whose numbers the cards do not show."""
    if not text:
        return _fallback(trace), "no_answer"
    if not strict:
        said = verdicts(text)
        allowed = {t["output"]["status"] for t in trace if t["name"] == "check_job" and "output" in t}
        return (text, None) if said <= allowed or not said else (_fallback(trace), "verdict")
    facts = " ".join(json.dumps(t["output"]) for t in trace if "output" in t)
    facts += " " + " ".join(m["content"] for m in messages if m["role"] == "user") + " " + ctx.now
    if not numbers(text) <= numbers(facts):
        return _fallback(trace), "numbers"
    said = verdicts(text)
    allowed = {t["output"]["status"] for t in trace if t["name"] == "check_job" and "output" in t}
    if not said <= allowed:
        return _fallback(trace), "verdict"
    return text, None


def _validate(messages) -> list[dict]:
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty list of {role, content}")
    if len(messages) > MAX_MESSAGES:
        raise ValueError(f"at most {MAX_MESSAGES} messages")
    out = []
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError("each message is {role: 'user'|'assistant', content: string}")
        if len(m["content"]) > MAX_CHARS:
            raise ValueError(f"a message is longer than {MAX_CHARS} characters")
        out.append({"role": m["role"], "content": m["content"]})
    if out[-1]["role"] != "user":
        raise ValueError("the last message must be the user's")
    while out and out[0]["role"] != "user":          # providers want the conversation to start with the user
        out.pop(0)
    return out


def _loop(p, system: str, convo: list[dict], tools: list[str], ctx: Context, max_steps: int):
    """The model/tool loop: (last turn, trace of tool calls, rounds used). Only the named tools are offered or run."""
    st = p.start(system, convo, [TOOLS[n].spec() for n in tools])
    trace: list[dict] = []
    turn, steps = None, 0
    for steps in range(1, max_steps + 1):
        turn = p.step(st)
        if not turn.calls:
            break
        results = []
        for c in turn.calls:
            try:
                if c.name not in tools:
                    raise ToolError(f"tool {c.name!r} is not available here; tools: {', '.join(tools)}")
                out, err = run_tool(c.name, c.input, ctx), False
                trace.append({"name": c.name, "input": c.input, "output": out})
            except ToolError as e:
                out, err = {"error": str(e)}, True
                trace.append({"name": c.name, "input": c.input, "error": str(e)})
            results.append((c, json.dumps(out), err))
        p.add_results(st, turn, results)
    return turn, trace, steps


LEAD = {"en": "Here is the check.", "es": "Aquí tienes la comprobación.", "de": "Hier ist die Prüfung."}
_SENT = re.compile(r"(?<=[.!?])\s+")


def short(text: str | None, n: int = 2, max_chars: int = 300) -> str | None:
    """At most n sentences of plain text: tables, list lines and headings are dropped (the cards carry the data)."""
    if not text:
        return text
    lines = [l.strip() for l in text.splitlines()]
    keep = [l for l in lines if l and not l.startswith(("|", "#", "-", "*", "•")) and not re.match(r"^\d+[.)]\s", l)]
    out = " ".join(_SENT.split(" ".join(keep))[:n]).strip()
    return (out[:max_chars].rsplit(" ", 1)[0] + "…") if len(out) > max_chars else (out or None)


def allowed_numbers(cards: list, extra: str = "") -> set[str]:
    """Every number the cards can show, as numbers() normalises them: the raw values, the values at 0/1/2 decimals
    (the phone's fixed decimals), margins as percent, and the hours/minutes/days of every card time; plus `extra`
    (what the user wrote)."""
    out = numbers(json.dumps(cards) + " " + (extra or ""))

    def walk(x, key=""):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            for d in (0, 1, 2):
                out.add(f"{round(float(x), d):g}")
            if "margin" in key:
                out.add(f"{round(float(x) * 100):g}")
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
    walk(cards)
    return out


def fallback_text(cards: list, lang: str | None) -> str:
    """When no model sentence survives: the fixed sentence of the verdict (ai/cause.template), else a short lead."""
    return cause.template(cards, lang) or LEAD.get(lang or "en", LEAD["en"])


class SentenceGuard:
    """Judges one sentence of the text that goes with the cards. Returns None (keep) or the guard name:
    numbers  a number the cards (or the user) do not show;  verdict  a verdict word the cards do not show;
    cause    a weather variable the cards do not give as the cause (ai/cause.py; GO: none may be named);
    limit    "over / within the limit" against what the data says (cause.limit_facts)."""

    def __init__(self, cards: list, messages: list[dict], facts: dict | None = None):
        self.ok = allowed_numbers(cards, " ".join(m["content"] for m in messages if m["role"] == "user"))
        self.facts = facts if facts is not None else cause.limit_facts(cards)
        self.shown = {c["status"] for c in cards if c["type"] == "verdict"} | ({"NO_DATA"} if any(c["type"] == "no_data" for c in cards) else set())
        self.causes = cause.allowed(cards)

    def __call__(self, sentence: str) -> str | None:
        if not numbers(sentence) <= self.ok:
            return "numbers"
        if not verdicts(sentence) <= self.shown:
            return "verdict"
        if not cause.named(sentence) <= self.causes:
            return "cause"
        if cause.BAD_WORDS.search(cause.norm(sentence)):
            return "wording"
        if cause.claim_wrong(sentence, self.facts) or cause.advice_wrong(sentence, self.facts, bool(self.shown - {"NO_DATA"})):
            return "limit"
        return None


def card_guard(text: str | None, cards: list, messages: list[dict], lang: str | None) -> tuple[str, str | None]:
    """The text that goes with cards, sentence by sentence through SentenceGuard; a failing sentence is removed.
    Nothing left -> the fixed sentence of the verdict (fallback_text)."""
    if not text:
        return fallback_text(cards, lang), "no_answer"
    judge, keep, g = SentenceGuard(cards, messages), [], None
    for x in _SENT.split(text.strip()):
        why = judge(x)
        if why:
            g = g or why
        else:
            keep.append(cause.tidy(x, cards, lang))
    out = " ".join(keep).strip()
    if not out:
        return fallback_text(cards, lang), g or "no_answer"
    return out, g


def _finish(text, g, trace, ctx: Context, lang: str | None, msgs: list[dict] | None = None):
    """Cards from the tool results. With cards, the model's text passes card_guard (numbers only from the cards);
    when it was already replaced (g), a short lead instead of the long English template (the cards carry the data)."""
    cards = C.build(trace, ctx)
    if cards and g:
        text = fallback_text(cards, lang)
    elif cards:
        text, g = card_guard(text, cards, msgs or [], lang)
    return text, g, cards


def reply(messages, ctx: Context, provider=None, max_steps: int = MAX_STEPS, lang: str | None = None) -> dict:
    """One new assistant message for the conversation. ValueError on bad input, providers.NoProvider without a key."""
    msgs = _validate(messages)
    hit = safety.route(msgs[-1]["content"])
    if hit:
        return {"message": {"role": "assistant", "content": hit["text"]}, "guard": hit["guard"],
                "tool_calls": [], "provider": None, "model": None, "steps": 0, "text": hit["text"], "cards": [], "path": "safety"}
    p = provider or providers.get()
    if FAST:
        f = fast.answer(msgs[-1]["content"], ctx, p, lang, msgs)
        if f:
            return {"message": {"role": "assistant", "content": f["text"]}, "guard": f["guard"], "tool_calls": f["tool_calls"],
                    "provider": p.name, "model": getattr(p, "model", None), "steps": 0 if f["cached"] else 1,
                    "text": f["text"], "cards": f["cards"], "path": "fast"}
    convo = msgs[-KEEP_MESSAGES:]
    while convo[0]["role"] != "user":
        convo.pop(0)
    system = SYSTEM.format(site=ctx.site, now=ctx.now,
                           role="site manager" if ctx.role == "manager" else "technician")
    turn, trace, steps = _loop(p, system, convo, list(TOOLS), ctx, max_steps)
    if turn is None or turn.calls:                   # still calling tools after max_steps
        text, g = _fallback(trace), "max_steps"
    elif turn.stop == "refusal":
        text, g = _fallback(trace), "refusal"
    else:
        text, g = guard(short(turn.text), trace, msgs, ctx, strict=not C.build(trace, ctx))
    text, g, cards = _finish(text, g, trace, ctx, lang, msgs)
    return {"message": {"role": "assistant", "content": text}, "guard": g, "tool_calls": trace,
            "provider": p.name, "model": getattr(p, "model", None), "steps": steps, "text": text, "cards": cards, "path": "agent"}


def reply_stream(messages, ctx: Context, provider=None, lang: str | None = None):
    """/api/chat/stream: the same answer as reply(), as events ("cards", list), ("delta", str)..., ("done", dict).
    Safety phrases first (no model); mapped questions stream the model's sentences through the guard; anything else
    runs the agent loop and is sent as one delta. ValueError / NoProvider are raised before the first event."""
    msgs = _validate(messages)
    if safety.route(msgs[-1]["content"]) or not FAST:
        r = reply(msgs, ctx, provider, lang=lang)
    else:
        p = provider or providers.get()
        got = False
        for ev in fast.answer_stream(msgs[-1]["content"], ctx, p, lang, msgs):
            got = True
            yield ev
        if got:
            return
        r = reply(msgs, ctx, p, lang=lang)
    yield "cards", r["cards"]
    yield "delta", r["text"]
    yield "done", {"text": r["text"], "guard": r["guard"], "path": r["path"], "cached": False}


def explain_stream(job: str, start: str, lang: str, ctx: Context, provider=None):
    """/api/explain/stream: explain() as events (see reply_stream)."""
    lang = lang if lang in LANGS else "en"
    p = provider or providers.get()
    got = False
    if FAST:
        for ev in fast.answer_stream(f"Why is job {job} at {start} this verdict?", ctx, p, lang,
                                     intent={"kind": "job", "job": job, "start": start}):
            got = True
            yield ev
    if not got:
        r = explain(job, start, lang, ctx, p)
        yield "cards", r["cards"]
        yield "delta", r["text"]
        yield "done", {"text": r["text"], "guard": r["guard"], "path": r["path"], "cached": False}


# ---------------------------------------------------------------- /api/explain
EXPLAIN_TOOLS = ["check_job", "job_limits", "can_start", "checker_rows", "window_report", "best_window", "delay_options", "first_failure"]   # read-only
LANGS = {"en": "English", "es": "Spanish", "de": "German"}
EXPLAIN_SYSTEM = """You explain one safety verdict of a wind farm (site {site}) to a {role}. Now is {now} (UTC).
Steps: call check_job with the job and the start given; call job_limits for that job; you may call can_start or \
checker_rows to look at other times. Never guess or compute weather values yourself.
The app shows the verdict, the per-condition table and the other windows as cards built from your tool results.
Then write 2 to 4 short sentences in {lang}, plain text, no lists or tables:
1. the verdict exactly as check_job returns it (GO, DELAY, NO-GO or NO_DATA) and why;
2. which limit is closest (or broken) in the job's window;
3. what to watch during the job, or when it can be done instead (DELAY: earliest_start).
Only write numbers and times that appear in tool results or in the request. Write times as HH:MM UTC."""


def explain(job: str, start: str, lang: str, ctx: Context, provider=None, max_steps: int = MAX_STEPS) -> dict:
    """2-4 sentences on why `job` at `start` gets its verdict. Same loop and guards as reply(); fixed prompt; only the
    read-only checker tools. ValueError on bad input, providers.NoProvider without a model key."""
    lang = lang if lang in LANGS else "en"
    p = provider or providers.get()
    if FAST:
        q = f"Why is job {job} at {start} this verdict?"
        f = fast.answer(q, ctx, p, lang, intent={"kind": "job", "job": job, "start": start})
        if f:
            return {"text": f["text"], "cards": f["cards"], "guard": f["guard"], "lang": lang,
                    "tool_calls": [t["name"] for t in f["tool_calls"]], "provider": p.name,
                    "model": getattr(p, "model", None), "steps": 0 if f["cached"] else 1, "path": "fast"}
    ask = (f"Explain the verdict for job {job} starting at {start} (horizon {ctx.horizon_h} h). "
           f"Answer in {LANGS[lang]}.")
    msgs = [{"role": "user", "content": ask}]
    system = EXPLAIN_SYSTEM.format(site=ctx.site, now=ctx.now, lang=LANGS[lang],
                                   role="site manager" if ctx.role == "manager" else "technician")
    turn, trace, steps = _loop(p, system, msgs, EXPLAIN_TOOLS, ctx, max_steps)
    if turn is None or turn.calls:
        text, g = _fallback(trace), "max_steps"
    elif turn.stop == "refusal":
        text, g = _fallback(trace), "refusal"
    elif not any(t["name"] == "check_job" and "output" in t for t in trace):
        text, g = _fallback(trace), "no_check"          # an explanation must rest on the checker's verdict
    else:
        text, g = guard(short(turn.text, 4, 600), trace, msgs, ctx, strict=not C.build(trace, ctx))
    text, g, cards = _finish(text, g, trace, ctx, lang, msgs)
    return {"text": text, "cards": cards, "guard": g, "lang": lang, "tool_calls": [t["name"] for t in trace],
            "provider": p.name, "model": getattr(p, "model", None), "steps": steps, "path": "agent"}

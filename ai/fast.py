"""
Fast path for /api/chat and /api/explain (3 Dec: the full tool loop takes 15-20 s on a laptop model).

    1. classify(question)   keywords only (no model): which job, which day/time, weather or a verdict
    2. run(intent)          the SERVER calls the read-only tools itself (check_job / weather) -> cards (ai/cards.py)
    3. narrate(cards)       ONE short model call, no tool schemas: the cards as compact JSON, "write 1-2 plain
                            sentences, no new numbers", max ~80 tokens. Then agent.card_guard as on the slow path.

The cards are the same on both paths (they come from the same tool results); only questions the keywords cannot map
go to the full agent loop. Answers are cached per (site, now, intent, lang, provider): the forecast for one `now` is
fixed, so the same question gives the same answer.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import unicodedata

from ai import cards as C, cause
from ai.tools import Context, ToolError, _specs, iso, run_tool, step_index, step_time

MAX_TOKENS = 80
CACHE: dict = {}
_LOCK = threading.Lock()
LANG_NAMES = {"en": "English", "es": "Spanish", "de": "German"}

GLOSSARY = {   # the verdict words in plain language (a 7B model wrote "La vereda" for "the verdict")
    "es": "\nPalabras fijas: GO = «Se puede empezar», DELAY = «Esperar», NO_GO = «No se puede», NO_DATA = «Sin datos». "
          "No uses «vereda».",
    "de": "\nFeste Wörter: GO = «Kann beginnen», DELAY = «Warten», NO_GO = «Nicht möglich», NO_DATA = «Keine Daten».",
}
NARRATE = """You write for a wind-farm field technician (not a computer expert). The app already shows the cards \
below: the safety verdict, the limits table, other windows or the weather. The verdict comes from the checker and is \
final; you never decide or change it. Safety first.
Write 1 or 2 short, plain sentences in {lang}: what the verdict means for the job and the next step. No lists, no \
tables, no markdown. Use ONLY numbers and times that appear in the cards (times as HH:MM UTC). Do not add numbers. \
Name only the cause given below; never name another weather variable."""

SYN = {   # extra words per job (the names in config/jobs/ are matched too)
    "crane": ["crane", "grua", "kran"],
    "site_access": ["site access", "access", "acceso", "zufahrt", "zugang"],
    "inspection": ["inspection", "inspeccion", "inspektion"],
    "blade_replacement": ["blade replacement", "replace the blade", "cambio de pala", "sustitucion de pala", "blattwechsel", "blatttausch"],
    "blade_delamination": ["delamination", "delaminacion", "delaminierung"],
    "major_corrective": ["major corrective", "correctivo mayor", "correctivo", "grossreparatur"],
}
WEATHER_WORDS = {
    "wind_speed": ["wind", "viento"], "wind_gust": ["gust", "rachas", "racha", "boen"],
    "precipitation": ["rain", "lluvia", "llueve", "regen"], "lightning": ["lightning", "storm", "rayos", "tormenta", "blitz", "gewitter"],
    "temperature": ["temperature", "temperatura", "cold", "frio", "kalt"], "humidity": ["humidity", "humedad", "feuchte"],
    "blade_ice": ["ice", "hielo", "eis"],
}
GENERAL_WEATHER = ["weather", "forecast", "tiempo", "prevision", "wetter", "vorhersage", "conditions", "condiciones"]
TEN_MIN = re.compile(r"\b10[ -]?(min|minute|minutes|minutos|minuten)\b|\bcada 10\b|\balle 10\b")


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _has(t: str, w: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t) is not None


def _jobs(t: str, ctx: Context) -> list[str]:
    out = []
    for j, s in _specs(ctx).items():
        words = [j.replace("_", " "), *[norm(n) for n in (s.get("name") or {}).values()], *SYN.get(j, [])]
        if any(_has(t, w) for w in words if w):
            out.append(j)
    # "blade replacement" also contains no other job; "access" inside "site access" is the same job
    return out


def _when(t: str, now: str) -> tuple[str, bool]:
    """(ISO start, explicit?) from 'tomorrow at 9', 'mañana a las 08:30', 'um 14 Uhr', '10:00'. UTC, like the app."""
    base = step_time(step_index(now))
    day = 0
    if re.search(r"\b(day after tomorrow|pasado manana|ubermorgen)\b", t):
        day = 2
    elif re.search(r"\btomorrow\b|\bmorgen\b", t) or (re.search(r"\bmanana\b", t) and not re.search(r"\b(la|esta|por la|de la) manana\b", t)):
        day = 1
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", t) or re.search(r"\b(?:at|a las|las|um|@)\s*(\d{1,2})(?:\s*(?:h|uhr|am|pm))?\b", t)
    if m:
        h, mi = int(m.group(1)), int(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) else 0
        if re.search(r"\b%d\s*pm\b" % h, t) and h < 12:
            h += 12
        if h > 23 or mi > 59:
            return iso(base), False
        d = base.replace(hour=h, minute=mi) + dt.timedelta(days=day)
        return iso(step_time(step_index(d.isoformat()))), True
    if day:
        d = base.replace(hour=8, minute=0) + dt.timedelta(days=day)     # "tomorrow": the start of the working day
        return iso(d), True
    return iso(base), False


def classify(text: str, ctx: Context) -> dict | None:
    """{kind: "job", job, start} | {kind: "weather", variables, from, step} | None (-> the full agent loop)."""
    t = norm(text)
    jobs = _jobs(t, ctx)
    start, explicit = _when(t, ctx.now)
    if len(jobs) == 1:
        return {"kind": "job", "job": jobs[0], "start": start}
    if jobs:
        return None                                          # several jobs: the loop compares them
    vs = [v for v, ws in WEATHER_WORDS.items() if any(_has(t, w) for w in ws)]
    if vs or any(_has(t, w) for w in GENERAL_WEATHER):
        if "wind_speed" in vs and "wind_gust" not in vs:
            vs.append("wind_gust")                           # wind is always shown with its gusts
        order = list(WEATHER_WORDS)
        return {"kind": "weather", "variables": sorted(vs, key=order.index) or None, "from": start,
                "step": "10m" if TEN_MIN.search(t) else "1h"}
    return None


def run(intent: dict, ctx: Context) -> list[dict]:
    """The tool calls of the intent, made by the server, as a trace (the same shape the agent loop records)."""
    if intent["kind"] == "job":
        calls = [("check_job", {"job": intent["job"], "start": intent["start"]})]
    else:
        args = {"from": intent["from"], "step": intent["step"]}
        if intent.get("variables"):
            args["variables"] = intent["variables"]
        calls = [("weather", args)]
    trace = []
    for name, args in calls:
        try:
            trace.append({"name": name, "input": args, "output": run_tool(name, args, ctx)})
        except ToolError as e:
            trace.append({"name": name, "input": args, "error": str(e)})
    return trace


def compact(cards: list) -> str:
    """The cards for the model: compact JSON without the per-language names."""
    slim = [{k: (v["en"] if k == "name" and isinstance(v, dict) else v) for k, v in c.items()} for c in cards]
    return json.dumps(slim, separators=(",", ":"), sort_keys=True)


def narrate(p, cards: list, question: str, lang: str | None, messages: list[dict]) -> tuple[str, str | None]:
    """One short model call over the cards, then agent.card_guard. A model error -> the fixed lead (cards stay)."""
    from ai import agent
    system = NARRATE.format(lang=LANG_NAMES.get(lang or "", "the language of the question")) + GLOSSARY.get(lang or "", "")
    user = f"Question: {question}\n{cause.hint(cards)}\nCards: {compact(cards)}"
    try:
        text = p.say(system, user, MAX_TOKENS)
    except Exception:  # noqa: BLE001  the cards carry the answer; the sentence is only wording
        return agent.fallback_text(cards, lang), "model_error"
    return agent.card_guard(agent.short(text), cards, messages, lang)


def answer(question: str, ctx: Context, p, lang: str | None, messages: list[dict] | None = None,
           intent: dict | None = None) -> dict | None:
    """{text, cards, guard, intent, tool_calls, path: "fast", cached} or None when the question is not mapped."""
    if not hasattr(p, "say"):
        return None
    intent = intent or classify(question, ctx)
    if not intent:
        return None
    key = (ctx.site, ctx.now, ctx.role, json.dumps(intent, sort_keys=True), lang, p.name, getattr(p, "model", None))
    with _LOCK:
        hit = CACHE.get(key)
    if hit:
        return {**hit, "cached": True}
    trace = run(intent, ctx)
    cards = C.build(trace, ctx)
    if not cards:
        return None
    text, g = narrate(p, cards, question, lang, messages or [{"role": "user", "content": question}])
    out = {"text": text, "cards": cards, "guard": g, "intent": intent, "tool_calls": trace, "path": "fast"}
    if g != "model_error":                               # a failed call is retried next time
        with _LOCK:
            if len(CACHE) > 500:
                CACHE.clear()
            CACHE[key] = out
    return {**out, "cached": False}


# ---------------------------------------------------------------- streaming (/api/chat/stream, /api/explain/stream)
_END = re.compile(r"[.!?](?=\s)|\n")


def guarded_sentences(pieces, cards: list, messages: list[dict], lang: str | None, max_sentences: int = 2):
    """Text pieces as the model writes them -> whole sentences that pass the guard, one at a time. A sentence with a
    number the cards do not show, or a verdict they do not show, is dropped. Returns (via StopIteration.value)
    (text, guard name or None)."""
    from ai import agent
    sentence_guard, out, g, buf = agent.SentenceGuard(cards, messages), [], None, ""

    def judge(sentence):
        nonlocal g
        s = sentence.strip().lstrip("#*-•|> ").strip()
        if not s:
            return None
        why = sentence_guard(s)
        if why:
            g = g or why
            return None
        return cause.tidy(s, cards, lang)

    try:
        for piece in pieces:
            buf += piece
            while len(out) < max_sentences:
                m = _END.search(buf)
                if not m:
                    break
                sentence, buf = buf[:m.end()], buf[m.end():]
                s = judge(sentence)
                if s:
                    out.append(s)
                    yield s
            if len(out) >= max_sentences:
                break
    except Exception:  # noqa: BLE001  the model failed mid-way: keep what passed, the cards carry the answer
        g = g or "model_error"
    tail = buf.strip()                                   # a finished last sentence counts; an unfinished tail
    if tail and len(out) < max_sentences and (not out or tail[-1] in ".!?"):   # only when nothing else passed
        s = judge(buf)
        if s:
            out.append(s)
            yield s
    if not out:
        lead = agent.fallback_text(cards, lang)
        out.append(lead)
        g = g or "no_answer"
        yield lead
    return " ".join(out), g


def answer_stream(question: str, ctx: Context, p, lang: str | None, messages: list[dict] | None = None,
                  intent: dict | None = None):
    """Events of one mapped answer: ("cards", cards) at once, ("delta", sentence) per guarded sentence,
    ("done", {text, guard, cards, intent, path}). Yields nothing when the question is not mapped."""
    if not hasattr(p, "say"):
        return
    intent = intent or classify(question, ctx)
    if not intent:
        return
    messages = messages or [{"role": "user", "content": question}]
    key = (ctx.site, ctx.now, ctx.role, json.dumps(intent, sort_keys=True), lang, p.name, getattr(p, "model", None))
    with _LOCK:
        hit = CACHE.get(key)
    if hit:
        yield "cards", hit["cards"]
        yield "delta", hit["text"]
        yield "done", {"text": hit["text"], "guard": hit["guard"], "intent": intent, "path": "fast", "cached": True}
        return
    trace = run(intent, ctx)
    cards = C.build(trace, ctx)
    if not cards:
        return
    yield "cards", cards
    system = NARRATE.format(lang=LANG_NAMES.get(lang or "", "the language of the question")) + GLOSSARY.get(lang or "", "")
    user = f"Question: {question}\n{cause.hint(cards)}\nCards: {compact(cards)}"
    pieces = p.say_stream(system, user, MAX_TOKENS) if hasattr(p, "say_stream") else iter([p.say(system, user, MAX_TOKENS)])
    gen = guarded_sentences(pieces, cards, messages, lang)
    while True:
        try:
            yield "delta", next(gen)
        except StopIteration as stop:
            text, g = stop.value
            break
    out = {"text": text, "cards": cards, "guard": g, "intent": intent, "tool_calls": trace, "path": "fast"}
    if g != "model_error":
        with _LOCK:
            if len(CACHE) > 500:
                CACHE.clear()
            CACHE[key] = out
    yield "done", {"text": text, "guard": g, "intent": intent, "path": "fast", "cached": False}

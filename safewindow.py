#!/usr/bin/env python3
"""SafeWindow: from forecast to decision, even without coverage.

Pipeline: provider (API/simulated) -> rules engine -> explanation / what-if / watch / planner.
The decision (PROCEED / DELAY / STOP) is deterministic and auditable. The LLM (optional)
only translates questions and phrases answers; it never decides.

Commands:
    python safewindow.py serve                 # web app at http://localhost:8000
    python safewindow.py raw                   # show the raw API response + suggested field mapping
    python safewindow.py assess --role technician --task 2 --day 0 --start 8
    python safewindow.py watch --now 12:30     # lightning countdown
    python safewindow.py plan --tasks 4,5,6    # sequential day plan
    python safewindow.py ask "Can I repair the blade tomorrow at 10?"
    python safewindow.py pack                  # offline pack (JSON) for the phone
Everything you need to change on hackathon day is in config.json.
"""

import argparse, csv, io, json, math, os, re, sys, time, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
LIM, TASKS, SITES = CFG["limits"], CFG["tasks"], CFG["sites"]
FIRST, LAST = 6, 20  # hours analysed: 06:00 .. 20:00
CACHE = os.path.join(HERE, ".forecast_cache")
UNITS = {
    "wind": "m/s",
    "gust": "m/s",
    "light": "%",
    "rain": "mm/h",
    "temp": "°C",
    "hum": "%",
}
SCENARIOS = [  # simulated days: wind offset, first lightning hour, rain, humidity offset
    {"w": 0.0, "l": 14, "r": 0.0, "h": 0},
    {"w": 4.5, "l": 99, "r": 0.9, "h": 9},
    {"w": -1.0, "l": 99, "r": 0.0, "h": -3},
]


# ---------------------------------------------------------------- 1. Providers
def sim_forecast(site, day):
    s, d, out = SITES[site], SCENARIOS[day], []
    for h in range(FIRST, LAST + 1):
        w = max(0.0, 4 + (h - 6) * 0.15 + 1.2 * math.sin(h * 1.3) + s["w"] + d["w"])
        hum = 86 - (2.2 * (h - 6) if h <= 14 else 17.6 - 2 * (h - 14)) + d["h"]
        out.append(
            {
                "hour": h,
                "wind": round(w, 1),
                "gust": round(w * 1.3, 1),
                "light": min(80, (h - d["l"] + 1) * 14) if h >= d["l"] else 0,
                "rain": round(d["r"] + (0.6 if d["r"] and h > 15 else 0), 1),
                "temp": round(2 + 6 * math.sin((h - 6) / 14 * math.pi) + s["t"], 1),
                "hum": min(99, round(hum)),
            }
        )
    return out


def dig(obj, path):
    for k in [p for p in path.split(".") if p]:
        obj = obj[int(k)] if isinstance(obj, list) else obj[k]
    return obj


def fetch_raw(site):
    """Calls the real API using config.json (URL, key header/param, lat/lon names)."""
    a = CFG["api"]
    q = {
        a["params"].get("lat", "lat"): SITES[site]["lat"],
        a["params"].get("lon", "lon"): SITES[site]["lon"],
    }
    q.update(a.get("extra_params", {}))
    headers, auth = {}, a.get("auth", {})
    if auth.get("value"):
        if auth.get("header"):
            headers[auth["header"]] = auth["value"]
        if auth.get("query_param"):
            q[auth["query_param"]] = auth["value"]
    url = a["base_url"].rstrip("/") + a["endpoint"] + "?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(
        urllib.request.Request(url, headers=headers), timeout=10
    ) as r:
        body = r.read().decode("utf-8")
    try:
        return json.loads(body)
    except ValueError:  # CSV response
        return list(csv.DictReader(io.StringIO(body)))


def rows_from_raw(raw, day):
    a, target, out = CFG["api"], date.today() + timedelta(days=day), {}
    for r in dig(raw, a.get("records_path", "")):
        dt = None
        if a.get("time_field"):
            dt = datetime.fromisoformat(str(r[a["time_field"]]).replace("Z", "+00:00"))
            if dt.date() != target:
                continue
        h = dt.hour if dt else int(r["hour"])
        if FIRST <= h <= LAST:
            out[h] = {
                "hour": h,
                **{
                    v: float(r[f]) * a["factors"].get(v, 1) + a["offsets"].get(v, 0)
                    for v, f in a["fields"].items()
                },
            }
    miss = [h for h in range(FIRST, LAST + 1) if h not in out]
    if miss:
        raise ValueError(f"API data lacks hours {miss} for day {day}")
    return [out[h] for h in range(FIRST, LAST + 1)]


def forecast(site, day):
    """Returns (rows, source). source = sim | api | cache. Falls back to cache offline."""
    if CFG["provider"] == "sim":
        return sim_forecast(site, day), "sim"
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{site}_{day}.json")
    try:
        rows = rows_from_raw(fetch_raw(site), day)
        json.dump({"t": time.time(), "rows": rows}, open(path, "w"))
        return rows, "api"
    except Exception as e:
        if os.path.exists(path):
            return json.load(open(path))["rows"], "cache"
        raise RuntimeError(f"API failed and no cache: {e}")


def build_pack(site):
    """Everything the phone needs to work OFFLINE: rules + 3 days of forecast."""
    days, src = [], "sim"
    for d in range(3):
        rows, src = forecast(site, d)
        days.append(rows)
    return {
        "site": SITES[site]["name"],
        "generated": datetime.now().isoformat(timespec="minutes"),
        "source": src,
        "limits": LIM,
        "temp_caution": CFG["temp_caution"],
        "caution": CFG["caution_ratio"],
        "default_caution": CFG["default_caution"],
        "wrap": CFG["wrapup_minutes"],
        "tasks": TASKS,
        "days": days,
    }


# ---------------------------------------------------------------- 2. Rules engine
def ratio(var, x):  # >= 1 means the limit is violated
    if var == "temp":  # minimum limit (> -5 °C)
        return 1.0 if x <= LIM["temp"] else 0.85 if x <= CFG["temp_caution"] else 0.0
    return x / LIM[var]


def eval_hour(row, vs):
    lv, rs = 0, []
    for v in vs:
        r = ratio(v, row[v])
        if r >= 1:
            lv = 2
            rs.append((v, row[v]))
        elif r >= CFG["caution_ratio"].get(v, CFG["default_caution"]):
            lv = max(lv, 1)
            rs.append((v, row[v]))
    return lv, rs


def find_window(levels, need, after=FIRST):
    for s in range(after, LAST - need + 2):
        if all(levels[h] == 0 for h in range(s, s + need)):
            e = s + need
            while e <= LAST and levels[e] == 0:
                e += 1
            return s, max(s + need, min(e, LAST))
    return None


def assess(rows, task, start):
    per = {r["hour"]: eval_hour(r, task["vars"]) for r in rows}
    levels, worst, why = {h: p[0] for h, p in per.items()}, 0, []
    if start + task["hours"] - 1 > LAST:
        worst = 2
    else:
        for h in range(start, start + task["hours"]):
            if per[h][0] > worst:
                worst, why = per[h]
    win = find_window(levels, task["hours"])
    return {
        "decision": "PROCEED" if worst == 0 else "DELAY" if win else "STOP",
        "window": win,
        "reasons": why,
        "levels": levels,
    }


# ---------------------------------------------------------------- 3. Creative features
def lightning_watch(rows, now, wrap=None):
    """Countdown to the lightning limit. now = float hour (12.5 = 12:30). Interpolates linearly."""
    wrap, L = CFG["wrapup_minutes"] if wrap is None else wrap, LIM["light"]
    now = min(max(now, FIRST), LAST)
    v = lambda h: rows[min(max(h, FIRST), LAST) - FIRST]["light"]
    h0 = int(now)
    if v(h0) + (v(h0 + 1) - v(h0)) * (now - h0) >= L:
        return {"state": "stop"}
    for h in range(h0, LAST):
        a, b = v(h), v(h + 1)
        if a < L <= b:
            t = h + (L - a) / (b - a)
            if t >= now:
                m = round((t - now) * 60)
                return {"state": "wrap" if m <= wrap else "ok", "minutes": m}
    return {"state": "clear"}


def plan_day(rows_by_day, day, task_idx):
    """Single crew, sequential: longest jobs first, each in the earliest safe window after the previous."""
    jobs = sorted((TASKS[i] for i in task_idx), key=lambda t: -t["hours"])
    cursor, plan, left = FIRST, [], []
    for t in jobs:
        levels = {r["hour"]: eval_hour(r, t["vars"])[0] for r in rows_by_day[day]}
        w = find_window(levels, t["hours"], cursor)
        if w:
            plan.append({"task": t["name"], "from": w[0], "to": w[0] + t["hours"]})
            cursor = w[0] + t["hours"]
        else:
            left.append(t["name"])
    return {"plan": plan, "unscheduled": left}


# ---- natural-language what-if (rule-based parser; LLM is optional on top)
DAYW = [
    (
        2,
        [
            "day after tomorrow",
            "pasado mañana",
            "pasado manana",
            "übermorgen",
            "uebermorgen",
            "i overmorgen",
            "overmorgen",
            "in 2 days",
            "en 2 días",
        ],
    ),
    (1, ["tomorrow", "mañana", "manana", "demà", "morgen", "i morgen", "imorgen"]),
    (0, ["today", "hoy", "avui", "heute", "i dag", "idag"]),
]
TASKW = [
    (4, ["delamin"]),
    (
        5,
        [
            "tower",
            "nacelle",
            "torre",
            "góndola",
            "gondola",
            "turm",
            "gondel",
            "tårn",
            "inspect",
            "inspecc",
            "inspektion",
        ],
    ),
    (2, ["crane", "grúa", "grua", "kran"]),
    (0, ["access", "acceso", "zugang", "adgang", "accés"]),
    (1, ["maintenance", "mantenim", "wartung", "vedligehold"]),
    (
        3,
        [
            "blade",
            "pala",
            "rotorblatt",
            "blatt",
            "vinge",
            "replace",
            "cambi",
            "ersatz",
            "udskift",
        ],
    ),
]
LANGW = {
    "es": ["puedo", "hoy", "cuándo", "cuando", "mañana", "pala", "grúa"],
    "de": ["kann", "ich", "heute", "wann", "morgen", "kran", "rotorblatt"],
    "da": ["kan", "jeg", "hvornår", "i morgen", "vinge", "kran"],
}
NAMES = {
    "en": {
        "wind": "Mean wind",
        "gust": "Gusts",
        "light": "Lightning",
        "rain": "Rain",
        "temp": "Temperature",
        "hum": "Humidity",
    },
    "es": {
        "wind": "Viento medio",
        "gust": "Rachas",
        "light": "Rayos",
        "rain": "Lluvia",
        "temp": "Temperatura",
        "hum": "Humedad",
    },
    "de": {
        "wind": "Mittlerer Wind",
        "gust": "Böen",
        "light": "Blitz",
        "rain": "Regen",
        "temp": "Temperatur",
        "hum": "Luftfeuchte",
    },
    "da": {
        "wind": "Middelvind",
        "gust": "Vindstød",
        "light": "Lyn",
        "rain": "Regn",
        "temp": "Temperatur",
        "hum": "Luftfugtighed",
    },
}
TXT = {
    "en": dict(
        PROCEED="PROCEED",
        DELAY="DELAY",
        STOP="STOP",
        win="Safe window",
        nowin="No safe window",
        lim="limit",
        ok="All variables stay within limits for {h} h.",
        bad="Not safe then:",
        days=["today", "tomorrow", "in 2 days"],
    ),
    "es": dict(
        PROCEED="PROCEDER",
        DELAY="RETRASAR",
        STOP="PARAR",
        win="Ventana segura",
        nowin="Sin ventana segura",
        lim="límite",
        ok="Todo dentro de los límites durante {h} h.",
        bad="No es seguro entonces:",
        days=["hoy", "mañana", "pasado mañana"],
    ),
    "de": dict(
        PROCEED="FORTFAHREN",
        DELAY="VERSCHIEBEN",
        STOP="STOPP",
        win="Sicheres Fenster",
        nowin="Kein sicheres Fenster",
        lim="Grenze",
        ok="Alles innerhalb der Grenzen für {h} h.",
        bad="Dann nicht sicher:",
        days=["heute", "morgen", "übermorgen"],
    ),
    "da": dict(
        PROCEED="FORTSÆT",
        DELAY="UDSÆT",
        STOP="STOP",
        win="Sikkert vindue",
        nowin="Intet sikkert vindue",
        lim="grænse",
        ok="Alt inden for grænserne i {h} t.",
        bad="Ikke sikkert da:",
        days=["i dag", "i morgen", "i overmorgen"],
    ),
}


def detect_lang(q):
    ql = q.lower()
    sc = {k: sum(w in ql for w in ws) for k, ws in LANGW.items()}
    best = max(sc, key=sc.get)
    return best if sc[best] else "en"


def parse_question(q):
    ql, out = q.lower(), {}
    for d, ws in DAYW:
        if any(w in ql for w in ws):
            out["day"] = d
            break
    for t, ws in TASKW:
        if any(w in ql for w in ws):
            out["task"] = t
            break
    m = re.search(r"(?:\bat|a las|a la|\bum|\bkl\.?|@)\s*(\d{1,2})", ql) or re.search(
        r"\b(\d{1,2}):\d{2}\b", ql
    )
    if m and 6 <= int(m.group(1)) <= 19:
        out["start"] = int(m.group(1))
    out["when"] = bool(
        re.search(r"\bwhen\b|cuándo|cuando|\bwann\b|hvornår|\bquan\b", ql)
    )
    return out


def llm_phrase(question, facts, lang):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        body = json.dumps(
            {
                "model": CFG["llm"]["model"],
                "max_tokens": 300,
                "system": "You are a wind-farm field safety assistant. Answer in the user's language in max 3 short sentences. "
                "Use ONLY the facts given; never change the decision.",
                "messages": [
                    {
                        "role": "user",
                        "content": f"Question: {question}\nFacts: {json.dumps(facts)}",
                    }
                ],
            }
        ).encode()
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            body,
            {
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)["content"][0]["text"]
    except Exception:
        return None


def ask(q, site=0, role="technician", task=0, day=0, start=8, lang=None):
    lang = lang or detect_lang(q)
    p, mine = parse_question(q), [t for t in TASKS if t["role"] == role]
    t = TASKS[p["task"]] if "task" in p else mine[min(task, len(mine) - 1)]
    day, start = p.get("day", day), p.get("start", start)
    rows, _ = forecast(site, day)
    res = assess(rows, t, 6 if p["when"] else start)
    x, names = TXT.get(lang, TXT["en"]), NAMES.get(lang, NAMES["en"])
    reasons = "; ".join(
        f"{names[v]} {val} {UNITS[v]} ({x['lim']} {LIM[v]} {UNITS[v]})"
        for v, val in res["reasons"]
    )
    w = res["window"]
    facts = {
        "task": t["name"],
        "day": x["days"][day],
        "start": None if p["when"] else f"{start:02d}:00",
        "decision": res["decision"],
        "window": f"{w[0]:02d}:00-{w[1]:02d}:00" if w else None,
        "reasons": reasons,
    }
    text = llm_phrase(q, facts, lang)
    if not text:
        head = f"{t['name']} · {x['days'][day]}" + (
            "" if p["when"] else f" · {start:02d}:00"
        )
        text = (
            head
            + f": {x[res['decision']]}. "
            + (
                x["ok"].format(h=t["hours"])
                if res["decision"] == "PROCEED"
                else (x["bad"] + " " + reasons + "." if reasons else "")
            )
        )
        text += " " + (
            f"{x['win']}: {w[0]:02d}:00-{w[1]:02d}:00." if w else x["nowin"] + "."
        )
    return {"answer": text.strip(), "facts": facts, "lang": lang}


# ---------------------------------------------------------------- 4. Helpers for hackathon day
def suggest_mapping(rec):
    pats = {
        "wind": r"wind.*(speed|mean|avg)|^wind$|ws",
        "gust": r"gust",
        "light": r"light|thunder|flash",
        "rain": r"precip|rain",
        "temp": r"temp",
        "hum": r"humid|rh",
    }
    return {v: [k for k in rec if re.search(p, k.lower())] for v, p in pats.items()}


def cmd_raw(a):
    raw = fetch_raw(a.site)
    print(json.dumps(raw, indent=1)[:2500])
    recs = (
        raw
        if isinstance(raw, list)
        else next((v for v in raw.values() if isinstance(v, list)), [])
    )
    if recs and isinstance(recs[0], dict):
        print("\nFirst record keys:", list(recs[0]))
        print(
            "Suggested mapping (candidates per variable):",
            json.dumps(suggest_mapping(recs[0]), indent=1),
        )
        print(
            "Put the right ones in config.json -> api.fields, and the list path in api.records_path."
        )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, ctype="application/json", code=200):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self.send(
                    open(os.path.join(HERE, "index.html"), "rb").read(), "text/html"
                )
            if u.path == "/api/pack":
                return self.send(build_pack(int(q.get("site", 0))))
            if u.path == "/api/ask":
                return self.send(
                    ask(
                        q.get("q", ""),
                        int(q.get("site", 0)),
                        q.get("role", "technician"),
                        int(q.get("task", 0)),
                        int(q.get("day", 0)),
                        int(q.get("start", 8)),
                        q.get("lang"),
                    )
                )
            if u.path == "/api/sites":
                return self.send([s["name"] for s in SITES])
            self.send({"error": "not found"}, code=404)
        except Exception as e:
            self.send({"error": str(e)}, code=500)


# ---------------------------------------------------------------- 5. CLI
def hhmm(s):
    h, m = s.split(":")
    return int(h) + int(m) / 60


def main():
    p = argparse.ArgumentParser(description="SafeWindow")
    p.add_argument(
        "cmd", choices=["serve", "raw", "assess", "watch", "plan", "ask", "pack"]
    )
    p.add_argument("text", nargs="?", default="")
    p.add_argument("--role", default="technician")
    p.add_argument("--task", type=int, default=1)
    p.add_argument("--site", type=int, default=0)
    p.add_argument("--day", type=int, default=0)
    p.add_argument("--start", type=int, default=8)
    p.add_argument("--now", default="12:30")
    p.add_argument("--tasks", default="4,5,6")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    mine = [t for t in TASKS if t["role"] == a.role]
    if a.cmd == "serve":
        print(f"SafeWindow on http://localhost:{a.port}  (provider: {CFG['provider']})")
        ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()
    elif a.cmd == "raw":
        cmd_raw(a)
    elif a.cmd == "pack":
        print(json.dumps(build_pack(a.site), indent=1))
    elif a.cmd == "ask":
        print(ask(a.text, a.site, a.role, a.task - 1, a.day, a.start)["answer"])
    elif a.cmd == "assess":
        t, (rows, src) = mine[a.task - 1], forecast(a.site, a.day)
        r = assess(rows, t, a.start)
        print(
            f"{t['name']} | {SITES[a.site]['name']} | day {a.day} | {a.start:02d}:00 | source: {src}\nDECISION: {r['decision']}"
        )
        print(
            "Window:",
            f"{r['window'][0]:02d}:00-{r['window'][1]:02d}:00"
            if r["window"]
            else "none",
        )
        print(
            "Reasons:", "; ".join(f"{v} {x}{UNITS[v]}" for v, x in r["reasons"]) or "-"
        )
    elif a.cmd == "watch":
        print(lightning_watch(forecast(a.site, a.day)[0], hhmm(a.now)))
    elif a.cmd == "plan":
        days = [forecast(a.site, d)[0] for d in range(3)]
        print(
            json.dumps(
                plan_day(days, a.day, [int(i) - 1 for i in a.tasks.split(",")]),
                indent=1,
            )
        )


if __name__ == "__main__":
    main()

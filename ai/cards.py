"""
Standard report cards for /api/chat and /api/explain (tito, 3 Dec: "weather values, GO / NO-GO and why are always
given with the same template and widget"). The SERVER builds them from the tool results the agent called, never from
the model's text, so the same question always gives the same cards whatever the model writes. The phone renders them
with one renderer (app/cards.js), and builds the very same cards from its own data when there is no model or no
signal, so the look is identical online, offline and on every provider.

Card types (times "YYYY-MM-DDTHH:MMZ", numbers as in the data; the phone formats them per language):
  verdict  {type, job, name{en,es,de}, status, start, end, latest_start, earliest_start, reason, better, blocking}
  window   {type, job, start, end, rows[{variable, rules[{op,limit}], unit, min, max, worst, ok, hours_utc?}]}
  options  {type, job, options[{start, end, until}]}                       DELAY: the other windows
  weather  {type, site, step_min, variables[{variable, unit}], rows[{time, values[]}]}
  limits   {type, job, name{en,es,de}, min_hours, working_hours_utc, conditions[{variable, op, limit, unit}]}
  no_data  {type, job|null, from, to, available_from, available_to}     the request is outside the forecast (now ..
           end of data): ALWAYS this card instead of a window or weather table. Never a guess.

check_job always yields verdict + window (+ options when DELAY), so "why is X NO-GO" looks the same whichever extra
tools the model chose. build() is deterministic: same trace -> byte-identical cards (json.dumps(sort_keys=True)).
"""
from __future__ import annotations

from ai import report, tools as T
from core.logic_engine import step_index, step_time

ORDER = {"verdict": 0, "no_data": 1, "window": 1, "options": 2, "weather": 3, "limits": 4}
JOB = ("verdict", "no_data", "window", "options")


def _iso(s: str) -> str:
    return T.iso(step_time(step_index(s)))


def job_cards(job: str, start: str, ctx: T.Context, check: dict | None = None) -> list[dict]:
    """verdict + window (+ options) for one job at one start, from the checker and the forecast."""
    spec = T._specs(ctx)[job]
    check = check or T.check_job({"job": job, "start": start}, ctx)
    st = check["status"]
    a = step_index(check["start"])
    b = a + T.steps_for(spec["min_hours"])
    lo, hi = T.available(ctx)
    if a < step_index(lo) or b > step_index(hi):          # outside the forecast: no table, no guess
        return [{"type": "verdict", "job": job, "name": spec["name"], "status": "NO_DATA", "start": _iso(check["start"]),
                 "end": T.iso(step_time(b)), "latest_start": None, "earliest_start": None, "reason": None, "better": None,
                 "blocking": None},
                {"type": "no_data", "job": job, "from": _iso(check["start"]), "to": T.iso(step_time(b)),
                 "available_from": lo, "available_to": hi}]
    win = T.window_report({"job": job, "start": check["start"]}, ctx)
    v = {"type": "verdict", "job": job, "name": spec["name"], "status": st, "start": win["start"], "end": win["end"],
         "latest_start": None, "earliest_start": None, "reason": None, "better": None, "blocking": None}
    if st == "GO":
        s = step_index(check["start"])
        for w in check["windows"]:
            if step_index(w["start"]) <= s < step_index(w["end"]):
                v["latest_start"] = _iso(w["latest_start"])
        v["better"] = T.best_window({"job": job, "start": check["start"]}, ctx)["best"]
    elif st != "NO_DATA":
        # working hours are never a cause (a worker assumes them): the first WEATHER failure in the window, else none
        f = T.first_failure({"job": job, "time": check["start"], "weather_only": True}, ctx)["failure"]
        v["reason"] = f and {k: f[k] for k in ("at", "variable", "op", "limit", "value", "unit")}
    if st == "DELAY":
        v["earliest_start"] = _iso(check["earliest_start"])
    if st == "NO_GO":
        c = ctx.fresh([job])
        a = c.col(step_time(step_index(check["start"])))
        n = int(check["horizon_h"] * 6)
        v["blocking"] = [b["variable"] for b in report.blocker(T._data(ctx, job, a, a + n), spec["conditions"], 0, n)
                         if b["variable"] != "work_hours"][:3]
    out = [v, {"type": "window", "job": job, "start": win["start"], "end": win["end"],
               "rows": [{k: r[k] for k in ("variable", "rules", "unit", "min", "max", "worst", "ok", "hours_utc") if k in r}
                        for r in win["rows"] if r["variable"] != "work_hours" or r["ok"]]}]   # failing hours: no row
    if st == "DELAY":
        opts = T.delay_options({"job": job, "start": check["start"]}, ctx)["options"]
        if opts:
            out.append({"type": "options", "job": job, "options": opts})
    return out


def build(trace: list[dict], ctx: T.Context) -> list[dict]:
    cards, seen, jobs = [], set(), set()

    def add(c):
        import json
        k = json.dumps(c, sort_keys=True)
        if k not in seen:
            seen.add(k)
            cards.append(c)

    for t in trace:
        if "output" not in t:
            continue
        o, n = t["output"], t["name"]
        try:
            if n == "check_job" and o.get("status"):
                jobs.add(o["job"])
                for c in job_cards(o["job"], o["start"], ctx, o):
                    add(c)
            elif n == "window_report":
                jobs.add(o["job"])
                for c in job_cards(o["job"], o["start"], ctx):
                    add(c)
            elif n == "weather" and o.get("status") == "NO_DATA":
                add({"type": "no_data", "job": None, "from": o["from"], "to": o["to"], "available_from": o["available_from"],
                     "available_to": o["available_to"]})
            elif n == "weather":
                add({"type": "weather", "site": o["site"], "step_min": o["step_min"], "variables": o["variables"],
                     "rows": o["rows"]})
            elif n == "job_limits" and len(o["jobs"]) == 1:
                (jid, s), = o["jobs"].items()
                spec = T._specs(ctx)[jid]
                add({"type": "limits", "job": jid, "name": spec["name"], "min_hours": s["min_hours"],
                     "working_hours_utc": list(spec["working_hours_utc"]),
                     "conditions": [{k: c[k] for k in ("variable", "op", "limit", "unit")} for c in s["conditions"]]})
        except T.ToolError:
            continue
    cards = [c for c in cards if not (c["type"] == "limits" and c["job"] in jobs)]   # the window card already shows them
    key = lambda c: c["job"] if c["type"] in JOB and c.get("job") else "~" + c["type"]
    grp: dict = {}                                    # job cards stay together (verdict, window, options), jobs in
    for c in cards:                                   # the order they were asked; then weather / no_data, then limits
        grp.setdefault(key(c), len(grp) + (0 if c["type"] in JOB and c.get("job") else 100))
    return sorted(cards, key=lambda c: (grp[key(c)], ORDER[c["type"]]))

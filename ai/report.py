"""
The Details logic of app/details.js in Python, over plain arrays (one value per 10-min step, None = no data), so the
server agent's tools and cards give exactly what the phone shows. Pure: no I/O, no clock. Parity with the JS is
checked on the 12 official packs by tests/test_report_parity.py.

  window_stats(values, conds, i0, i1)       one row per condition (weather variables, then working hours) in [i0, i1)
  min_margin(values, conds, i0, i1)         smallest relative margin to any weather limit; -inf if data is missing
  best_window(values, conds, s, need, wins, frm)   "more optimal" start = the LARGEST minimum margin across the job
                                            window, among starts whose whole job fits in a checker window; only if it
                                            beats `s` by >= BETTER_BY; ties -> earliest
  delay_options(wins, need, frm, skip)      the other windows where the whole job fits (at most 6)
  first_failure(values, conds, i0, i1)      first step in [i0, i1) where a condition fails, and which one
  blocker(values, conds, i0, i1)            NO-GO: weather variables failing inside working hours, most steps first

conds: [{variable, op, limit}] (the job's conditions, config/jobs/*.json); working hours come from values["work_hours"]
(1 = inside). Margin: (limit - x) / max(|limit|, 1) for upper limits, (x - limit) / ... for lower ones, "0 with
limit 0" = 1 (same as the engine and app/margin_text.js).
"""
from __future__ import annotations

import math

BETTER_BY = 0.05
OPS = {"<": lambda x, l: x < l, "<=": lambda x, l: x <= l, ">": lambda x, l: x > l, ">=": lambda x, l: x >= l}


def _bad(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def _weather(conds):
    return [c for c in conds if c["variable"] != "work_hours"]


def margin(c, x) -> float:
    if c["limit"] == 0 and x == 0:
        return 1.0
    return ((c["limit"] - x) if c["op"][0] == "<" else (x - c["limit"])) / max(abs(c["limit"]), 1)


def _vars(conds):
    out = []
    for c in conds:
        if c["variable"] not in out:
            out.append(c["variable"])
    return out


def _at(values, v, i):
    xs = values.get(v) or []
    return xs[i] if 0 <= i < len(xs) else None


def window_stats(values: dict, conds: list, i0: int, i1: int) -> list[dict]:
    rows_conds = [*_weather(conds), {"variable": "work_hours", "op": ">", "limit": 0.5}]
    idx = list(range(max(0, i0), i1))
    out = []
    for v in _vars(rows_conds):
        rules = [c for c in rows_conds if c["variable"] == v]
        xs = [_at(values, v, i) for i in idx]
        vals = [x for x in xs if not _bad(x)]
        missing = not idx or len(vals) < len(xs)
        worst, m = None, None
        for x in vals:
            mx = min(margin(r, x) for r in rules)
            if m is None or mx < m:
                m, worst = mx, x
        ok = not missing and all(all(OPS[r["op"]](x, r["limit"]) for r in rules) for x in vals)
        fail = sum(1 for x in vals if not all(OPS[r["op"]](x, r["limit"]) for r in rules))
        out.append({"variable": v, "rules": [{"op": r["op"], "limit": r["limit"]} for r in rules],
                    "min": min(vals) if vals else None, "max": max(vals) if vals else None, "worst": worst,
                    "ok": ok, "missing": missing, "fail_steps": fail, "margin": m})
    return out


def min_margin(values: dict, conds: list, i0: int, i1: int) -> float:
    if i1 <= max(0, i0):
        return -math.inf
    m = math.inf
    for i in range(max(0, i0), i1):
        for c in _weather(conds):
            x = _at(values, c["variable"], i)
            if _bad(x):
                return -math.inf
            m = min(m, margin(c, x))
    return 1.0 if m == math.inf else m


def best_window(values: dict, conds: list, s: int, need: int, wins: list, frm: int) -> dict | None:
    """wins: [(a, b)] step indexes of the checker's safe stretches. Returns {start, end, margin, current} (indexes)."""
    cur = min_margin(values, conds, s, s + need)
    best = None
    for a, b in wins:
        for k in range(max(a, frm), b - need + 1):
            m = min_margin(values, conds, k, k + need)
            if best is None or m > best["margin"] + 1e-9:
                best = {"start": k, "end": k + need, "margin": m}
    if not best or best["start"] == s or not best["margin"] >= cur + BETTER_BY:
        return None
    return {**best, "current": cur}


def delay_options(wins: list, need: int, frm: int, skip: int | None = None, max_n: int = 6) -> list[dict]:
    out = []
    for a, b in wins:
        a = max(a, frm)
        if b - a < need or (skip is not None and a <= skip < b):
            continue
        out.append({"start": a, "end": a + need, "until": b})
    return out[:max_n]


def first_failure(values: dict, conds: list, i0: int, i1: int, weather_only: bool = False) -> dict | None:
    """First step in [i0, i1) where the job is not safe: no data, a weather condition, or outside working hours
    (weather_only: working hours are skipped; a worker assumes them, so they are never given as a cause)."""
    for i in range(max(0, i0), i1):
        for c in _weather(conds):
            x = _at(values, c["variable"], i)
            if _bad(x) or not OPS[c["op"]](x, c["limit"]):
                return {"at": i, "variable": c["variable"], "op": c["op"], "limit": c["limit"], "value": None if _bad(x) else x}
        w = None if weather_only else _at(values, "work_hours", i)
        if w is not None and not _bad(w) and w <= 0.5:
            return {"at": i, "variable": "work_hours", "op": ">", "limit": 0.5, "value": w}
    return None


def blocker(values: dict, conds: list, i0: int, i1: int) -> list[dict]:
    wh = values.get("work_hours")
    idx = [i for i in range(max(0, i0), i1) if not wh or (i < len(wh) and not _bad(wh[i]) and wh[i] > 0.5)]
    out = []
    for v in _vars(_weather(conds)):
        rules = [c for c in _weather(conds) if c["variable"] == v]
        n = sum(1 for i in idx if not _bad(_at(values, v, i)) and not all(OPS[r["op"]](_at(values, v, i), r["limit"]) for r in rules))
        if n:
            out.append({"variable": v, "fail_steps": n})
    out.sort(key=lambda r: -r["fail_steps"])                    # stable: ties keep the job's condition order
    if out:
        return out
    w = window_stats(values, conds, i0, i1)[-1]
    return [{"variable": "work_hours", "fail_steps": w["fail_steps"]}] if not w["ok"] else []

"""
Builds the offline packs the phone keeps: a site's forecast (10-min steps) + task thresholds.
One API call per site and period, whatever the number of technicians (that is the cost argument).

  python build_pack.py --scenarios        # the 12 official scenarios (config/scenarios.json) → app/packs/*.json + index
  python build_pack.py --lat 52.27 --lon 8.444 --name "Wind farm X" --now "2025-06-04 06:00" --days 10   # any site/period

Official rules applied (HackSTEM challenge details, 2 Dec):
  thresholds config/thresholds.csv · variables config/variables.json (100 m wind, r_100m, ia_bld1, tp→mm/h, lpi)
  working hours from config/logic.json (08–17 UTC every day): a step outside them is "not workable", like any broken threshold
  manager scenarios: forecast date_ini .. +5 days · technician scenarios: date_ini .. +1 day
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

import pandas as pd

from core import old_engine as engine, weather, workhours
from core.logic_engine import step_index

for _s in (sys.stdout, sys.stderr):      # Windows consoles default to cp1252 and choke on "→"
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.abspath(__file__))
WORK_RULE = {"variable": "work_hours", "op": ">", "limit": 0.5}   # 1 inside working hours, 0 outside


def check_response(resp, start, end, variables):
    """Reject an API answer that must not be used or cached: error body, no grid point, missing/short/null series."""
    if not isinstance(resp, dict) or resp.get("error") or resp.get("errors"):
        raise ValueError(f"Weather API returned an error: {str(resp)[:200]}")
    data = resp.get("data")
    if not data or not isinstance(data, list):
        raise ValueError("Weather API returned no data")
    item = data[0]
    if (item.get("nearestCoordinate") or {}).get("lat") is None:
        raise ValueError("Weather API: point outside the covered area (no nearest coordinate)")
    got = {v.get("name"): v.get("series") or [] for v in item.get("variables", [])}
    expected = int((weather.utc(end) - weather.utc(start)) / pd.Timedelta(minutes=engine.STEP_MIN)) + 1
    for name in variables:
        ser = got.get(name)
        if ser is None:
            raise ValueError(f"Weather API: variable {name} missing")
        if len(ser) < expected - 1:     # one step of tolerance at the window edge
            raise ValueError(f"Weather API: {name} has {len(ser)} steps, expected about {expected}")
        if any(p.get("value") is None for p in ser):
            raise ValueError(f"Weather API: {name} contains null values")


def _cache_path(start, end, coords, variables):
    """Same key as weather.fetch, to drop a bad entry from the disk cache."""
    body = {"from": weather.ms(start), "to": weather.ms(end),
            "coordinates": [{"lat": a, "lon": b} for a, b in coords], "variables": list(variables)}
    key = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    return os.path.join(weather.CACHE, f"{key}.json")


def checked_site_frame(lat, lon, start, end):
    """weather.site_frame + validation; an invalid answer is removed from the cache and raises."""
    vmap = weather.load_map()
    api_vars = weather.api_variables(vmap)
    resp = weather.fetch(start, end, [(lat, lon)], api_vars)
    try:
        check_response(resp, start, end, api_vars)
    except ValueError:
        try:
            os.remove(_cache_path(start, end, [(lat, lon)], api_vars))
        except OSError:
            pass
        raise
    return weather.tidy(weather.raw_frames(resp)[0], vmap)


def build(lat, lon, name, now, days, tz="UTC", out=None, start=None, end=None, workday=True, scenario=None,
          manager_days=5, tech_horizon_h=24):
    now = weather.utc(now)
    start = weather.utc(start) if start is not None else now - pd.Timedelta(hours=6)
    end = weather.utc(end) if end is not None else now + pd.Timedelta(days=days)
    df = checked_site_frame(lat, lon, start, end)
    tasks = engine.load_tasks(os.path.join(ROOT, "config", "thresholds.csv"), os.path.join(ROOT, "config", "tasks.json"))
    vmap = weather.load_map()
    used = sorted({r.variable for t in tasks.values() for r in t.rules} | {"wind_speed", "wind_gust", "lightning", "precipitation", "temperature"})
    missing = [v for v in used if v not in df]
    if missing:
        raise SystemExit(f"Thresholds use variables the API data lacks: {missing}. Fix config/variables.json")
    series = {v: [None if pd.isna(x) else round(float(x), 3) for x in df[v]] for v in used}
    wh = (workday if isinstance(workday, dict) else workhours.load()) if workday else None
    if wh:   # working hours (config/logic.json) as one more condition every task must meet; the same mask as the solver
        series["work_hours"] = [float(x) for x in workhours.mask(step_index(df.index[0]), len(df), wh)]
    pack = {
        "version": 3,
        "site": {"name": name, "lat": lat, "lon": lon, "grid": df.attrs.get("nearest"), "tz": tz},
        "now": now.isoformat(),                       # the challenge treats the fixed forecast as current
        "issued": now.isoformat(),
        "built_ms": int(time.time() * 1000),
        "step_min": engine.STEP_MIN,
        "t0": df.index[0].isoformat(),
        "n": len(df),
        "units": {**{v: vmap[v]["unit"] for v in used if v in vmap}, **({"work_hours": ""} if wh else {})},
        "series": series,
        "tasks": {tid: {"id": tid, "min_hours": t.min_hours,
                        "rules": [r.__dict__ for r in t.rules] + ([dict(WORK_RULE)] if wh else []), **t.meta}
                  for tid, t in tasks.items()},
        "settings": {"caution": 0.10, "tech_horizon_h": tech_horizon_h, "manager_days": manager_days,
                     "workday": list(workhours.span(wh)) if wh else [0, 24], "working_hours": wh},
        "source": "Organisers' weather API (MyWeather&Energy simulation). Fixed historical forecast treated as current, per Q&A.",
    }
    if scenario:
        pack["scenario"] = scenario
    out = out or os.path.join(ROOT, "app", "pack.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(pack, f, separators=(",", ":"), ensure_ascii=False)
    return pack, out, df


def scenario_list(path=None):
    """The 12 official scenarios: id, task, role, site, date_ini, date_end, and the app's 'now'."""
    with open(path or os.path.join(ROOT, "config", "scenarios.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    wd = list(workhours.span())                           # config/logic.json
    out = []
    for s in cfg["scenarios"]:
        site = cfg["sites"][s["site"]]
        for k, day in enumerate(s["attempts"], 1):
            d0 = pd.Timestamp(day, tz="UTC")
            mgr = s["role"] == "manager"
            d1 = d0 + pd.Timedelta(days=5 if mgr else 1)
            # manager plans the days ahead from the start of the first working day;
            # a technician asks the evening before: "is tomorrow safe?" (tomorrow = the attempt day)
            now = d0 + pd.Timedelta(hours=wd[0]) if mgr else d0 - pd.Timedelta(days=1) + pd.Timedelta(hours=wd[1])
            out.append({"id": f"{s['task']}_{k}", "n": s["n"], "attempt": k, "task": s["task"], "role": s["role"],
                        "site_id": s["site"], "site": site, "date_ini": d0.isoformat(), "date_end": d1.isoformat(),
                        "now": now.isoformat(), "workday": wd})
    return out


def build_scenarios():
    index = []
    for sc in scenario_list():
        out = os.path.join(ROOT, "app", "packs", sc["id"] + ".json")
        start = min(pd.Timestamp(sc["now"]), pd.Timestamp(sc["date_ini"]))
        pack, out, df = build(sc["site"]["lat"], sc["site"]["lon"], sc["site"]["name"], sc["now"], 0, out=out,
                              start=start, end=sc["date_end"], workday=True,
                              scenario={k: sc[k] for k in ("id", "n", "attempt", "task", "role", "date_ini", "date_end")},
                              tech_horizon_h=120 if sc["role"] == "manager" else 24)   # manager plans 5 days, technician 24 h
        index.append({k: sc[k] for k in ("id", "n", "attempt", "task", "role", "date_ini", "date_end", "now")} | {"site": sc["site"]["name"]})
        print(f"  {sc['id']:<22} {sc['site']['name']:<11} {sc['date_ini'][:10]} → {sc['date_end'][:10]}  {pack['n']} steps, {os.path.getsize(out)//1024} KB")
    with open(os.path.join(ROOT, "app", "packs", "index.json"), "w", encoding="utf-8") as f:
        json.dump({"default": index[0]["id"], "scenarios": index}, f, ensure_ascii=False, indent=1)
    # app/pack.json = the default scenario, so the app opens with official data even before a choice
    import shutil
    shutil.copy(os.path.join(ROOT, "app", "packs", index[0]["id"] + ".json"), os.path.join(ROOT, "app", "pack.json"))
    return index


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", action="store_true", help="build the 12 official scenarios")
    ap.add_argument("--lat", type=float, default=52.27)
    ap.add_argument("--lon", type=float, default=8.444)
    ap.add_argument("--name", default="Wind farm X · Lower Saxony")
    ap.add_argument("--now", default="2025-06-04 06:00")
    ap.add_argument("--days", type=int, default=10)
    a = ap.parse_args()
    if a.scenarios:
        build_scenarios()
    else:
        pack, out, df = build(a.lat, a.lon, a.name, a.now, a.days)
        print(f"{out}: {os.path.getsize(out)//1024} KB, {pack['n']} steps {pack['t0']} .. {df.index[-1].isoformat()}")

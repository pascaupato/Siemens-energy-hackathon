"""
Builds the offline pack the phone keeps: the site's forecast (10-min steps) + task thresholds.
One API call per site, whatever the number of technicians (that is the cost argument).

  python build_pack.py                                     # demo site and dates
  python build_pack.py --lat 52.27 --lon 8.444 --name "Wind farm X" --now "2025-06-04 06:00" --days 10
On 3 Dec: put the official thresholds CSV in config/thresholds.csv, the official location and period here, rebuild.
"""
from __future__ import annotations

import argparse
import json
import os
import time

import pandas as pd

from core import engine, weather

ROOT = os.path.dirname(os.path.abspath(__file__))


def build(lat, lon, name, now, days, tz="Europe/Berlin", out=None):
    now = weather.utc(now)
    df = weather.site_frame(lat, lon, now - pd.Timedelta(hours=6), now + pd.Timedelta(days=days))
    tasks = engine.load_tasks(os.path.join(ROOT, "config", "thresholds.csv"), os.path.join(ROOT, "config", "tasks.json"))
    vmap = weather.load_map()
    used = sorted({r.variable for t in tasks.values() for r in t.rules} | {"wind_speed", "wind_gust", "lightning", "precipitation", "temperature"})
    missing = [v for v in used if v not in df]
    if missing:
        raise SystemExit(f"Thresholds use variables the API data lacks: {missing}. Fix config/variables.json")
    pack = {
        "version": 2,
        "site": {"name": name, "lat": lat, "lon": lon, "grid": df.attrs.get("nearest"), "tz": tz},
        "now": now.isoformat(),                       # the challenge treats the fixed forecast as current
        "issued": now.isoformat(),
        "built_ms": int(time.time() * 1000),
        "step_min": engine.STEP_MIN,
        "t0": df.index[0].isoformat(),
        "n": len(df),
        "units": {v: vmap[v]["unit"] for v in used if v in vmap},
        "series": {v: [None if pd.isna(x) else round(float(x), 3) for x in df[v]] for v in used},
        "tasks": {tid: {"id": tid, "min_hours": t.min_hours, "rules": [r.__dict__ for r in t.rules], **t.meta}
                  for tid, t in tasks.items()},
        "settings": {"caution": 0.10, "tech_horizon_h": 24, "manager_days": 7, "workday": [6, 20]},
        "source": "Organisers' weather API (MyWeather&Energy simulation). Fixed historical forecast treated as current, per Q&A.",
    }
    out = out or os.path.join(ROOT, "app", "pack.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(pack, f, separators=(",", ":"), ensure_ascii=False)
    return pack, out, df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, default=52.27)
    ap.add_argument("--lon", type=float, default=8.444)
    ap.add_argument("--name", default="Wind farm X · Lower Saxony")
    ap.add_argument("--now", default="2025-06-04 06:00")
    ap.add_argument("--days", type=int, default=10)
    a = ap.parse_args()
    pack, out, df = build(a.lat, a.lon, a.name, a.now, a.days)
    print(f"{out}: {os.path.getsize(out)//1024} KB, {pack['n']} steps {pack['t0']} .. {df.index[-1].isoformat()}")

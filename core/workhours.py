"""Working hours: one source of truth, config/logic.json -> "working_hours" {start, end, tz, days}.

  load(path=None)       the dict (FSA_LOGIC_CONFIG or config/logic.json)
  span(wh)              (start_h, end_h) as float hours, e.g. (8.0, 17.0); for packs and texts
  mask(k0, n, wh)       0/1 per 10-min step from absolute step k0: 1 when the step starts inside [start, end) on a listed day.
                        The solver adds the literal work_hours > 0.5, so every 10-min step of a window is inside.
Only UTC is supported (the challenge's sites and data are UTC); another tz raises."""
from __future__ import annotations

import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_cache: dict = {}


def load(path: str | None = None) -> dict:
    path = path or os.environ.get("FSA_LOGIC_CONFIG") or os.path.join(ROOT, "config", "logic.json")
    if path not in _cache:
        wh = json.load(open(path))["working_hours"]
        if wh.get("tz", "UTC") != "UTC":
            raise ValueError("working_hours.tz: only UTC is supported")
        _cache[path] = {"start": wh["start"], "end": wh["end"], "tz": "UTC", "days": list(wh.get("days") or DAYS)}
    return _cache[path]


def _h(s: str):
    h, m = s.split(":")
    return int(h) if int(m) == 0 else int(h) + int(m) / 60


def span(wh: dict | None = None) -> tuple[float, float]:
    wh = wh or load()
    return _h(wh["start"]), _h(wh["end"])


def mask(k0: int, n: int, wh: dict | None = None) -> np.ndarray:
    """Absolute 10-min steps (step 0 = 1970-01-01 00:00 UTC, a Thursday)."""
    wh = wh or load()
    a, b = span(wh)
    k = np.arange(k0, k0 + n)
    minute = (k * 10) % 1440
    dow = ((k * 10) // 1440 + 3) % 7                       # 0 = Monday
    days = np.isin(dow, [DAYS.index(d) for d in wh["days"]])
    return ((minute >= a * 60) & (minute < b * 60) & days).astype(float)

"""
Consumer: the only door to the weather data. Every other module asks here.

  get(lat, lon, start, end)  ->  Block {k0, n, series: {variable: float array}}   (10-min steps [start, end), UTC)

- Reads the organisers' API through core/weather.py (variable map + units, e.g. tp ×6 -> mm/h), or a pack offline.
- Adds `work_hours` (1 inside the working hours of config/logic.json, else 0; core/workhours.py) so the working-hours
  rule is one more literal.
- Cache, one entry per grid point: a request that overlaps what is cached only fetches the missing steps
  (left and/or right). An entry is dropped once its last step is no longer ahead of `now`.
- The API accepts several points per call; `prefetch()` loads many sites with one request.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from core import workhours
from core.logic_engine import step_index, step_time

WORKDAY_UTC = workhours.span()          # (start, end) hours from config/logic.json; for texts and checks only


@dataclass
class Block:
    k0: int                      # absolute step of the first column
    series: dict                 # variable -> float array (NaN = missing)

    @property
    def n(self) -> int:
        return len(next(iter(self.series.values()))) if self.series else 0

    def slice(self, a: int, b: int) -> "Block":
        return Block(a, {v: x[a - self.k0:b - self.k0] for v, x in self.series.items()})


def work_hours(k0: int, n: int, workday: dict | None = None) -> np.ndarray:
    """0/1 per step from the working hours (a config/logic.json "working_hours" dict; default: that file)."""
    return workhours.mask(k0, n, workday)


def api_source(lat: float, lon: float, a: int, b: int) -> dict:
    """Organisers' API for steps [a, b). The API's `to` is inclusive, so ask up to the last step."""
    from core import weather
    df = weather.site_frame(lat, lon, step_time(a), step_time(b - 1))
    idx = np.array([step_index(t) for t in df.index])
    out = {}
    for v in df.columns:
        col = np.full(b - a, np.nan)
        m = (idx >= a) & (idx < b)
        col[idx[m] - a] = df[v].to_numpy(dtype=float)[m]
        out[v] = col
    return out


def pack_source(pack: dict) -> Callable:
    """Offline source from a pack (same shape as api_source)."""
    from core.logic_engine import series_from_pack
    get = series_from_pack({**pack, "series": {k: v for k, v in pack["series"].items() if k != "work_hours"}})
    return lambda lat, lon, a, b: get(a, b)


class Consumer:
    def __init__(self, source: Callable = api_source, workday: dict | bool | None = True):
        """workday: True = config/logic.json, a "working_hours" dict (tests), or False = no working-hours series."""
        self.source, self.workday = source, workday
        self.cache: dict[tuple, Block] = {}
        self.fetched_steps = 0                          # steps actually requested from the source (metrics/tests)

    @staticmethod
    def key(lat, lon) -> tuple:
        return (round(float(lat), 4), round(float(lon), 4))

    def _fetch(self, lat, lon, a, b) -> dict:
        self.fetched_steps += b - a
        s = self.source(lat, lon, a, b)
        if self.workday:
            s["work_hours"] = work_hours(a, b - a, self.workday if isinstance(self.workday, dict) else None)
        return s

    def evict(self, now) -> list[tuple]:
        k = step_index(now)
        gone = [key for key, blk in self.cache.items() if blk.k0 + blk.n - 1 < k]
        for key in gone:
            del self.cache[key]
        return gone

    def get(self, lat, lon, start, end, variables=None, now=None) -> Block:
        if now is not None:
            self.evict(now)
        a, b = step_index(start), step_index(end)
        key = self.key(lat, lon)
        blk = self.cache.get(key)
        if blk is None or b < blk.k0 or a > blk.k0 + blk.n:      # disjoint: start a new entry
            blk = Block(a, self._fetch(lat, lon, a, b))
        else:
            k0, k1 = blk.k0, blk.k0 + blk.n
            left = self._fetch(lat, lon, a, k0) if a < k0 else None
            right = self._fetch(lat, lon, k1, b) if b > k1 else None
            if left or right:
                vs = set(blk.series) | set(left or {}) | set(right or {})
                nan = lambda m: np.full(m, np.nan)
                blk = Block(min(a, k0), {v: np.concatenate(
                    ([left.get(v, nan(k0 - a))] if left else []) + [blk.series.get(v, nan(blk.n))] +
                    ([right.get(v, nan(b - k1))] if right else [])) for v in vs})
        self.cache[key] = blk
        out = blk.slice(a, b)
        if variables:
            out.series = {v: out.series[v] for v in variables if v in out.series}
        return out


def local_packs_source(packs_dir: str, fallback: Callable | None = api_source) -> Callable:
    """Offline first: fill [a, b) from the local packs of that site (app/packs). If they don't cover every step
    and a fallback is given (the API), ask the fallback for the whole range instead; if that fails too,
    return what the packs have (missing steps stay NaN = unsafe)."""
    import glob
    import json
    import os
    packs = []
    for p in glob.glob(os.path.join(packs_dir, "*.json")):
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            continue
        if "series" in d and "t0" in d:
            packs.append(d)

    def get(lat, lon, a, b):
        out, have = {}, np.zeros(b - a, dtype=bool)
        for pk in packs:
            s = pk["site"]
            if abs(s["lat"] - lat) > 1e-3 or abs(s["lon"] - lon) > 1e-3:
                continue
            k0 = step_index(pk["t0"])
            lo, hi = max(a, k0), min(b, k0 + pk["n"])
            if lo >= hi:
                continue
            for v, xs in pk["series"].items():
                if v == "work_hours":
                    continue
                col = out.setdefault(v, np.full(b - a, np.nan))
                col[lo - a:hi - a] = [np.nan if x is None else x for x in xs[lo - k0:hi - k0]]
            have[lo - a:hi - a] = True
        if have.all() or fallback is None:
            return out
        try:
            return fallback(lat, lon, a, b)
        except Exception as e:                      # no connection: keep what the packs have (rest = missing = unsafe)
            import sys
            print(f"[consumer] API unavailable ({str(e)[:80]}); using local packs only, "
                  f"{int((~have).sum())} of {b - a} steps have no data", file=sys.stderr)
            return out
    return get

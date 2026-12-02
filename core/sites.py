"""
Sites: the server's long-lived state. One consumer (data + cache) shared by every site, and per site one LogicSolver
(OK matrix) and one Checker (S matrix). Created on first use and kept while the server runs.

    sites = Sites()                      # sites from config/scenarios.json, data from app/packs then the API
    chk = sites.checker("suderdeich", now)   # the site's checker, window moved to now's day
    sites.now(value)                     # ISO UTC of `value`, FSA_NOW or the clock (one 10-min step)

Thread-safe: creating a site's solver/checker is guarded by one lock; after that the solver and checker lock per row.
"""
from __future__ import annotations

import json
import os
import threading
import time

from core import checker, consumer, engine
from core.logic_engine import step_index, step_time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Sites:
    def __init__(self, source=None, sites: dict | None = None, days: int = 10, default: str | None = None):
        if sites is None:
            with open(os.path.join(ROOT, "config", "scenarios.json")) as f:
                sites = json.load(f)["sites"]
        self.sites = {k.lower(): v for k, v in sites.items()}
        self.default = (default or os.environ.get("FSA_SITE_ID") or next(iter(self.sites))).lower()
        if source is None:                    # FSA_OFFLINE=1: local packs only, never the organisers' API (tests, demo)
            fallback = None if os.environ.get("FSA_OFFLINE") == "1" else consumer.api_source
            source = consumer.local_packs_source(os.path.join(ROOT, "app", "packs"), fallback)
        self.consumer = consumer.Consumer(source)
        self.days = days
        self._made: dict[str, checker.Checker] = {}
        self._lock = threading.Lock()

    def key(self, site: str | None) -> str:
        k = (site or self.default).lower()
        if k not in self.sites:
            raise KeyError(f"unknown site {site!r}; sites: {', '.join(self.sites)}")
        return k

    @staticmethod
    def now(value=None) -> str:
        """value, else FSA_NOW, else the clock -> ISO UTC of its 10-min step. ValueError if it is not a time."""
        v = value or os.environ.get("FSA_NOW") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            return step_time(step_index(v)).isoformat()
        except Exception:  # noqa: BLE001 — pandas raises several types
            raise ValueError(f"not an ISO 8601 date-time: {v!r}")

    def checker(self, site: str | None = None, now=None) -> checker.Checker:
        k = self.key(site)
        with self._lock:
            c = self._made.get(k)
            if c is None:
                s = self.sites[k]
                solver = engine.LogicSolver(self.consumer, s["lat"], s["lon"], start=self.now(now), days=self.days)
                c = self._made[k] = checker.Checker(solver)
        if now is not None:
            c.solver.advance(now)
        return c

    def info(self, site: str | None = None) -> dict:
        k = self.key(site)
        return {"id": k, **self.sites[k]}

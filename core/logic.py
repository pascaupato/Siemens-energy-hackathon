"""
Logic engine: the boolean feasibility matrix  jobs x time  and an incremental cache.

Formal model (see docs/LOGIC_ENGINE.md):
  - A literal is  x_v(t) op c  for one variable v at one 10-min step t. Missing data makes it false.
  - A job j holds at step t   (OK_j(t))   = AND of its literals, including the working-hours literal.
  - A job can START at t      (S_j(t))    = OK_j(t) AND OK_j(t+1) AND ... AND OK_j(t+n_j-1),  n_j = min_hours * 6.
Both formulas are pure conjunctions over known values, so evaluating them IS deciding them: unit propagation
(the first step of DPLL) assigns every literal and no branching is ever needed. Cost:
  - OK matrix: O(T * L) comparisons (L = literals over all jobs), memory O(T * J) bits.
  - S matrix:  one backward run-length pass, O(T * J), memory O(T * J) small ints.
Same semantics as core/engine.py step_ok() / feasible_starts() (checked by tests/test_logic.py).

The cache keeps one matrix per site. A request whose time range overlaps the cached one only evaluates the
literals of the new columns; run lengths are refreshed only on the tail that the new columns can change.
A matrix is dropped once its last column is no longer ahead of "now".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

STEP_MIN = 10
STEP_NS = STEP_MIN * 60 * 10**9
OPS = {"<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal}


def step_index(ts) -> int:
    """Absolute 10-min step number of a timestamp (UTC). Steps are the matrix's column coordinates."""
    import pandas as pd
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return int(t.value // STEP_NS)


def step_time(k: int):
    import pandas as pd
    return pd.Timestamp(k * STEP_NS, tz="UTC")


@dataclass(frozen=True)
class Literal:
    variable: str
    op: str
    limit: float

    def eval(self, x: np.ndarray) -> np.ndarray:
        with np.errstate(invalid="ignore"):
            return OPS[self.op](x, self.limit) & ~np.isnan(x)      # missing data = unsafe

    def __str__(self):
        return f"{self.variable} {self.op} {self.limit:g}"


@dataclass
class Job:
    id: str
    min_hours: float
    literals: list[Literal] = field(default_factory=list)

    @property
    def need(self) -> int:
        return int(round(self.min_hours * 60 / STEP_MIN))


def jobs_from_pack(pack: dict) -> list[Job]:
    return [Job(tid, float(t["min_hours"]), [Literal(r["variable"], r["op"], float(r["limit"])) for r in t["rules"]])
            for tid, t in pack["tasks"].items()]


def series_from_pack(pack: dict) -> Callable[[int, int], dict]:
    """Source for the cache: returns {variable: float array} for absolute steps [a, b). Outside the pack -> NaN."""
    k0 = step_index(pack["t0"])
    data = {v: np.array([np.nan if x is None else x for x in xs], dtype=float) for v, xs in pack["series"].items()}

    def get(a: int, b: int) -> dict:
        out = {}
        for v, arr in data.items():
            col = np.full(b - a, np.nan)
            lo, hi = max(a, k0), min(b, k0 + len(arr))
            if lo < hi:
                col[lo - a:hi - a] = arr[lo - k0:hi - k0]
            out[v] = col
        return out
    return get


def ok_matrix(jobs: list[Job], series: dict, n: int) -> np.ndarray:
    """OK[j, t] = all literals of job j hold at step t.  O(n * L)."""
    ok = np.ones((len(jobs), n), dtype=bool)
    nan = np.full(n, np.nan)
    for j, job in enumerate(jobs):
        for lit in job.literals:
            ok[j] &= lit.eval(series.get(lit.variable, nan))
    return ok


def run_lengths(ok: np.ndarray) -> np.ndarray:
    """R[j, t] = number of consecutive OK steps from t forward (inside the matrix).  O(J * T), integer ops only."""
    J, T = ok.shape
    R = np.zeros((J, T), dtype=np.int32)
    nxt = np.zeros(J, dtype=np.int32)
    for t in range(T - 1, -1, -1):
        nxt = (nxt + 1) * ok[:, t]
        R[:, t] = nxt
    return R


@dataclass
class Matrix:
    """Jobs x time. Column c is absolute step k0 + c."""
    jobs: list[Job]
    k0: int
    ok: np.ndarray            # bool  J x T
    runs: np.ndarray          # int32 J x T

    @property
    def k1(self) -> int:      # one past the last column
        return self.k0 + self.ok.shape[1]

    def starts(self) -> np.ndarray:
        """S[j, t]: job j can start at t and run its minimum window without a break."""
        need = np.array([jb.need for jb in self.jobs], dtype=np.int32)[:, None]
        return self.runs >= need

    def slice(self, a: int, b: int) -> "Matrix":
        a, b = max(a, self.k0), min(b, self.k1)
        ok = self.ok[:, a - self.k0:b - self.k0]
        return Matrix(self.jobs, a, ok, run_lengths(ok))   # run lengths are relative to the requested range

    def to_dict(self, kind="starts") -> dict:
        m = self.starts() if kind == "starts" else self.ok
        return {"t0": step_time(self.k0).isoformat(), "step_min": STEP_MIN, "n": int(m.shape[1]),
                "jobs": [j.id for j in self.jobs], "kind": kind,
                "matrix": {j.id: "".join("1" if x else "0" for x in m[i]) for i, j in enumerate(self.jobs)}}


class MatrixCache:
    """One matrix per site. get(site, a, b) evaluates literals only for columns not cached yet."""

    def __init__(self, jobs: list[Job], source: Callable[[str], Callable[[int, int], dict]]):
        self.jobs, self.source = jobs, source
        self.store: dict[str, Matrix] = {}
        self.evaluated_cols = 0                         # columns whose literals were evaluated (for tests/metrics)

    def _eval(self, site: str, a: int, b: int) -> np.ndarray:
        self.evaluated_cols += b - a
        return ok_matrix(self.jobs, self.source(site)(a, b), b - a)

    def evict(self, now) -> list[str]:
        k = step_index(now)
        gone = [s for s, m in self.store.items() if m.k1 - 1 < k]   # last column no longer ahead of now
        for s in gone:
            del self.store[s]
        return gone

    def get(self, site: str, start, end, now=None) -> Matrix:
        """Matrix for [start, end). Reuses the cached columns and extends left/right as needed."""
        if now is not None:
            self.evict(now)
        a, b = step_index(start), step_index(end)
        m = self.store.get(site)
        if m is None or b < m.k0 or a > m.k1:            # nothing to reuse (disjoint): start fresh
            ok = self._eval(site, a, b)
            m = Matrix(self.jobs, a, ok, run_lengths(ok))
        else:
            parts, k0 = [m.ok], m.k0
            if a < m.k0:
                parts.insert(0, self._eval(site, a, m.k0)); k0 = a
            if b > m.k1:
                parts.append(self._eval(site, m.k1, b))
            if len(parts) > 1:
                ok = np.concatenate(parts, axis=1)
                m = Matrix(self.jobs, k0, ok, run_lengths(ok))
        self.store[site] = m
        return m.slice(a, b)

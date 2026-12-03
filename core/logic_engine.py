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
Same semantics as core/old_engine.py step_ok() / feasible_starts() (checked by tests/test_logic_engine.py).

Pure functions, no state and no I/O (except reading config/jobs/): data comes from core/consumer.py (which owns
the cache), core/engine.py's LogicSolver keeps the OK matrix, core/checker.py derives S and the verdicts.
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
        return steps_for(self.min_hours)


def steps_for(hours: float, step_min: int = STEP_MIN) -> int:
    """Steps a duration needs: round to the millisecond, then ALWAYS up to whole steps (2.75 h = 16.5 steps -> 17),
    so a window is never shorter than the job. Same rule as stepsFor in app/engine.js and app/rowengine.js.
    Every job in config/jobs has whole-step min_hours today, so this equals round() for all of them."""
    ms = int(hours * 3600000 + 0.5)
    return -(-ms // (step_min * 60000))


WORK_LITERAL = Literal("work_hours", ">", 0.5)     # working hours of config/logic.json, a 0/1 series from the consumer


def jobs_from_config(csv_path: str, workday: bool = True) -> list[Job]:
    """config/thresholds.csv -> jobs (one row per literal), plus the working-hours literal."""
    import csv
    jobs: dict[str, Job] = {}
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
            j = jobs.setdefault(r["task"], Job(r["task"], float(r["min_window_h"])))
            j.literals.append(Literal(r["variable"], r["operator"], float(r["limit"])))
    if workday:
        for j in jobs.values():
            j.literals.append(WORK_LITERAL)
    return list(jobs.values())


def job_specs(jobs_dir: str) -> dict[str, dict]:
    """config/jobs/<id>.json -> {id: spec}. One file per job type: name, role, min_hours, conditions, source."""
    import glob
    import json
    import os
    out = {}
    for p in sorted(glob.glob(os.path.join(jobs_dir, "*.json"))):
        if os.path.basename(p).startswith("_"):
            continue
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("id") != os.path.splitext(os.path.basename(p))[0]:
            raise ValueError(f"{p}: 'id' must equal the file name")
        if "working_hours_utc" in d:
            raise ValueError(f"{p}: working hours live in config/logic.json only")
        from core import workhours
        d["working_hours_utc"] = list(workhours.span())      # the one source: config/logic.json
        out[d["id"]] = d
    return out


def jobs_from_dir(jobs_dir: str, workday: bool = True) -> list[Job]:
    """config/jobs/ -> jobs, one per file, plus the working-hours literal. Row order: specs_order()."""
    specs = job_specs(jobs_dir)
    order = specs_order(jobs_dir, specs)
    jobs = []
    for jid in order:
        d = specs[jid]
        lits = [Literal(c["variable"], c["op"], float(c["limit"])) for c in d["conditions"]]
        jobs.append(Job(jid, float(d["min_hours"]), lits + ([WORK_LITERAL] if workday else [])))
    return jobs


def specs_order(jobs_dir: str, specs: dict) -> list[str]:
    """Row order: config/jobs/_order.json if present (a list of ids), else alphabetical."""
    import json
    import os
    p = os.path.join(jobs_dir, "_order.json")
    if os.path.exists(p):
        with open(p) as f:
            order = json.load(f)
        return [j for j in order if j in specs] + sorted(set(specs) - set(order))
    return sorted(specs)


def jobs_from_pack(pack: dict) -> list[Job]:
    return [Job(tid, float(t["min_hours"]), [Literal(r["variable"], r["op"], float(r["limit"])) for r in t["rules"]])
            for tid, t in pack["tasks"].items()]


def series_from_pack(pack: dict) -> Callable[[int, int], dict]:
    """Offline source: returns {variable: float array} for absolute steps [a, b). Outside the pack -> NaN."""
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


def fail_codes(job: Job, series: dict, n: int) -> str:
    """Why OK[job, t] is false, one char per step (same order as job.literals):
       "."  every literal holds
       "0".."9", "a".. index of the FIRST failing condition in config/jobs/<job>.json (literal order)
       "w"  only the working-hours literal fails (outside the working hours, config/logic.json)
       "?"  the first failing literal has no data at that step (missing = unsafe)"""
    out = np.full(n, ".", dtype="<U1")
    nan = np.full(n, np.nan)
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    for i, lit in enumerate(job.literals):
        x = np.asarray(series.get(lit.variable, nan), dtype=float)[:n]
        bad = ~lit.eval(x) & (out == ".")
        code = "w" if lit is WORK_LITERAL or lit.variable == "work_hours" else digits[i]
        out[bad & np.isnan(x)] = "?"
        out[bad & ~np.isnan(x)] = code
    return "".join(out)


def var_bits(job: Job, series: dict, n: int) -> dict[str, str]:
    """One boolean row per variable the job uses, one char per step (the per-variable matrices behind OK):
       "1"  every condition of the job on that variable holds (several literals on one variable are ANDed)
       "0"  at least one of them fails
       "?"  no data for that variable at that step (missing = unsafe, so it never counts as "1")
    Keys keep the order of job.literals (working hours, `work_hours`, last). AND of all rows == OK row."""
    nan = np.full(n, np.nan)
    rows: dict[str, np.ndarray] = {}
    miss: dict[str, np.ndarray] = {}
    for lit in job.literals:
        x = np.asarray(series.get(lit.variable, nan), dtype=float)[:n]
        rows[lit.variable] = rows.get(lit.variable, np.ones(n, dtype=bool)) & lit.eval(x)
        miss[lit.variable] = np.isnan(x)
    out = {}
    for v, ok in rows.items():
        r = np.where(ok, "1", "0").astype("<U1")
        r[miss[v]] = "?"
        out[v] = "".join(r)
    return out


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
    n_data: int | None = None # columns [0, n_data) have weather data; after that = no data (None: all of them)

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
        nd = None if self.n_data is None else max(0, min(b, self.k0 + self.n_data) - a)
        return Matrix(self.jobs, a, ok, run_lengths(ok), nd)   # run lengths are relative to the requested range

    def to_dict(self, kind="starts") -> dict:
        m = self.starts() if kind == "starts" else self.ok
        return {"t0": step_time(self.k0).isoformat(), "step_min": STEP_MIN, "n": int(m.shape[1]),
                "jobs": [j.id for j in self.jobs], "kind": kind,
                "matrix": {j.id: "".join("1" if x else "0" for x in m[i]) for i, j in enumerate(self.jobs)}}

"""
Checker: engine matrix -> three independent boolean matrices, jobs x planned start t.

For job j planned to start at step t, with a horizon of H steps (24 h technician, 5 days manager):
  GO[j, t]     = S_j(t)                                   it can start at t and run its whole window
  DELAY[j, t]  = not S_j(t) and some S_j(t') is true for t < t' <= t + H - n_j     (a later start fits in the horizon)
  NO_GO[j, t]  = not S_j(t) and no such t'
Exactly one of the three is true in every cell the data covers (t + n_j <= end of the matrix).
All three false = NO_DATA. next_start[j, t] = the first t' >= t with S_j(t') (-1 if none): where DELAY moves the job.
Same verdicts as old_engine.assess() (checked by tests/test_logic_engine.py).

Checker (class) adds the standalone check of one job: check(job, lat, lon, start) -> GO / DELAY / NO-GO / NO_DATA
plus every window it could be moved to inside the horizon. It keeps the matrices it has built (per site and horizon)
and answers later checks from them when they cover the request; otherwise it asks the engine (whose data is cached
by the consumer) for a range that covers both.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.logic_engine import Matrix, step_time

STEPS_PER_H = 6


@dataclass
class Decisions:
    k0: int
    jobs: list[str]
    go: np.ndarray
    delay: np.ndarray
    no_go: np.ndarray
    next_start: np.ndarray       # int, absolute column index inside the matrix, -1 = none

    def to_dict(self) -> dict:
        bits = lambda m: {j: "".join("1" if x else "0" for x in m[i]) for i, j in enumerate(self.jobs)}
        return {"t0": step_time(self.k0).isoformat(), "step_min": 10, "n": int(self.go.shape[1]), "jobs": self.jobs,
                "GO": bits(self.go), "DELAY": bits(self.delay), "NO_GO": bits(self.no_go)}


def next_true(S: np.ndarray) -> np.ndarray:
    """nxt[j, t] = smallest t' >= t with S[j, t'], else -1.  One backward pass, O(J*T)."""
    J, T = S.shape
    nxt = np.full((J, T + 1), -1, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        nxt[:, t] = np.where(S[:, t], t, nxt[:, t + 1])
    return nxt


def decide(m: Matrix, horizon_h: float = 24) -> Decisions:
    S = m.starts()
    J, T = S.shape
    need = np.array([j.need for j in m.jobs])[:, None]
    H = int(round(horizon_h * STEPS_PER_H))
    t = np.arange(T)[None, :]
    covered = t + need <= (T if m.n_data is None else m.n_data)   # past the end of the data = NO_DATA
    nxt = next_true(S)
    later = nxt[:, 1:]                                   # first start strictly after t
    later_ok = (later >= 0) & (later <= t + H - need)
    go = S & covered
    delay = covered & ~S & later_ok
    no_go = covered & ~S & ~later_ok
    return Decisions(m.k0, [j.id for j in m.jobs], go, delay, no_go, nxt[:, :T])


def runs(row: np.ndarray, lo: int, hi: int):
    """Maximal runs of True in row[lo:hi] -> [(start, end)) column indices."""
    out, i = [], lo
    while i < hi:
        if row[i]:
            j = i
            while j < hi and row[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


class Checker:
    def __init__(self, engine):
        self.engine = engine
        self.store: dict[tuple, tuple[Matrix, Decisions]] = {}
        self.builds = 0                                   # how many times matrices were (re)built (tests/metrics)

    def decisions(self, lat, lon, start, end, horizon_h: float = 24) -> tuple[Matrix, Decisions]:
        """Matrices covering planned starts [start, end) with their full horizon of data. Reused when cached."""
        from core.logic_engine import step_index
        a, b = step_index(start), step_index(end)
        H = int(round(horizon_h * STEPS_PER_H))
        key = (round(float(lat), 4), round(float(lon), 4), horizon_h)
        hit = self.store.get(key)
        if hit and hit[0].k0 <= a and b + H <= hit[0].k1:
            return hit
        lo, hi = (min(a, hit[0].k0), max(b + H, hit[0].k1)) if hit else (a, b + H)
        m = self.engine.run(lat, lon, step_time(lo), step_time(hi))
        self.builds += 1
        self.store[key] = (m, decide(m, horizon_h))
        return self.store[key]

    def check(self, job: str, lat, lon, start, horizon_h: float = 24) -> dict:
        """One job planned at `start`: the verdict and every window it could be moved to within the horizon."""
        from core.logic_engine import step_index
        k = step_index(start)
        m, d = self.decisions(lat, lon, start, step_time(k + 1), horizon_h)
        if job not in d.jobs:
            raise KeyError(f"unknown job {job!r}; jobs: {', '.join(d.jobs)}")
        j, c = d.jobs.index(job), k - m.k0
        need = m.jobs[j].need
        status = "GO" if d.go[j, c] else "DELAY" if d.delay[j, c] else "NO_GO" if d.no_go[j, c] else "NO_DATA"
        H = int(round(horizon_h * STEPS_PER_H))
        hi = min(c + H, m.ok.shape[1])
        wins = []
        for x, y in runs(m.ok[j], c, hi):                 # continuous OK stretches inside the horizon
            if y - x >= need:
                wins.append({"start": step_time(m.k0 + x).isoformat(), "end": step_time(m.k0 + y).isoformat(),
                             "latest_start": step_time(m.k0 + y - need).isoformat(), "hours": (y - x) / STEPS_PER_H})
        res = {"job": job, "start": step_time(k).isoformat(), "horizon_h": horizon_h, "status": status,
               "min_hours": m.jobs[j].min_hours, "windows": wins}
        if status == "DELAY":
            res["earliest_start"] = step_time(m.k0 + int(d.next_start[j, c + 1])).isoformat()
        return res

"""
Checker: engine matrix -> three independent boolean matrices, jobs x planned start t.

For job j planned to start at step t, with a horizon of H steps (24 h technician, 5 days manager):
  GO[j, t]     = S_j(t)                                   it can start at t and run its whole window
  DELAY[j, t]  = not S_j(t) and some S_j(t') is true for t < t' <= t + H - n_j     (a later start fits in the horizon)
  NO_GO[j, t]  = not S_j(t) and no such t'
Exactly one of the three is true in every cell the data covers (t + n_j <= end of the matrix).
All three false = NO_DATA. next_start[j, t] = the first t' >= t with S_j(t') (-1 if none): where DELAY moves the job.
Same verdicts as old_engine.assess() (checked by tests/test_logic_engine.py).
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
    covered = t + need <= T
    nxt = next_true(S)
    later = nxt[:, 1:]                                   # first start strictly after t
    later_ok = (later >= 0) & (later <= t + H - need)
    go = S & covered
    delay = covered & ~S & later_ok
    no_go = covered & ~S & ~later_ok
    return Decisions(m.k0, [j.id for j in m.jobs], go, delay, no_go, nxt[:, :T])

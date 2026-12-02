"""
Checker: the solver's OK matrix -> ONE matrix S, "the job can start here", jobs x time.

    S[j, t] = OK[j, t] and OK[j, t+1] and ... and OK[j, t + n_j - 1]        n_j = min_hours * 6 steps

Every verdict comes from one row of S and a column t (verdict(), a pure function; the phone runs the same one in
app/api.js, Api.verdict):
    GO       S[j, t]                                                 it can start now and finish its window
    DELAY    not S[j, t], but S[j, t'] for some t < t' <= t + H - n_j   later starts inside the horizon H = the options
    NO_GO    not S[j, t] and no such t'
    NO_DATA  t + n_j is past the last column with data
Same verdicts as old_engine.assess() (tests/test_logic_engine.py). H: 24 h technician, 120 h site manager.

Checker (class), one per site, over a LogicSolver:
    refresh(job)          solver.update_row(job), then S[job] only          refresh() = every row
    can_start(job, t)     one cell of S: True / False (None outside the window or without data)
    row(job, a, b)        S[job, a:b] as a bit string + data age: what the phone stores
    rows(jobs, a, b)      1..n rows of S                ok_rows(jobs, a, b): the same for the solver's OK matrix
    check(job, t, H)      the verdict + earliest start + every window inside the horizon (CheckResult)

Threads: one checker per site is shared by every request thread. refresh(job) locks only that S row (the solver
locks only that OK row and coalesces concurrent updates of it); reads copy a row under its lock, so nobody sees a
half-written row. Rows of different jobs update in parallel.
"""
from __future__ import annotations

import threading
import time

import numpy as np

from core.logic_engine import STEP_MIN, run_lengths, step_index, step_time

STEPS_PER_H = 60 // STEP_MIN


# ---------------------------------------------------------------- pure functions (mirrored in app/api.js, Api.verdict)
def starts_row(ok_row: np.ndarray, need: int) -> np.ndarray:
    """S row from an OK row: a run of at least `need` OK steps starts here."""
    return run_lengths(np.asarray(ok_row, dtype=bool)[None, :])[0] >= need


def verdict(srow, c: int, need: int, horizon_steps: int, n_data: int) -> tuple[str, int]:
    """(status, earliest column) for a job planned at column c of its S row. earliest = c for GO, the first later
    start for DELAY, -1 otherwise."""
    if c < 0 or c + need > n_data:
        return "NO_DATA", -1
    if srow[c]:
        return "GO", c
    last = min(c + horizon_steps - need, len(srow) - 1)
    for t in range(c + 1, last + 1):
        if srow[t]:
            return "DELAY", t
    return "NO_GO", -1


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


def bits(row) -> str:
    return "".join("1" if x else "0" for x in row)


def statuses(S: np.ndarray, needs: list[int], horizon_steps: int, n_data: int) -> np.ndarray:
    """Verdict of every cell (for plots and tests): array of 'GO' / 'DELAY' / 'NO_GO' / 'NO_DATA'. Not stored."""
    out = np.empty(S.shape, dtype=object)
    for j in range(S.shape[0]):
        for c in range(S.shape[1]):
            out[j, c] = verdict(S[j], c, needs[j], horizon_steps, n_data)[0]
    return out


# ---------------------------------------------------------------- the checker of one site
class Checker:
    def __init__(self, solver, horizon_h: float = 24):
        self.solver = solver
        self.horizon_h = horizon_h
        self.S = np.zeros_like(solver.ok)
        self.k0 = solver.k0
        self.locks = [threading.Lock() for _ in solver.jobs]
        self.window_lock = threading.Lock()
        self.row_k0 = [None] * len(solver.jobs)    # window start each S row was derived for (None = never)

    @property
    def jobs(self) -> list[str]:
        return self.solver.ids

    def need(self, job: str) -> int:
        return self.solver.jobs[self.solver.index(job)].need

    def _sync_window(self):
        """Follow the solver's window: a new S of zeros, every row marked not derived. Takes every row lock."""
        if self.k0 != self.solver.k0 or self.S.shape != self.solver.ok.shape:
            with self.window_lock:
                for lk in self.locks:
                    lk.acquire()
                try:
                    if self.k0 != self.solver.k0 or self.S.shape != self.solver.ok.shape:
                        self.S = np.zeros_like(self.solver.ok)
                        self.k0 = self.solver.k0
                        self.row_k0 = [None] * len(self.locks)
                finally:
                    for lk in self.locks:
                        lk.release()

    def _derive(self, j: int, ok_row: np.ndarray, k0: int) -> bool:
        """Write S[j] from an OK row of window k0. False (nothing written) if the window moved meanwhile."""
        s = starts_row(ok_row, self.solver.jobs[j].need)
        with self.locks[j]:
            if k0 != self.k0:
                return False
            self.S[j] = s
            self.row_k0[j] = k0
            return True

    def _srow(self, j: int) -> np.ndarray:
        with self.locks[j]:
            return self.S[j].copy()

    # ------------------------------------------------------------ updates
    def refresh(self, job: str | None = None, now=None):
        """Ask the solver to update one row (or all), then derive only that row of S. `now` moves the window.
        If another thread moves the window in between, the row is computed again for the new window."""
        if now is not None:
            self.solver.advance(now)
        since = time.monotonic()
        for jid in ([job] if job else self.jobs):
            j = self.solver.index(jid)
            for _ in range(3):
                self._sync_window()
                row, k0 = self.solver.update_row_at(jid, since)
                if self._derive(j, row, k0):
                    break
                since = time.monotonic()

    def ensure(self, job: str, now=None):
        """Refresh the row only if this checker never derived it for the current window."""
        if now is not None:
            self.solver.advance(now)
        self._sync_window()
        if self.row_k0[self.solver.index(job)] != self.solver.k0:
            self.refresh(job)

    # ------------------------------------------------------------ reads
    def col(self, t) -> int:
        return step_index(t) - self.k0

    def can_start(self, job: str, t) -> bool | None:
        """One cell of S. None when t is outside the window or past the data."""
        self.ensure(job)
        c = self.col(t)
        if c < 0 or c >= self.S.shape[1] or c + self.need(job) > self.solver.n_data:
            return None
        return bool(self._srow(self.solver.index(job))[c])

    def _range(self, start, end) -> tuple[int, int]:
        a = 0 if start is None else max(0, self.col(start))
        b = self.S.shape[1] if end is None else min(self.S.shape[1], self.col(end))
        return a, max(a, b)

    def row(self, job: str, start=None, end=None) -> dict:
        """S[job, start:end] for the phone: bits, the window, data end and when the row was updated."""
        self.ensure(job)
        j = self.solver.index(job)
        a, b = self._range(start, end)
        up = self.solver.updated.get(job)
        return {"job": job, "kind": "can_start", "t0": step_time(self.k0 + a).isoformat(), "step_min": STEP_MIN,
                "n": b - a, "starts": bits(self._srow(j)[a:b]), "need_steps": self.need(job),
                "min_hours": self.solver.jobs[j].min_hours,
                "data_until": step_time(self.k0 + self.solver.n_data).isoformat(),
                "updated": None if up is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(up)),
                "data_age_s": None if up is None else round(time.time() - up)}

    def rows(self, jobs: list[str] | None = None, start=None, end=None) -> list[dict]:
        return [self.row(j, start, end) for j in (jobs or self.jobs)]

    def ok_rows(self, jobs: list[str] | None = None, start=None, end=None) -> list[dict]:
        """The solver's OK rows (conditions hold, no duration), same shape as row()."""
        out = []
        for job in jobs or self.jobs:
            self.ensure(job)
            j = self.solver.index(job)
            a, b = self._range(start, end)
            out.append({"job": job, "kind": "conditions_ok", "t0": step_time(self.k0 + a).isoformat(),
                        "step_min": STEP_MIN, "n": b - a, "ok": bits(self.solver.row(job)[a:b]),
                        "data_until": step_time(self.k0 + self.solver.n_data).isoformat()})
        return out

    def check(self, job: str, start, horizon_h: float | None = None) -> dict:
        """CheckResult: one job planned at `start`. Verdict from verdict(); windows = OK stretches long enough."""
        self.ensure(job)
        H = int(round((horizon_h or self.horizon_h) * STEPS_PER_H))
        j, c, need = self.solver.index(job), self.col(start), self.need(job)
        srow, okrow = self._srow(j), self.solver.row(job)
        status, first = verdict(srow, c, need, H, self.solver.n_data)
        wins = []
        if c >= 0:
            hi = min(c + H, self.S.shape[1], self.solver.n_data)
            for x, y in runs(okrow, max(c, 0), hi):
                if y - x >= need:
                    wins.append({"start": step_time(self.k0 + x).isoformat(), "end": step_time(self.k0 + y).isoformat(),
                                 "latest_start": step_time(self.k0 + y - need).isoformat(),
                                 "hours": (y - x) / STEPS_PER_H})
        res = {"job": job, "start": step_time(self.k0 + c).isoformat(), "horizon_h": horizon_h or self.horizon_h,
               "status": status, "min_hours": self.solver.jobs[j].min_hours, "windows": wins}
        if status == "DELAY":
            res["earliest_start"] = step_time(self.k0 + first).isoformat()
        return res

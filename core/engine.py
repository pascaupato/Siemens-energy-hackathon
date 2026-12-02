"""
Engine: data from the consumer -> the boolean OK matrix, jobs x time.

  LogicSolver   the server's long-lived matrix for one site (rows = job types from config/jobs/, columns = 10-min
                steps of a window that starts at 00:00 UTC of a day). OK[j, t] = every condition of job j holds at t.
                It does ONE thing: keep that matrix up to date, one row at a time or all of them.
                  update_row(job)   recompute one row from the consumer (data cached there)    O(T * L_j)
                  update_all()      every row                                                  O(T * L)
                  advance(now)      move the window when the day changes (rows become stale until updated)
  matrix(jobs, block)   pure: the same OK matrix for any block of data (tests, visualizer)
  Engine.run(...)       stateless: consumer range -> Matrix (kept for the visualizer and old callers)

Threads: the server handles each request in its own thread and shares one solver per site. Every row has its own
lock; update_row(job) holds only that row's lock (other rows keep being read and updated), and two requests that
update the same row at once are coalesced (the second one waits and reuses the first one's result). Fetching from
the consumer (its cache is a plain dict) is serialised by one data lock; moving the window takes every lock.
Lock order (no deadlock): row locks in index order, then data_lock. update_row holds its row lock, then data_lock.
Reads go through row_copy() / snapshot(), never a half-written row.

The rule itself (literals, run lengths) is in core/logic_engine.py. Durations are NOT used here: whether a job fits
its minimum window is the checker's job (core/checker.py).
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np

from core.consumer import Consumer
from core.logic_engine import (fail_codes, var_bits, Job, Matrix, STEP_MIN, jobs_from_dir, ok_matrix, run_lengths, step_index,
                               step_time)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_DIR = os.path.join(ROOT, "config", "jobs")
STEPS_PER_DAY = 24 * 60 // STEP_MIN


def data_end(block) -> int:
    """Columns [0, data_end) have weather data: one past the last step where any weather variable is present."""
    have = np.zeros(block.n, dtype=bool)
    for v, x in block.series.items():
        if v != "work_hours":
            have |= ~np.isnan(x)
    idx = np.flatnonzero(have)
    return int(idx[-1]) + 1 if len(idx) else 0


def matrix(jobs: list[Job], block) -> Matrix:
    """Block (consumer) -> Matrix. Pure function: same block, same matrix."""
    ok = ok_matrix(jobs, block.series, block.n)
    return Matrix(jobs, block.k0, ok, run_lengths(ok), data_end(block))


def day_start(ts) -> int:
    """Step index of 00:00 UTC of the day of ts."""
    k = step_index(ts)
    return k - k % STEPS_PER_DAY


class LogicSolver:
    def __init__(self, consumer: Consumer, lat: float, lon: float, jobs: list[Job] | None = None,
                 start=None, days: int = 10, steps: int | None = None, align_day: bool = True):
        self.consumer, self.lat, self.lon = consumer, float(lat), float(lon)
        self.jobs = jobs or jobs_from_dir(JOBS_DIR)
        self.ids = [j.id for j in self.jobs]
        self.days, self.steps = days, steps        # window length: `steps` columns if given, else `days` days
        self.counts = {j.id: 0 for j in self.jobs}  # recomputations per row (tests / metrics), written under the row lock
        self.data_lock = threading.Lock()          # consumer cache + window changes
        self.row_locks = [threading.Lock() for _ in self.jobs]
        first = start if start is not None else int(time.time() * 1e9)
        self._rebase(day_start(first) if align_day else step_index(first))

    # ------------------------------------------------------------ window
    def _rebase(self, k0: int):
        self.k0 = k0
        self.n = self.steps or self.days * STEPS_PER_DAY
        self.ok = np.zeros((len(self.jobs), self.n), dtype=bool)
        self.n_data = 0                            # columns [0, n_data) had data at the last update
        self.updated: dict[str, float | None] = {j: None for j in self.ids}   # wall-clock time of each row's update
        self.stamp: dict[str, float] = {j: -1.0 for j in self.ids}           # monotonic time of each row's update

    @property
    def row_updates(self) -> int:
        """Rows recomputed so far, every job."""
        return sum(self.counts.values())

    @property
    def k1(self) -> int:
        return self.k0 + self.n

    def advance(self, now) -> bool:
        """Move the window to start at 00:00 UTC of `now`'s day. True if it moved (every row is then stale)."""
        k = day_start(now)
        if k == self.k0:
            return False
        for lk in self.row_locks:                 # lock order everywhere: row locks (by index), then data_lock
            lk.acquire()
        try:
            with self.data_lock:
                if k != self.k0:
                    self._rebase(k)
        finally:
            for lk in self.row_locks:
                lk.release()
        return True

    # ------------------------------------------------------------ updates
    def index(self, job: str) -> int:
        if job not in self.ids:
            raise KeyError(f"unknown job {job!r}; jobs: {', '.join(self.ids)}")
        return self.ids.index(job)

    def _block(self):
        with self.data_lock:
            return self.consumer.get(self.lat, self.lon, step_time(self.k0), step_time(self.k1))

    def update_row(self, job: str, since: float | None = None) -> np.ndarray:
        """Recompute OK[job, :] only. Returns a copy of the row. `since` (time.monotonic() when the caller asked):
        if another thread finished updating this row after that moment, its result is reused (coalescing)."""
        return self.update_row_at(job, since)[0]

    def update_row_at(self, job: str, since: float | None = None) -> tuple[np.ndarray, int]:
        """update_row() plus the window start k0 that row belongs to, both read under the row's lock (so a window
        move by another thread can never pair a row with the wrong window)."""
        j = self.index(job)
        since = time.monotonic() if since is None else since
        with self.row_locks[j]:
            if self.stamp[job] < since:
                blk = self._block()
                self.ok[j] = ok_matrix([self.jobs[j]], blk.series, blk.n)[0]
                self.n_data = data_end(blk)
                self.updated[job], self.stamp[job] = time.time(), time.monotonic()
                self.counts[job] += 1
            return self.ok[j].copy(), self.k0

    def update_all(self) -> np.ndarray:
        since = time.monotonic()
        for job in self.ids:
            self.update_row(job, since)
        return self.snapshot()

    # ------------------------------------------------------------ reads
    def row(self, job: str) -> np.ndarray:
        """A copy of OK[job, :], read under the row's lock."""
        j = self.index(job)
        with self.row_locks[j]:
            return self.ok[j].copy()

    def snapshot(self) -> np.ndarray:
        return np.array([self.row(j) for j in self.ids]).reshape(self.ok.shape)

    def reasons(self, jobs: list[str], a: int, b: int, variables: list[str] | None = None) -> dict:
        """Columns [a, b) of the window: per job the fail codes (logic_engine.fail_codes), the per-variable boolean rows
        (logic_engine.var_bits) and, per variable, the raw
        forecast values (None = no data). Read from the consumer's cache (one fetch per window, shared)."""
        blk = self._block()
        a, b = max(0, a), min(blk.n, b)
        n = max(0, b - a)
        sl = {v: np.asarray(x, dtype=float)[a:b] for v, x in blk.series.items()}
        out = {"fail": {j: fail_codes(self.jobs[self.index(j)], sl, n) for j in jobs},
               "vars": {j: var_bits(self.jobs[self.index(j)], sl, n) for j in jobs}, "weather": {}}
        for v in variables or []:
            x = sl.get(v)
            out["weather"][v] = [None if x is None or np.isnan(x[i]) else round(float(x[i]), 2) for i in range(n)]
        return out

    def matrix(self) -> Matrix:
        """A copy of the current OK matrix as a logic_engine.Matrix (runs included)."""
        ok = self.snapshot()
        return Matrix(list(self.jobs), self.k0, ok, run_lengths(ok), self.n_data)


class Engine:
    """Stateless: any range from the consumer -> Matrix. The solver above is what the server keeps."""
    def __init__(self, consumer: Consumer | None = None, jobs: list[Job] | None = None):
        self.consumer = consumer or Consumer()
        self.jobs = jobs or jobs_from_dir(JOBS_DIR)

    def run(self, lat, lon, start, end, jobs: list[str] | None = None) -> Matrix:
        js = [j for j in self.jobs if not jobs or j.id in jobs]
        return matrix(js, self.consumer.get(lat, lon, start, end))

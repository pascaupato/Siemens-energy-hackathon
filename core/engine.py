"""
Engine: data from the consumer -> boolean matrices, jobs x time.

  run(lat, lon, start, end)  ->  Matrix  with
      ok[j, t]       all of job j's conditions hold at step t
      starts()[j, t] they hold from t for the job's whole minimum window (n_j steps, no break)

The rule itself (literals, run lengths) lives in core/logic_engine.py; core/checker.py turns the matrix into
GO / DELAY / NO-GO. The previous engine (assess, week, hazards, margins) is core/old_engine.py and uses the same rule.
"""
from __future__ import annotations

import os

import numpy as np

from core.consumer import Consumer
from core.logic_engine import Job, Matrix, jobs_from_config, ok_matrix, run_lengths, step_index

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


class Engine:
    def __init__(self, consumer: Consumer | None = None, jobs: list[Job] | None = None):
        self.consumer = consumer or Consumer()
        self.jobs = jobs or jobs_from_config(os.path.join(ROOT, "config", "thresholds.csv"))

    def run(self, lat, lon, start, end, jobs: list[str] | None = None) -> Matrix:
        js = [j for j in self.jobs if not jobs or j.id in jobs]
        return matrix(js, self.consumer.get(lat, lon, start, end))

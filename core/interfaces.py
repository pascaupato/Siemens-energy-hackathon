"""
Interface contracts of the server pipeline, as typing Protocols / TypedDicts.  CONTRACT_VERSION = "1.0"

    DataSource ──► DataProvider (consumer.py) ──► MatrixEngine (engine.py) ──► DecisionChecker (checker.py)
                                                                              └──► CheckResult (check of one job)

Any implementation that satisfies these signatures AND the invariants in docs/INTERFACES.md can replace the
current one. tests/test_logic_engine.py enforces the invariants; tests/test_interfaces.py checks that the current
classes satisfy the Protocols. Changing a signature or an invariant = bump CONTRACT_VERSION (major if it breaks
callers) and update docs/INTERFACES.md in the same commit.
"""
from __future__ import annotations

from typing import Literal as Lit, Protocol, TypedDict, runtime_checkable

import numpy as np

CONTRACT_VERSION = "1.0"

Status = Lit["GO", "DELAY", "NO_GO", "NO_DATA"]


@runtime_checkable
class DataSource(Protocol):
    """(lat, lon, a, b) -> {variable: float array of length b - a}.
    a, b: absolute 10-min step numbers (UTC, logic_engine.step_index). Missing value = NaN. Units: docs/INTERFACES.md §1."""
    def __call__(self, lat: float, lon: float, a: int, b: int) -> dict[str, np.ndarray]: ...


@runtime_checkable
class DataProvider(Protocol):
    """consumer.Consumer. Returns a Block for steps [start, end), always including `work_hours` (0/1)."""
    fetched_steps: int
    def get(self, lat, lon, start, end, variables=None, now=None): ...
    def evict(self, now) -> list: ...


@runtime_checkable
class MatrixEngine(Protocol):
    """engine.Engine. run() -> logic_engine.Matrix: ok (bool J x T), runs (int J x T), k0, n_data, jobs."""
    consumer: DataProvider
    jobs: list
    def run(self, lat, lon, start, end, jobs: list[str] | None = None): ...


@runtime_checkable
class DecisionChecker(Protocol):
    """checker.Checker. decisions() -> (Matrix, Decisions); check() -> CheckResult."""
    def decisions(self, lat, lon, start, end, horizon_h: float = 24): ...
    def check(self, job: str, lat, lon, start, horizon_h: float = 24) -> "CheckResult": ...


class Window(TypedDict):
    start: str          # ISO 8601 UTC, first step of a continuous OK stretch
    end: str            # ISO 8601 UTC, end of the stretch (exclusive)
    latest_start: str   # end - min_hours
    hours: float        # (end - start) in hours, >= min_hours


class CheckResult(TypedDict, total=False):
    job: str
    start: str              # planned start, ISO 8601 UTC
    horizon_h: float
    status: Status
    min_hours: float
    windows: list[Window]   # every stretch inside [start, start + horizon) long enough for the job
    earliest_start: str     # only when status == "DELAY"

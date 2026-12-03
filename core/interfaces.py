"""
Interface contracts of the server pipeline, as typing Protocols / TypedDicts.  CONTRACT_VERSION = "2.1"

    DataSource ──► DataProvider (consumer.py) ──► Solver (engine.LogicSolver: OK matrix) ──► StartChecker (checker.py:
                                                   update_row / update_all                   S matrix, refresh(job),
                                                                                              can_start, row, check)
    server agent (ai/): ChatProvider (providers.py) ──► agent.reply ──► AgentTool (tools.py, over the classes above) ──► ChatReply

Any implementation that satisfies these signatures AND the invariants in docs/INTERFACES.md can replace the
current one. tests/test_logic_engine.py enforces the invariants; tests/test_interfaces.py checks that the current
classes satisfy the Protocols. Changing a signature or an invariant = bump CONTRACT_VERSION (major if it breaks
callers) and update docs/INTERFACES.md in the same commit.
"""
from __future__ import annotations

from typing import Literal as Lit, Protocol, TypedDict, runtime_checkable

import numpy as np

CONTRACT_VERSION = "2.1"      # 2.1: chat/explain answers carry server-built cards + path; 2.0: one OK matrix in the solver, one S matrix in the checker (was 3 matrices); 1.1: agent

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
class Solver(Protocol):
    """engine.LogicSolver: the server's OK matrix of one site (bool J x n, columns k0 .. k1-1, rows = ids).
    update_row(job) recomputes one row, update_all() every row, advance(now) moves the window to now's day."""
    ids: list
    k0: int
    n_data: int
    ok: np.ndarray
    updated: dict
    def update_row(self, job: str) -> np.ndarray: ...
    def update_all(self) -> np.ndarray: ...
    def advance(self, now) -> bool: ...
    def row(self, job: str) -> np.ndarray: ...


@runtime_checkable
class StartChecker(Protocol):
    """checker.Checker over a Solver: S matrix (bool J x n). refresh(job) updates one solver row and its S row."""
    S: np.ndarray
    def refresh(self, job: str | None = None, now=None) -> None: ...
    def can_start(self, job: str, t) -> bool | None: ...
    def row(self, job: str, start=None, end=None) -> "StartRow": ...
    def rows(self, jobs=None, start=None, end=None) -> list: ...
    def ok_rows(self, jobs=None, start=None, end=None) -> list: ...
    def check(self, job: str, start, horizon_h: float | None = None) -> "CheckResult": ...


class StartRow(TypedDict):
    """What the phone stores per job (checker.row)."""
    job: str
    kind: str               # "can_start"
    t0: str                 # ISO UTC of the first column
    step_min: int           # 10
    n: int
    starts: str             # "0011…": S[job, t0 + i·10 min]
    need_steps: int         # min_hours · 6
    min_hours: float
    data_until: str         # first column without data (ISO UTC)
    updated: str | None     # when the server last recomputed this row (ISO UTC)
    data_age_s: int | None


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


# ---------------------------------------------------------------- server agent (ai/), docs/INTERFACES.md §10
@runtime_checkable
class ChatProvider(Protocol):
    """ai/providers.py. Keeps the conversation in its own API's format between rounds.
    start(system, [{role, content}], [Tool.spec()]) -> state; step(state) -> Turn(text, calls, stop, raw);
    add_results(state, turn, [(Call, output_json, is_error)]) appends the tool results."""
    name: str
    def start(self, system: str, messages: list[dict], tools: list[dict]): ...
    def step(self, state): ...
    def add_results(self, state, turn, results: list) -> None: ...


@runtime_checkable
class AgentTool(Protocol):
    """ai/tools.py Tool. fn(args, Context) -> JSON-able dict, read-only; bad args raise tools.ToolError."""
    name: str
    description: str
    schema: dict
    def spec(self) -> dict: ...


class ToolCallTrace(TypedDict, total=False):
    name: str
    input: dict
    output: dict            # present when the call worked
    error: str              # present when it was rejected (sent back to the model as an error)


class ChatReply(TypedDict):
    message: dict           # {"role": "assistant", "content": str}: the only thing the client appends
    guard: str | None       # None | emergency | down | numbers | verdict | refusal | max_steps | no_answer
    tool_calls: list[ToolCallTrace]
    provider: str | None    # None when a safety phrase answered without a model
    model: str | None
    steps: int              # model rounds used (0 = no model)
    text: str               # = message.content: 1-2 short sentences around the cards
    cards: list             # standard report cards built by the server from the tool results (ai/cards.py)
    path: str               # "fast" (server called the tools, one short model call) | "agent" (tool loop) | "safety"

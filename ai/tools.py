"""
Tools the server agent may call. Each one is a thin, read-only wrapper over the public API of core/ (INTERFACES §3–§6):
the model chooses WHICH tool and WITH WHAT arguments; every verdict and number comes from the engine.

  logic_matrix(from, to, jobs?)          engine matrix as intervals: when every condition holds (ok) and when a job can start
  check_job(job, start, horizon_h?)      checker.check: GO / DELAY / NO_GO / NO_DATA + every window in the horizon
  job_limits(job?)                       the limits of each job (config/thresholds.csv), min window, working hours

Contract (docs/INTERFACES.md §10): TOOLS maps name -> Tool(name, description, schema, fn). fn(args, ctx) -> JSON-able
dict; bad input raises ToolError (the agent sends the message back to the model as an error result). Tools never
write anything, never call a model, and never read weather outside the consumer. Adding a tool = add it to TOOLS,
document it in INTERFACES §10 and test it in tests/test_agent.py.
"""
from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field
from typing import Callable

from core.logic_engine import step_index, step_time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config")
MAX_RANGE_H = 5 * 24          # logic_matrix: at most 5 days per call
HORIZONS = (24, 120)          # technician 24 h, site manager 5 days


class ToolError(ValueError):
    """Bad arguments. The message goes back to the model, never to the user as a verdict."""


@dataclass
class Context:
    """What the tools need for one /api/chat request. Built by the server; tests build it from a pack."""
    checker: object                         # core.checker.Checker (DecisionChecker)
    site: dict                              # {"name", "lat", "lon"}
    now: str                                # ISO 8601 UTC: "today" for the model
    role: str = "tech"                      # "tech" | "manager": default horizon 24 h | 120 h
    config_dir: str = CONFIG
    lock: object = None                     # optional threading.Lock: the server shares one checker between requests

    @property
    def horizon_h(self) -> int:
        return 120 if self.role == "manager" else 24


@dataclass
class Tool:
    name: str
    description: str
    schema: dict                            # JSON Schema of the arguments (object)
    fn: Callable[[dict, Context], dict] = field(repr=False)

    def spec(self) -> dict:
        """Provider-neutral spec; providers.py converts it to each API's format."""
        return {"name": self.name, "description": self.description, "input_schema": self.schema}


# ---------------------------------------------------------------- helpers
def _jobs(ctx: Context) -> dict:
    with open(os.path.join(ctx.config_dir, "tasks.json"), encoding="utf-8") as f:
        return json.load(f)


def _job(args: dict, ctx: Context, required=True) -> str | None:
    j = args.get("job")
    if j in (None, "") and not required:
        return None
    known = _jobs(ctx)
    if j not in known:
        raise ToolError(f"unknown job {j!r}; jobs: {', '.join(known)}")
    return j


def _time(args: dict, key: str):
    v = args.get(key)
    if not isinstance(v, str) or not v:
        raise ToolError(f"{key} is required, ISO 8601 UTC like 2025-02-22T08:00:00Z")
    try:
        return step_time(step_index(v))
    except Exception:  # noqa: BLE001 — pandas raises several types
        raise ToolError(f"{key}={v!r} is not a date-time; use ISO 8601 UTC like 2025-02-22T08:00:00Z")


def _iso(k: int) -> str:
    return step_time(k).isoformat()


def _runs(row) -> list[tuple[int, int]]:
    out, i, n = [], 0, len(row)
    while i < n:
        if row[i]:
            j = i
            while j < n and row[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


# ---------------------------------------------------------------- tools
def logic_matrix(args: dict, ctx: Context) -> dict:
    a, b = _time(args, "from"), _time(args, "to")
    ka, kb = step_index(a), step_index(b)
    if kb <= ka:
        raise ToolError("'to' must be after 'from'")
    if kb - ka > MAX_RANGE_H * 6:
        raise ToolError(f"at most {MAX_RANGE_H} h per call")
    want = args.get("jobs") or None
    if want is not None:
        if not isinstance(want, list):
            raise ToolError("jobs must be a list of job ids")
        for j in want:
            _job({"job": j}, ctx)
    m = ctx.checker.engine.run(ctx.site["lat"], ctx.site["lon"], a, b, want)
    S, nd = m.starts(), m.n_data if m.n_data is not None else m.ok.shape[1]
    jobs = {}
    for i, jb in enumerate(m.jobs):
        ok = [{"from": _iso(m.k0 + x), "to": _iso(m.k0 + y), "hours": round((y - x) / 6, 2)} for x, y in _runs(m.ok[i, :nd])]
        st = [{"from": _iso(m.k0 + x), "until": _iso(m.k0 + y - 1)} for x, y in _runs(S[i, :nd])]
        jobs[jb.id] = {"min_hours": jb.min_hours, "all_conditions_ok": ok, "can_start": st,
                       "ok_count": len(ok), "can_start_count": len(st)}
    return {"site": ctx.site.get("name"), "from": _iso(ka), "to": _iso(kb), "step_min": 10,
            "data_until": _iso(m.k0 + nd), "jobs": jobs,
            "note": "times UTC; can_start = start at any step in [from, until] and the job's whole window fits"}


def check_job(args: dict, ctx: Context) -> dict:
    job = _job(args, ctx)
    start = _time(args, "start")
    h = args.get("horizon_h", ctx.horizon_h)
    if h not in HORIZONS:
        raise ToolError(f"horizon_h must be one of {HORIZONS}")
    r = dict(ctx.checker.check(job, ctx.site["lat"], ctx.site["lon"], start, h))
    r["job_name"] = _jobs(ctx)[job]["name"]["en"]
    r["windows_count"] = len(r["windows"])
    r["site"] = ctx.site.get("name")
    return r


def job_limits(args: dict, ctx: Context) -> dict:
    only = _job(args, ctx, required=False)
    names = _jobs(ctx)
    with open(os.path.join(ctx.config_dir, "variables.json"), encoding="utf-8") as f:
        units = {k: v.get("unit", "") for k, v in json.load(f).items() if not k.startswith("_")}
    out: dict = {}
    with open(os.path.join(ctx.config_dir, "thresholds.csv"), newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
            if only and r["task"] != only:
                continue
            j = out.setdefault(r["task"], {"name": names.get(r["task"], {}).get("name", {}).get("en", r["task"]),
                                           "min_hours": float(r["min_window_h"]), "conditions": [],
                                           "working_hours_utc": "08:00-17:00"})
            j["conditions"].append({"variable": r["variable"], "op": r["operator"], "limit": float(r["limit"]),
                                    "unit": units.get(r["variable"], "")})
    return {"jobs": out, "note": "a job is safe at a step only if EVERY condition holds; missing data counts as unsafe"}


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("logic_matrix",
         "When each job's weather conditions hold at the site, as UTC intervals, from the logic engine. "
         "Use it for overviews ('which days work for the crane this week?'). At most 5 days per call.",
         {"type": "object", "additionalProperties": False, "required": ["from", "to"], "properties": {
             "from": {"type": "string", "description": "ISO 8601 UTC start, e.g. 2025-02-22T00:00:00Z"},
             "to": {"type": "string", "description": "ISO 8601 UTC end (exclusive)"},
             "jobs": {"type": "array", "items": {"type": "string"}, "description": "job ids; omit for all"}}},
         logic_matrix),
    Tool("check_job",
         "The safety verdict for one job planned at one time: GO, DELAY (a later start fits: see earliest_start), "
         "NO_GO or NO_DATA, plus every window inside the horizon. Use it for every 'can we / is it safe' question.",
         {"type": "object", "additionalProperties": False, "required": ["job", "start"], "properties": {
             "job": {"type": "string", "description": "job id from job_limits"},
             "start": {"type": "string", "description": "planned start, ISO 8601 UTC"},
             "horizon_h": {"type": "integer", "enum": list(HORIZONS),
                           "description": "how far ahead a delay may go: 24 (technician) or 120 (site manager)"}}},
         check_job),
    Tool("job_limits",
         "The weather limits of each job (wind, gusts, lightning, rain, ice, temperature, humidity), its minimum "
         "continuous window and the working hours. Use it to explain WHY, or to list the job ids.",
         {"type": "object", "additionalProperties": False, "properties": {
             "job": {"type": "string", "description": "job id; omit for every job"}}},
         job_limits),
]}


def run_tool(name: str, args, ctx: Context) -> dict:
    """Validate and run one tool call. Unknown tool or bad arguments -> ToolError."""
    t = TOOLS.get(name)
    if t is None:
        raise ToolError(f"unknown tool {name!r}; tools: {', '.join(TOOLS)}")
    if not isinstance(args, dict):
        raise ToolError("arguments must be a JSON object")
    extra = set(args) - set(t.schema["properties"])
    if extra:
        raise ToolError(f"unknown argument(s) {sorted(extra)} for {name}")
    if ctx.lock is None:
        return t.fn(args, ctx)
    with ctx.lock:
        return t.fn(args, ctx)

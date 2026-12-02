"""
Tools the server agent may call. The agent talks ONLY to the checker of the site (core/checker.py), which is the
single source of truth for GO / DELAY / NO-GO; the model chooses which tool and with what arguments, never a verdict.

  checker_rows(jobs?, from?, to?)    1..n rows of the checker's S matrix ("can start here"), as intervals
  logic_rows(jobs?, from?, to?)      1..n rows of the solver's OK matrix ("all conditions hold"), as intervals
  can_start(job, time)               one cell of S: true / false / null (no data)
  check_job(job, start, horizon_h?)  checker.check: GO / DELAY / NO_GO / NO_DATA, earliest start, windows
  job_limits(job?)                   the job's conditions and minimum window (config/jobs/)

Every read refreshes the rows it needs once per request (checker.refresh(job): one solver row + one S row).
Contract (docs/INTERFACES.md §10): TOOLS maps name -> Tool(name, description, schema, fn). fn(args, ctx) -> JSON-able
dict; bad input raises ToolError (sent back to the model as an error). Tools never write anything but the shared
matrices' rows, never call a model, never read weather outside the consumer.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from core.logic_engine import job_specs, step_index, step_time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_DIR = os.path.join(ROOT, "config", "jobs")
MAX_RANGE_H = 5 * 24          # rows: at most 5 days per call
HORIZONS = (24, 120)          # technician 24 h, site manager 5 days


class ToolError(ValueError):
    """Bad arguments. The message goes back to the model, never to the user as a verdict."""


@dataclass
class Context:
    """What the tools need for one /api/chat request."""
    sites: object                           # core.sites.Sites (shared server state)
    site: str                               # site id, e.g. "suderdeich"
    now: str                                # ISO 8601 UTC: "now" for the model and the default start
    role: str = "tech"                      # "tech" | "manager": default horizon 24 h | 120 h
    jobs_dir: str = JOBS_DIR
    refreshed: set = field(default_factory=set)   # rows already refreshed in this request

    @property
    def horizon_h(self) -> int:
        return 120 if self.role == "manager" else 24

    def checker(self):
        return self.sites.checker(self.site, self.now)

    def fresh(self, jobs: list[str]):
        """Refresh each row once per request (the phone's rule: ask the server for the row, then decide)."""
        c = self.checker()
        for j in jobs:
            if j not in self.refreshed:
                c.refresh(j)
                self.refreshed.add(j)
        return c


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    fn: Callable[[dict, Context], dict] = field(repr=False)

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.schema}


# ---------------------------------------------------------------- helpers
def _specs(ctx: Context) -> dict:
    return job_specs(ctx.jobs_dir)


def _job(j, ctx: Context) -> str:
    known = _specs(ctx)
    if j not in known:
        raise ToolError(f"unknown job {j!r}; jobs: {', '.join(known)}")
    return j


def _jobs(args: dict, ctx: Context) -> list[str]:
    want = args.get("jobs")
    if want is None:
        return list(ctx.checker().jobs)
    if not isinstance(want, list) or not want:
        raise ToolError("jobs must be a non-empty list of job ids")
    return [_job(j, ctx) for j in want]


def _time(v, key: str):
    if not isinstance(v, str) or not v:
        raise ToolError(f"{key} is required, ISO 8601 UTC like 2025-02-22T08:00:00Z")
    try:
        return step_time(step_index(v))
    except Exception:  # noqa: BLE001
        raise ToolError(f"{key}={v!r} is not a date-time; use ISO 8601 UTC like 2025-02-22T08:00:00Z")


def _range(args: dict, ctx: Context):
    a = _time(args["from"], "from") if args.get("from") else _time(ctx.now, "now")
    b = _time(args["to"], "to") if args.get("to") else step_time(step_index(a) + 24 * 6)
    if b <= a:
        raise ToolError("'to' must be after 'from'")
    if (step_index(b) - step_index(a)) > MAX_RANGE_H * 6:
        raise ToolError(f"at most {MAX_RANGE_H} h per call")
    return a, b


def _intervals(bitstr: str, t0: str) -> list[dict]:
    k0, out, i, n = step_index(t0), [], 0, len(bitstr)
    while i < n:
        if bitstr[i] == "1":
            j = i
            while j < n and bitstr[j] == "1":
                j += 1
            out.append({"from": step_time(k0 + i).isoformat(), "until": step_time(k0 + j - 1).isoformat(),
                        "steps": j - i})
            i = j
        else:
            i += 1
    return out


# ---------------------------------------------------------------- tools
def checker_rows(args: dict, ctx: Context) -> dict:
    jobs, (a, b) = _jobs(args, ctx), _range(args, ctx)
    c = ctx.fresh(jobs)
    out = {}
    for r in c.rows(jobs, a, b):
        iv = _intervals(r["starts"], r["t0"])
        out[r["job"]] = {"can_start": iv, "can_start_count": len(iv), "min_hours": r["min_hours"]}
    return {"site": ctx.site, "from": a.isoformat(), "to": b.isoformat(), "data_until": r["data_until"], "jobs": out,
            "note": "can_start: the job may START at any 10-min step from 'from' to 'until' and still finish its window"}


def logic_rows(args: dict, ctx: Context) -> dict:
    jobs, (a, b) = _jobs(args, ctx), _range(args, ctx)
    c = ctx.fresh(jobs)
    out = {}
    for r in c.ok_rows(jobs, a, b):
        iv = _intervals(r["ok"], r["t0"])
        out[r["job"]] = {"conditions_ok": iv, "conditions_ok_count": len(iv)}
    return {"site": ctx.site, "from": a.isoformat(), "to": b.isoformat(), "data_until": r["data_until"], "jobs": out,
            "note": "conditions_ok: every weather condition holds at that step (no duration: use checker_rows to start)"}


def can_start(args: dict, ctx: Context) -> dict:
    job, t = _job(args.get("job"), ctx), _time(args.get("time"), "time")
    v = ctx.fresh([job]).can_start(job, t)
    return {"job": job, "time": t.isoformat(), "can_start": v,
            "note": "null = no forecast that far" if v is None else "one cell of the checker's matrix"}


def check_job(args: dict, ctx: Context) -> dict:
    job = _job(args.get("job"), ctx)
    start = _time(args.get("start") or ctx.now, "start")
    h = args.get("horizon_h", ctx.horizon_h)
    if h not in HORIZONS:
        raise ToolError(f"horizon_h must be one of {HORIZONS}")
    r = dict(ctx.fresh([job]).check(job, start, h))
    r["job_name"] = _specs(ctx)[job]["name"]["en"]
    r["windows_count"] = len(r["windows"])
    r["site"] = ctx.site
    return r


def job_limits(args: dict, ctx: Context) -> dict:
    specs = _specs(ctx)
    only = _job(args["job"], ctx) if args.get("job") else None
    with open(os.path.join(ROOT, "config", "variables.json"), encoding="utf-8") as f:
        import json
        units = {k: v.get("unit", "") for k, v in json.load(f).items() if not k.startswith("_")}
    out = {}
    for jid, s in specs.items():
        if only and jid != only:
            continue
        out[jid] = {"name": s["name"]["en"], "min_hours": s["min_hours"],
                    "working_hours_utc": "%02d:00-%02d:00" % tuple(s["working_hours_utc"]),
                    "conditions": [{**c, "unit": units.get(c["variable"], "")} for c in s["conditions"]]}
    return {"jobs": out, "note": "a job is safe at a step only if EVERY condition holds; missing data counts as unsafe"}


_JOBS_ARR = {"type": "array", "items": {"type": "string"}, "description": "job ids (1..n); omit for all"}
_FROM = {"type": "string", "description": "ISO 8601 UTC; default now"}
_TO = {"type": "string", "description": "ISO 8601 UTC, exclusive; default from + 24 h; at most 5 days"}

TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("checker_rows",
         "Rows of the checker's matrix: for each job, the UTC intervals in which it can START and still finish its "
         "minimum window. The source of truth for when work can begin. Use it for 'when can we…' and overviews.",
         {"type": "object", "additionalProperties": False, "properties": {"jobs": _JOBS_ARR, "from": _FROM, "to": _TO}},
         checker_rows),
    Tool("logic_rows",
         "Rows of the logic solver's matrix: for each job, the UTC intervals in which every weather condition holds "
         "(no duration). Use it to explain why a start is not possible.",
         {"type": "object", "additionalProperties": False, "properties": {"jobs": _JOBS_ARR, "from": _FROM, "to": _TO}},
         logic_rows),
    Tool("can_start",
         "One cell of the checker's matrix: can this job start at this exact time? true, false, or null (no data).",
         {"type": "object", "additionalProperties": False, "required": ["job", "time"], "properties": {
             "job": {"type": "string"}, "time": {"type": "string", "description": "ISO 8601 UTC"}}},
         can_start),
    Tool("check_job",
         "The verdict for one job planned at one time: GO, DELAY (with earliest_start), NO_GO or NO_DATA, plus every "
         "window inside the horizon. Use it for every 'can we / is it safe' question.",
         {"type": "object", "additionalProperties": False, "required": ["job"], "properties": {
             "job": {"type": "string", "description": "job id from job_limits"},
             "start": {"type": "string", "description": "planned start, ISO 8601 UTC; default now"},
             "horizon_h": {"type": "integer", "enum": list(HORIZONS),
                           "description": "how far ahead a delay may go: 24 (technician) or 120 (site manager)"}}},
         check_job),
    Tool("job_limits",
         "The weather limits of each job, its minimum continuous window and the working hours. Use it to explain "
         "WHY, or to list the job ids.",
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
    return t.fn(args, ctx)

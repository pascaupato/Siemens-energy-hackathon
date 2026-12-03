"""
Tools the server agent may call. The agent talks ONLY to the checker of the site (core/checker.py), which is the
single source of truth for GO / DELAY / NO-GO; the model chooses which tool and with what arguments, never a verdict.

  checker_rows(jobs?, from?, to?)    1..n rows of the checker's S matrix ("can start here"), as intervals
  logic_rows(jobs?, from?, to?)      1..n rows of the solver's OK matrix ("all conditions hold"), as intervals
  can_start(job, time)               one cell of S: true / false / null (no data)
  check_job(job, start, horizon_h?)  checker.check: GO / DELAY / NO_GO / NO_DATA, earliest start, windows
  job_limits(job?)                   the job's conditions and minimum window (config/jobs/)
  list_jobs(role?)                   job ids, names (EN/ES/DE), min_hours, role
  list_scenarios()                   the 12 official scenarios (app/packs/index.json): site, task, role, dates, now
  site_info()                        this site: name, coordinates, data range (t0, data_until), now
  weather(site?, from?, to?, step=1h|10m, variables?)   raw forecast values, hourly (<= 144 h) or 10-min (<= 24 h); NO_DATA outside
  window_report(job, start?)         per condition in the job window: limit, worst value, min-max, ok (= app Details)
  best_window(job, start?)           the start with the largest minimum margin to the limits, if clearly better
  delay_options(job, start?)         the other windows inside the horizon where the whole job fits
  first_failure(job, time?)          the first step from `time` within the job window where it is not safe, and why
  forecast_age()                     when this server last refreshed the rows (minutes ago)

Every read refreshes the rows it needs once per request (checker.refresh(job): one solver row + one S row).
Contract (docs/INTERFACES.md §10): TOOLS maps name -> Tool(name, description, schema, fn). fn(args, ctx) -> JSON-able
dict; bad input raises ToolError (sent back to the model as an error). Tools never write anything but the shared
matrices' rows, never call a model, never read weather outside the consumer.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from ai import report
from core import workhours
from core.logic_engine import job_specs, step_index, step_time, steps_for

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


# ---------------------------------------------------------------- project tools (read-only: checker, packs, config)
def _units() -> dict:
    import json
    with open(os.path.join(ROOT, "config", "variables.json"), encoding="utf-8") as f:
        return {k: v.get("unit", "") for k, v in json.load(f).items() if not k.startswith("_")}


def iso(t) -> str:
    """Card / tool time format: 2025-02-22T08:00Z (minutes, UTC)."""
    return t.strftime("%Y-%m-%dT%H:%MZ")


def _data(ctx: Context, job: str, a: int, b: int) -> dict:
    """values[v][i] for checker columns [a, b) (index 0 = column a): the job's variables + work_hours."""
    c = ctx.fresh([job])
    vs = sorted({cd["variable"] for cd in _specs(ctx)[job]["conditions"]} | {"work_hours"})
    w = c.solver.reasons([job], a, b, vs)["weather"]
    lead = max(0, -a)                                    # columns before the window have no data
    return {v: [None] * lead + w.get(v, []) for v in vs}


def _job_ctx(args: dict, ctx: Context, key: str = "start"):
    job = _job(args.get("job"), ctx)
    t = _time(args.get(key) or ctx.now, key)
    c = ctx.fresh([job])
    spec = _specs(ctx)[job]
    return job, t, c, spec, steps_for(spec["min_hours"])


def _windows(c, job, start, horizon_h) -> list[tuple[int, int]]:
    r = c.check(job, start, horizon_h)
    return r, [(c.col(step_time(step_index(w["start"]))), c.col(step_time(step_index(w["end"])))) for w in r["windows"]]


def list_jobs(args: dict, ctx: Context) -> dict:
    role = args.get("role")
    if role not in (None, "technician", "manager"):
        raise ToolError("role must be technician or manager")
    return {"jobs": [{"job": j, "name": s["name"], "min_hours": s["min_hours"], "role": s["role"]}
                     for j, s in _specs(ctx).items() if role in (None, s["role"])]}


def list_scenarios(args: dict, ctx: Context) -> dict:
    import json
    with open(os.path.join(ROOT, "app", "packs", "index.json"), encoding="utf-8") as f:
        d = json.load(f)
    sc = d.get("scenarios", d) if isinstance(d, dict) else d
    return {"scenarios": [{k: x.get(k) for k in ("id", "n", "attempt", "task", "role", "site", "date_ini", "date_end", "now")} for x in sc]}


def site_info(args: dict, ctx: Context) -> dict:
    c = ctx.checker()
    c = ctx.fresh(list(c.jobs)[:1])                      # loads the data, so data_until is known
    info = ctx.sites.info(ctx.site)
    return {"site": ctx.site, "name": info.get("name"), "lat": info.get("lat"), "lon": info.get("lon"), "now": ctx.now,
            "t0": iso(step_time(c.k0)), "data_until": iso(step_time(c.k0 + c.solver.n_data)), "step_min": 10,
            "working_hours_utc": list(workhours.span())}


def available(ctx: Context) -> tuple[str, str]:
    """The range the assistant can answer for: from now (floored to the step) to the end of the forecast data."""
    c = ctx.fresh(list(ctx.checker().jobs)[:1])         # loads the data, so its end is known
    return iso(step_time(step_index(ctx.now))), iso(step_time(c.k0 + c.solver.n_data))


STEPS = {"1h": 6, "10m": 1, "hour": 6, "10min": 1}      # "hour" / "10min": older names, still accepted


def weather(args: dict, ctx: Context) -> dict:
    """Raw forecast rows. Hourly by default; 10-min rows only when asked (step "10m"). Outside the data: NO_DATA."""
    units = _units()
    if args.get("site") not in (None, "", ctx.site):
        raise ToolError(f"this assistant answers for site {ctx.site!r} only")
    want = args.get("variables") or ["wind_speed", "wind_gust", "precipitation", "lightning", "temperature", "humidity", "blade_ice"]
    bad = [v for v in want if v not in units or v == "work_hours"]
    if bad:
        raise ToolError(f"unknown variable(s) {bad}; variables: {', '.join(v for v in units if v != 'work_hours')}")
    step = args.get("step") or "1h"
    if step not in STEPS:
        raise ToolError("step must be '1h' (default) or '10m'")
    every = STEPS[step]
    a = _time(args.get("from") or ctx.now, "from")
    b = _time(args["to"], "to") if args.get("to") else step_time(step_index(a) + (3 if every == 1 else 24) * 6)
    n = step_index(b) - step_index(a)
    if n <= 0:
        raise ToolError("'to' must be after 'from'")
    if n > (24 if every == 1 else 144) * 6:
        raise ToolError("at most 24 h at 10-min steps, 144 h hourly")
    lo, hi = available(ctx)
    if step_index(a) < step_index(lo) or step_index(b) > step_index(hi):
        return {"site": ctx.site, "status": "NO_DATA", "from": iso(a), "to": iso(b), "available_from": lo, "available_to": hi,
                "note": "no forecast for (part of) that time: say so, never guess"}
    c = ctx.fresh(list(ctx.checker().jobs)[:1])         # loads the site's data once per request
    ca = c.col(a)
    w = c.solver.reasons([], ca, ca + n, list(want))["weather"]
    rows = [{"time": iso(step_time(step_index(a) + i)),
             "values": [(None if w[v][i] is None else round(w[v][i], 2)) if i < len(w[v]) else None for v in want]}
            for i in range(0, n, every)]
    return {"site": ctx.site, "status": "OK", "step_min": 10 * every, "variables": [{"variable": v, "unit": units[v]} for v in want],
            "rows": rows}


def window_report(args: dict, ctx: Context) -> dict:
    job, t, c, spec, need = _job_ctx(args, ctx)
    s = c.col(t)
    vals = _data(ctx, job, s, s + need)
    units = _units()
    rows = report.window_stats(vals, spec["conditions"], 0, need)
    for r in rows:
        r["unit"] = units.get(r["variable"], "")
        r["margin"] = None if r["margin"] is None else round(r["margin"], 3)
        if r["variable"] == "work_hours":
            r["hours_utc"] = list(spec["working_hours_utc"])
    return {"job": job, "start": iso(t), "end": iso(step_time(step_index(t) + need)), "ok": all(r["ok"] for r in rows),
            "rows": rows}


def best_window(args: dict, ctx: Context) -> dict:
    job, t, c, spec, need = _job_ctx(args, ctx)
    r, wins = _windows(c, job, t, ctx.horizon_h)
    s, frm = c.col(t), c.col(_time(ctx.now, "now"))
    lo = min([s, frm] + [a for a, _ in wins])
    hi = max([s + need] + [b for _, b in wins])
    vals = _data(ctx, job, lo, hi)
    b = report.best_window(vals, spec["conditions"], s - lo, need, [(a - lo, e - lo) for a, e in wins], frm - lo)
    k0 = c.k0 + lo
    return {"job": job, "start": iso(t), "status": r["status"],
            "best": None if not b else {"start": iso(step_time(k0 + b["start"])), "end": iso(step_time(k0 + b["end"])),
                                        "margin": round(b["margin"], 3), "current_margin": round(b["current"], 3)},
            "note": "best = largest minimum margin to the limits over the whole job window; null if no start is clearly better"}


def delay_options(args: dict, ctx: Context) -> dict:
    job, t, c, spec, need = _job_ctx(args, ctx)
    r, wins = _windows(c, job, t, ctx.horizon_h)
    s, frm = c.col(t), c.col(_time(ctx.now, "now"))
    opts = report.delay_options(wins, need, frm, s if r["status"] == "GO" else None)
    return {"job": job, "start": iso(t), "status": r["status"],
            "options": [{"start": iso(step_time(c.k0 + o["start"])), "end": iso(step_time(c.k0 + o["end"])),
                         "until": iso(step_time(c.k0 + o["until"]))} for o in opts]}


def first_failure(args: dict, ctx: Context) -> dict:
    job, t, c, spec, need = _job_ctx(args, ctx, "time")
    s = c.col(t)
    f = report.first_failure(_data(ctx, job, s, s + need), spec["conditions"], 0, need, bool(args.get("weather_only")))
    if f:
        f = {**f, "at": iso(step_time(step_index(t) + f["at"])), "unit": _units().get(f["variable"], "")}
    return {"job": job, "time": iso(t), "window_end": iso(step_time(step_index(t) + need)), "failure": f}


def forecast_age(args: dict, ctx: Context) -> dict:
    import time as _t
    c = ctx.checker()
    up = [u for u in c.solver.updated.values() if u]
    return {"site": ctx.site, "refreshed_min_ago": None if not up else round((_t.time() - max(up)) / 60, 1),
            "data_until": iso(step_time(c.k0 + c.solver.n_data))}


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
    Tool("list_jobs", "Every job type: id, name (en/es/de), minimum continuous hours, role (technician / manager).",
         {"type": "object", "additionalProperties": False, "properties": {
             "role": {"type": "string", "enum": ["technician", "manager"]}}}, list_jobs),
    Tool("list_scenarios", "The 12 official challenge scenarios: site, job, role, forecast dates and 'now'.",
         {"type": "object", "additionalProperties": False, "properties": {}}, list_scenarios),
    Tool("site_info", "This site: name, coordinates, the forecast data range (t0, data_until) and now.",
         {"type": "object", "additionalProperties": False, "properties": {}}, site_info),
    Tool("weather",
         "Raw forecast values for this site: one row per time, one column per variable, with units. Use it for "
         "'what's the wind / rain / temperature at ...'. Hourly rows (step '1h', default, up to 144 h); 10-minute rows "
         "(step '10m', up to 24 h) ONLY when the user asks for 10-minute detail. Outside the forecast: status NO_DATA.",
         {"type": "object", "additionalProperties": False, "properties": {
             "site": {"type": "string", "description": "site id; omit for this site"},
             "variables": {"type": "array", "items": {"type": "string"}, "description": "e.g. wind_speed, wind_gust, precipitation, lightning, temperature, humidity, blade_ice; omit for all"},
             "from": _FROM, "to": {"type": "string", "description": "ISO 8601 UTC, exclusive; default from + 24 h (1h) or + 3 h (10m)"},
             "step": {"type": "string", "enum": ["1h", "10m"]}}}, weather),
    Tool("window_report",
         "For one job starting at one time: each condition's limit, the worst value inside the job window, min-max and "
         "whether it holds. Use it to explain WHY a verdict.",
         {"type": "object", "additionalProperties": False, "required": ["job"], "properties": {
             "job": {"type": "string"}, "start": {"type": "string", "description": "ISO 8601 UTC; default now"}}}, window_report),
    Tool("best_window",
         "The start (inside the horizon) where the job stays furthest from every limit for its whole window, if it is "
         "clearly better than the planned start.",
         {"type": "object", "additionalProperties": False, "required": ["job"], "properties": {
             "job": {"type": "string"}, "start": {"type": "string", "description": "planned start, ISO 8601 UTC; default now"}}}, best_window),
    Tool("delay_options", "The other windows inside the horizon where the whole job fits (for DELAY / rescheduling).",
         {"type": "object", "additionalProperties": False, "required": ["job"], "properties": {
             "job": {"type": "string"}, "start": {"type": "string", "description": "planned start, ISO 8601 UTC; default now"}}}, delay_options),
    Tool("first_failure", "From a time, the first step inside the job window where the job is not safe and which condition fails.",
         {"type": "object", "additionalProperties": False, "required": ["job"], "properties": {
             "job": {"type": "string"}, "time": {"type": "string", "description": "ISO 8601 UTC; default now"}}}, first_failure),
    Tool("forecast_age", "How long ago this server refreshed its rows, and until when it has forecast data.",
         {"type": "object", "additionalProperties": False, "properties": {}}, forecast_age),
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

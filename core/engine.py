"""
Deterministic safety engine (reference implementation; app/engine.js is a line-by-line port, checked by tests).

Rules from the organisers' Q&A (section 3):
  - All of a task's conditions must hold AT THE SAME TIME throughout a CONTINUOUS window (no splitting).
  - GO: the planned window meets every condition. Final authorisation stays with a human.
  - DELAY: the planned window fails, but a suitable window exists later in the evaluated period.
  - NO-GO: no suitable window in the evaluated period.
  - Thresholds come as CSV; no waiting periods or start restrictions; no need to model climb/descent steps.
Our additions (clearly labelled in the app):
  - CAUTION flag on a GO when a value comes within a margin of its limit (default 10 %).
  - "Safest window": among all feasible starts, the one with the largest distance to the limits.
  - Latest start: last moment the task can begin and still finish inside the window.
"""
from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

STEP_MIN = 10
OPS = {"<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal}


@dataclass
class Rule:
    variable: str
    op: str
    limit: float


@dataclass
class Task:
    id: str
    min_hours: float
    rules: list[Rule] = field(default_factory=list)
    meta: dict = field(default_factory=dict)


def load_tasks(csv_path: str, meta_path: str | None = None) -> dict[str, Task]:
    """CSV: task,variable,operator,limit,min_window_h (one row per condition).
    The official CSV arrives on 3 Dec: adapt `read_rows` if its columns differ."""
    meta = {}
    if meta_path and os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    tasks: dict[str, Task] = {}
    for row in read_rows(csv_path):
        t = tasks.setdefault(row["task"], Task(row["task"], float(row["min_window_h"]), [], meta.get(row["task"], {})))
        t.rules.append(Rule(row["variable"], row["operator"], float(row["limit"])))
    return tasks


def read_rows(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            yield {k.strip().lower(): (v or "").strip() for k, v in row.items()}


def margins(df: pd.DataFrame, task: Task) -> pd.DataFrame:
    """Relative distance to each limit (>0 safe, <=0 breaks the rule), per 10-min step and rule."""
    out = {}
    for r in task.rules:
        x = df[r.variable].to_numpy(dtype=float)
        scale = max(abs(r.limit), 1.0)
        if r.op in ("<", "<="):
            m = (r.limit - x) / scale
            ok = OPS[r.op](x, r.limit)
        else:
            m = (x - r.limit) / scale
            ok = OPS[r.op](x, r.limit)
        m = np.where(ok, np.maximum(m, 1e-9), np.minimum(m, 0.0))   # ties on "<=" count as safe with ~0 margin
        m = np.where(np.isnan(x), -1.0, m)   # no data = not safe, and reported as a hazard (same as app/engine.js)
        if r.limit == 0:                     # "ice <= 0": no ice at all is fully safe, not "close to the limit"
            m = np.where(ok & (x == 0), 1.0, m)
        out[f"{r.variable} {r.op} {r.limit:g}"] = m
    return pd.DataFrame(out, index=df.index)


def step_ok(m: pd.DataFrame) -> np.ndarray:
    return (m > 0).all(axis=1).to_numpy()


def feasible_starts(ok: np.ndarray, need: int) -> np.ndarray:
    """feasible[i] = steps i..i+need-1 are all OK (a continuous window of `need` steps starts at i)."""
    n = len(ok)
    run = np.zeros(n + 1, dtype=int)
    for i in range(n - 1, -1, -1):
        run[i] = run[i + 1] + 1 if ok[i] else 0
    return run[:n] >= need


def windows(ok: np.ndarray, idx: pd.DatetimeIndex, need: int):
    """Maximal continuous OK runs of at least `need` steps -> [(start, end)] (end = end of last good step)."""
    out, i, n = [], 0, len(ok)
    step = pd.Timedelta(minutes=STEP_MIN)
    while i < n:
        if ok[i]:
            j = i
            while j + 1 < n and ok[j + 1]:
                j += 1
            if j - i + 1 >= need:
                out.append((idx[i], idx[j] + step))
            i = j + 1
        else:
            i += 1
    return out


def hazards(df: pd.DataFrame, task: Task, m: pd.DataFrame, a, b) -> list[dict]:
    """Which conditions fail between a and b, from when to when, and the worst value."""
    sel = (m.index >= a) & (m.index < b)
    res = []
    for k, r in zip(m.columns, task.rules):
        bad = m.loc[sel, k] <= 0
        if bad.any():
            times = bad[bad].index
            vals = df.loc[times, r.variable]
            worst = vals.max() if r.op in ("<", "<=") else vals.min()
            res.append({"rule": k, "variable": r.variable, "op": r.op, "limit": r.limit,
                        "from": times[0].isoformat(), "to": (times[-1] + pd.Timedelta(minutes=STEP_MIN)).isoformat(),
                        "minutes": int(bad.sum()) * STEP_MIN,
                        "worst": None if pd.isna(worst) else round(float(worst), 2)})   # all missing -> null, like JS
    return sorted(res, key=lambda h: h["from"])


def assess(df: pd.DataFrame, task: Task, plan_start, plan_hours=None, horizon_h=24, caution=0.10) -> dict:
    """Technician question: can I do this task, starting at plan_start, within the next horizon_h hours?"""
    step = pd.Timedelta(minutes=STEP_MIN)
    plan_start = pd.Timestamp(plan_start).tz_convert("UTC") if pd.Timestamp(plan_start).tzinfo else pd.Timestamp(plan_start, tz="UTC")
    hours = max(plan_hours or task.min_hours, task.min_hours)
    need = int(round(task.min_hours * 60 / STEP_MIN))
    plan_need = int(round(hours * 60 / STEP_MIN))
    end = plan_start + pd.Timedelta(hours=horizon_h)
    period = df[(df.index >= plan_start) & (df.index < end)]
    if len(period) < plan_need:
        return {"task": task.id, "status": "NO_DATA", "plan_start": plan_start.isoformat()}
    m = margins(period, task)
    ok = step_ok(m)
    feas = feasible_starts(ok, need)
    idx = period.index
    wins = windows(ok, idx, need)

    plan_ok = bool(ok[:plan_need].all())
    plan_end = plan_start + pd.Timedelta(hours=hours)
    res = {"task": task.id, "plan_start": plan_start.isoformat(), "plan_end": plan_end.isoformat(),
           "required_h": task.min_hours, "horizon_h": horizon_h,
           "windows": [[a.isoformat(), b.isoformat()] for a, b in wins],
           "hazards_in_plan": hazards(period, task, m, plan_start, plan_end)}

    # safest start: feasible start whose window has the largest minimum margin
    best_i, best_m = None, -1.0
    mins = m.min(axis=1).to_numpy()
    for i in np.flatnonzero(feas):
        w = mins[i:i + need].min()
        if w > best_m + 1e-12:
            best_i, best_m = i, w
    if best_i is not None:
        res["safest"] = {"start": idx[best_i].isoformat(), "end": (idx[best_i] + pd.Timedelta(hours=task.min_hours)).isoformat(),
                         "margin": round(float(best_m), 3)}

    if plan_ok:
        w = next((ww for ww in wins if ww[0] <= plan_start < ww[1]), None)
        wmin = float(mins[:plan_need].min())
        near = [c for c in m.columns if m[c].iloc[:plan_need].min() < caution]
        res.update(status="GO", window=[w[0].isoformat(), w[1].isoformat()] if w else None,
                   latest_start=(w[1] - pd.Timedelta(hours=hours)).isoformat() if w else plan_start.isoformat(),
                   caution=near, plan_margin=round(wmin, 3))
        return res
    later = np.flatnonzero(feas[1:]) + 1
    if len(later):
        i = int(later[0])
        w = next(ww for ww in wins if ww[0] <= idx[i] < ww[1])
        res.update(status="DELAY", window=[w[0].isoformat(), w[1].isoformat()],
                   earliest_start=idx[i].isoformat(),
                   latest_start=(w[1] - pd.Timedelta(hours=task.min_hours)).isoformat())
        return res
    res.update(status="NO_GO", window=None)
    return res


def week(df: pd.DataFrame, tasks: dict[str, Task], start, days=7, day_start_h=0, tz="Europe/Berlin") -> dict:
    """Site manager: for each local day and task, the suitable windows that start that day."""
    start = pd.Timestamp(start)
    local0 = (start.tz_convert(tz) if start.tzinfo else start.tz_localize(tz)).normalize()
    out = {"days": [], "tasks": {}}
    for d in range(days):
        a = (local0 + pd.Timedelta(days=d) + pd.Timedelta(hours=day_start_h)).tz_convert("UTC")
        out["days"].append(a.tz_convert(tz).date().isoformat())
    for tid, task in tasks.items():
        need = int(round(task.min_hours * 60 / STEP_MIN))
        m = margins(df, task)
        ok = step_ok(m)
        wins = windows(ok, df.index, need)
        row = []
        for d in range(days):
            a = (local0 + pd.Timedelta(days=d)).tz_convert("UTC")
            b = a + pd.Timedelta(days=1)
            ws = [(x, y) for x, y in wins if a <= x < b or (x < a < y and y - a >= pd.Timedelta(hours=task.min_hours))]
            ws = [(max(x, a), y) for x, y in ws]
            hz = hazards(df, task, m, a, b)
            row.append({"status": "OK" if ws else "NONE",
                        "windows": [[x.isoformat(), y.isoformat()] for x, y in ws],
                        "main_hazard": max(hz, key=lambda h: h["minutes"])["variable"] if hz else None})
        out["tasks"][tid] = row
    return out

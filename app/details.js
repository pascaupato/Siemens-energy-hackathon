/* Details view of ONE task at ONE chosen start: pure helpers, no DOM, no clock, no I/O (tests/test_details.js).

   - windowStats(): one row per condition (weather variables + working hours) for the job window [start, start + hours) only: the limit(s), the
     min/max in the window, the worst value (nearest the limit side) and whether every 10-min step holds.
   - minMargin(): the smallest relative margin to any weather limit across a window. Same arithmetic as the engine's
     margins() and MarginText.tightest(): (limit - x) / max(|limit|, 1) for upper limits, (x - limit) / ... for lower
     ones, "0 with limit 0" counts as fully safe (1). Missing data = -Infinity (never safe).
   - bestWindow(): "more optimal" = the start whose window has the LARGEST minimum margin to the limits (the job stays
     furthest from every limit for its whole duration). Candidates are every 10-min start whose whole job fits inside
     one of the checker's safe windows. Reported only if it beats the chosen start by at least BETTER_BY (5 points of
     margin), so the view does not suggest a move for a rounding difference. Ties: the earliest start wins.
   - delayOptions(): the other windows where the whole job fits (the checker's windows from `from`), as start/end.
   - blocker(): for NO-GO, the weather variables that fail inside working hours in the horizon, most steps first. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Details = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const MIN = 60000, H = 60 * MIN, BETTER_BY = 0.05;
  const OPS = { "<": (x, l) => x < l, "<=": (x, l) => x <= l, ">": (x, l) => x > l, ">=": (x, l) => x >= l };
  const bad = (x) => x === null || x === undefined || Number.isNaN(x);
  const weather = (task) => task.rules.filter((r) => r.variable !== "work_hours");
  const stepOf = (pack) => (pack.step_min || 10) * MIN;

  /** Indexes of the pack's 10-min steps inside [a, b). */
  function steps(pack, a, b) {
    const t0 = Date.parse(pack.t0), st = stepOf(pack), out = [];
    for (let i = Math.max(0, Math.ceil((a - t0) / st)); t0 + i * st < b; i++) out.push(i);
    return out;
  }

  function margin(r, x) {
    if (r.limit === 0 && x === 0) return 1;
    return (r.op[0] === "<" ? r.limit - x : x - r.limit) / Math.max(Math.abs(r.limit), 1);
  }

  /** One row per condition of the task (weather variables, then working hours if the task has that rule), for the
      window [start, start + hours h). */
  function windowStats(pack, task, start, hours) {
    const idx = steps(pack, start, start + hours * H), vars = [...new Set(task.rules.map((r) => r.variable))]
      .sort((a, b) => (a === "work_hours") - (b === "work_hours"));
    return vars.map((v) => {
      const rules = task.rules.filter((r) => r.variable === v), xs = idx.map((i) => (pack.series[v] || [])[i]);
      const vals = xs.filter((x) => !bad(x)), missing = idx.length === 0 || vals.length < xs.length;
      const min = vals.length ? Math.min(...vals) : null, max = vals.length ? Math.max(...vals) : null;
      const mx = (x) => Math.min(...rules.map((r) => margin(r, x)));   // this value's distance to its nearest limit
      let worst = null, m = null;                                         // worst = the value closest to (or past) a limit
      for (const x of vals) if (m === null || mx(x) < m) { m = mx(x); worst = x; }
      const ok = !missing && vals.every((x) => rules.every((r) => OPS[r.op](x, r.limit)));
      const failSteps = vals.filter((x) => !rules.every((r) => OPS[r.op](x, r.limit))).length;
      return { variable: v, rules: rules.map((r) => ({ op: r.op, limit: r.limit })), min, max, worst, ok, missing, failSteps, margin: m };
    });
  }

  /** Smallest margin to any weather limit over [a, b); -Infinity if a value is missing or the window is empty. */
  function minMargin(pack, task, a, b) {
    const idx = steps(pack, a, b);
    if (!idx.length) return -Infinity;
    let m = Infinity;
    for (const i of idx) for (const r of weather(task)) {
      const x = (pack.series[r.variable] || [])[i];
      if (bad(x)) return -Infinity;
      m = Math.min(m, margin(r, x));
    }
    return m === Infinity ? 1 : m;
  }

  /** windows: [[isoA, isoB], ...] from the checker (safe stretches). Returns {start, end, margin, current} or null. */
  function bestWindow(pack, task, start, hours, windows, from) {
    const st = stepOf(pack), need = hours * H, cur = minMargin(pack, task, start, start + need);
    let best = null;
    for (const [wa, wb] of windows || []) {
      const a0 = Math.max(Date.parse(wa), from === undefined ? -Infinity : from), b = Date.parse(wb);
      for (let s = Math.ceil(a0 / st) * st; s + need <= b; s += st) {
        const m = minMargin(pack, task, s, s + need);
        if (!best || m > best.margin + 1e-9) best = { start: s, end: s + need, margin: m };
      }
    }
    if (!best || best.start === start || !(best.margin >= cur + BETTER_BY)) return null;
    return { ...best, current: cur };
  }

  /** Other windows where the whole job fits, from `from` (rounded up to the step). Skips the one holding `start` if skipStart. */
  function delayOptions(windows, hours, from, opts) {
    const o = opts || {}, st = o.stepMs || 10 * MIN, max = o.max || 6, f = Math.ceil(from / st) * st;
    return (windows || []).map(([a, b]) => [Math.max(Date.parse(a), f), Date.parse(b)])
      .filter(([a, b]) => b - a >= hours * H && !(o.skipStart !== undefined && a <= o.skipStart && o.skipStart < b))
      .slice(0, max).map(([a, b]) => ({ start: a, end: a + hours * H, until: b }));
  }

  /** NO-GO: the weather variable failing the most 10-min steps INSIDE working hours in [from, from + horizonH h)
      (a limit broken only at night blocks nothing). Working hours themselves only if no weather limit fails. */
  function blocker(pack, task, from, horizonH) {
    const wh = pack.series.work_hours, idx = steps(pack, from, from + horizonH * H).filter((i) => !wh || wh[i] > 0.5);
    const all = [];
    for (const v of [...new Set(weather(task).map((r) => r.variable))]) {
      const rules = weather(task).filter((r) => r.variable === v);
      const n = idx.filter((i) => { const x = (pack.series[v] || [])[i]; return !bad(x) && !rules.every((r) => OPS[r.op](x, r.limit)); }).length;   // a real break, not missing data
      if (n) all.push({ variable: v, failSteps: n });
    }
    all.sort((p, q) => q.failSteps - p.failSteps);                        // stable: ties keep the task's rule order
    if (all.length) return { ...all[0], all };
    const w = windowStats(pack, task, from, horizonH).find((r) => r.variable === "work_hours");
    return w && !w.ok ? { variable: "work_hours", failSteps: w.failSteps, all: [{ variable: "work_hours", failSteps: w.failSteps }] } : null;
  }

  /** First 10-min step in [start, start + hours h) where the job is not safe: no data, a weather limit (in the task's
      rule order) or outside working hours. {at (ms), variable, op, limit, value} or null. Same as ai/report.py. */
  function firstFailure(pack, task, start, hours, weatherOnly) {   // weatherOnly: working hours are never a cause
    const t0 = Date.parse(pack.t0), st = stepOf(pack);
    for (const i of steps(pack, start, start + hours * H)) {
      for (const r of weather(task)) {
        const x = (pack.series[r.variable] || [])[i];
        if (bad(x) || !OPS[r.op](x, r.limit)) return { at: t0 + i * st, variable: r.variable, op: r.op, limit: r.limit, value: bad(x) ? null : x };
      }
      const w = weatherOnly ? undefined : (pack.series.work_hours || [])[i];
      if (w !== undefined && !bad(w) && w <= 0.5) return { at: t0 + i * st, variable: "work_hours", op: ">", limit: 0.5, value: w };
    }
    return null;
  }

  return { windowStats, minMargin, bestWindow, delayOptions, blocker, firstFailure, BETTER_BY };
});

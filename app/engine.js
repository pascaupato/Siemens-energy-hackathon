/* Deterministic safety engine — port of core/engine.py (parity checked by tests/test_parity.py).
   Works on the offline pack: pack.t0 (ISO), pack.step_min, pack.series[var] = [values…] (null = missing → unsafe).
   GO / DELAY / NO_GO follow the organisers' Q&A; CAUTION, safest window and latest start are our additions. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Engine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const MIN = 60000;

  const iso = (ms) => new Date(ms).toISOString().replace(".000Z", "+00:00");
  const fmtLimit = (x) => String(Number(x));
  const ruleKey = (r) => `${r.variable} ${r.op} ${fmtLimit(r.limit)}`;
  const OPS = { "<": (x, l) => x < l, "<=": (x, l) => x <= l, ">": (x, l) => x > l, ">=": (x, l) => x >= l };

  /* Steps a duration needs. ONE rounding rule, shared with core/engine.py (steps_for): round the duration to the
     millisecond, then ALWAYS round UP to whole steps (2.75 h = 16.5 steps -> 17). */
  const stepsFor = (hours, stepMin) => Math.ceil(Math.round(hours * 3600000) / (stepMin * MIN));
  const isMissing = (x) => x === null || x === undefined || Number.isNaN(x);

  function timeline(pack) {
    const t0 = Date.parse(pack.t0), step = (pack.step_min || 10) * MIN;
    return { t0, step, n: pack.n, at: (i) => t0 + i * step, index: (ms) => Math.ceil((ms - t0) / step) };
  }

  /* margins[ruleIdx][i]: >0 safe, <=0 breaks the rule (relative distance to the limit) */
  function margins(pack, task, a, b) {
    return task.rules.map((r) => {
      const xs = pack.series[r.variable] || [];
      const scale = Math.max(Math.abs(r.limit), 1), out = new Float64Array(b - a);
      for (let i = a; i < b; i++) {
        const x = xs[i];
        let m;
        if (isMissing(x)) m = -1;          // no data = not safe
        else {
          const ok = OPS[r.op](x, r.limit);
          m = (r.op[0] === "<" ? r.limit - x : x - r.limit) / scale;
          m = ok ? Math.max(m, 1e-9) : Math.min(m, 0);
          if (r.limit === 0 && ok && x === 0) m = 1;
        }
        out[i - a] = m;
      }
      return out;
    });
  }

  function stepOk(M, len) {
    const ok = new Uint8Array(len);
    for (let i = 0; i < len; i++) { ok[i] = 1; for (const m of M) if (!(m[i] > 0)) { ok[i] = 0; break; } }
    return ok;
  }
  function minAcross(M, len) {
    const out = new Float64Array(len);
    for (let i = 0; i < len; i++) { let v = Infinity; for (const m of M) v = Math.min(v, m[i]); out[i] = v; }
    return out;
  }
  function feasibleStarts(ok, need) {
    const n = ok.length, run = new Int32Array(n + 1), f = new Uint8Array(n);
    for (let i = n - 1; i >= 0; i--) run[i] = ok[i] ? run[i + 1] + 1 : 0;
    for (let i = 0; i < n; i++) f[i] = run[i] >= need ? 1 : 0;
    return f;
  }
  /* maximal OK runs ≥ need → [[startMs, endMs]] */
  function windows(ok, at, need, step) {
    const out = [];
    let i = 0;
    while (i < ok.length) {
      if (ok[i]) { let j = i; while (j + 1 < ok.length && ok[j + 1]) j++; if (j - i + 1 >= need) out.push([at(i), at(j) + step]); i = j + 1; }
      else i++;
    }
    return out;
  }
  /* Variables of the task with no value (null / absent) in the first planNeed steps from `a`, in rule order. */
  function missingInPlan(pack, task, a, planNeed, at, step) {
    const out = [], seen = new Set();
    for (const r of task.rules) {
      if (seen.has(r.variable)) continue;
      seen.add(r.variable);
      const xs = pack.series[r.variable] || [];
      let first = -1, last = -1, cnt = 0;
      for (let i = 0; i < planNeed; i++) if (isMissing(xs[a + i])) { if (first < 0) first = i; last = i; cnt++; }
      if (cnt) out.push({ variable: r.variable, from: iso(at(first)), to: iso(at(last) + step), minutes: cnt * (step / MIN) });
    }
    return out;
  }
  function hazards(pack, task, M, base, at, step, a, b) {
    const res = [];
    task.rules.forEach((r, k) => {
      const xs = pack.series[r.variable] || [];
      let first = -1, last = -1, cnt = 0, worst = null;
      for (let i = 0; i < M[k].length; i++) {
        const t = at(i);
        if (t + step <= a || t >= b || M[k][i] > 0) continue;      // a step counts if it overlaps [a, b)
        if (first < 0) first = i;
        last = i; cnt++;
        const x = xs[base + i];
        if (!isMissing(x)) worst = worst === null ? x : (r.op[0] === "<" ? Math.max(worst, x) : Math.min(worst, x));
      }
      if (cnt) res.push({ rule: ruleKey(r), variable: r.variable, op: r.op, limit: r.limit, from: iso(at(first)),
        to: iso(at(last) + step), minutes: cnt * (step / MIN), worst: worst === null ? null : Math.round(worst * 100) / 100 });
    });
    return res.sort((x, y) => (x.from < y.from ? -1 : x.from > y.from ? 1 : 0));
  }

  /* Technician: can I do `task` starting at planStart (ms), within horizonH hours? */
  function assess(pack, task, planStart, opts = {}) {
    const { horizonH = 24, caution = 0.10 } = opts;
    const T = timeline(pack), step = T.step;
    const hours = Math.max(opts.planHours || task.min_hours, task.min_hours);
    const need = stepsFor(task.min_hours, pack.step_min);
    // The plan covers EVERY step it touches: the step that contains planStart (06:05 -> the 06:00 step) up to the
    // step that contains its last minute. Same criterion as core/engine.py.
    const a = Math.max(0, Math.floor((planStart - T.t0) / step)), b = Math.min(T.n, T.index(planStart + horizonH * 3600000));
    const len = b - a, offset = Math.max(0, planStart - T.at(a));
    const planNeed = Math.ceil((offset + Math.round(hours * 3600000)) / step);
    const base = { task: task.id, plan_start: iso(planStart) };
    if (len < planNeed) return { ...base, status: "NO_DATA" };
    const at = (i) => T.at(a + i);
    // A variable that is null / absent anywhere in the plan: no verdict, say which variable and when.
    const missing = missingInPlan(pack, task, a, planNeed, at, step);
    if (missing.length) return { ...base, status: "NO_DATA", reason: "sin dato: " + missing.map((x) => `${x.variable} ${x.from.slice(11, 16)} UTC`).join("; "), missing };
    const M = margins(pack, task, a, b), ok = stepOk(M, len), feas = feasibleStarts(ok, need), mins = minAcross(M, len);
    const wins = windows(ok, at, need, step);
    const planEnd = planStart + hours * 3600000;
    let planOk = true; for (let i = 0; i < planNeed; i++) if (!ok[i]) { planOk = false; break; }
    const res = { ...base, plan_end: iso(planEnd), required_h: task.min_hours, horizon_h: horizonH,
      windows: wins.map(([x, y]) => [iso(x), iso(y)]), hazards_in_plan: hazards(pack, task, M, a, at, step, planStart, planEnd) };

    let bestI = -1, bestM = -1;
    for (let i = 0; i < len; i++) if (feas[i]) {
      let w = Infinity; for (let j = i; j < i + need; j++) w = Math.min(w, mins[j]);
      if (w > bestM + 1e-12) { bestI = i; bestM = w; }
    }
    if (bestI >= 0) res.safest = { start: iso(at(bestI)), end: iso(at(bestI) + task.min_hours * 3600000), margin: Math.round(bestM * 1000) / 1000 };

    if (planOk) {
      const w = wins.find(([x, y]) => x <= planStart && planStart < y);
      let wmin = Infinity; for (let i = 0; i < planNeed; i++) wmin = Math.min(wmin, mins[i]);
      const near = task.rules.filter((r, k) => { let v = Infinity; for (let i = 0; i < planNeed; i++) v = Math.min(v, M[k][i]); return v < caution; }).map(ruleKey);
      return Object.assign(res, { status: "GO", window: w ? [iso(w[0]), iso(w[1])] : null,
        latest_start: w ? iso(w[1] - hours * 3600000) : iso(planStart), caution: near, plan_margin: Math.round(wmin * 1000) / 1000 });
    }
    for (let i = 1; i < len; i++) if (feas[i]) {
      const w = wins.find(([x, y]) => x <= at(i) && at(i) < y);
      return Object.assign(res, { status: "DELAY", window: [iso(w[0]), iso(w[1])], earliest_start: iso(at(i)),
        latest_start: iso(w[1] - task.min_hours * 3600000) });
    }
    return Object.assign(res, { status: "NO_GO", window: null });
  }

  /* --- time zones without libraries: UTC ms of local midnight --- */
  function tzOffset(ms, tz) {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit",
      day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
    return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - Math.floor(ms / 1000) * 1000;
  }
  function localParts(ms, tz) {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" })
      .formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
    return [+p.year, +p.month, +p.day];
  }
  function localMidnight(y, mo, d, tz) {
    let g = Date.UTC(y, mo - 1, d);
    for (let k = 0; k < 3; k++) g = Date.UTC(y, mo - 1, d) - tzOffset(g, tz);
    return g;
  }

  /* Site manager: per local day and task, the suitable windows starting that day */
  function week(pack, tasks, startMs, days = 7, tz = "Europe/Berlin") {
    const T = timeline(pack), [y, mo, d] = localParts(startMs, tz);
    const out = { days: [], tasks: {} }, starts = [];
    for (let k = 0; k <= days; k++) {
      const s = localMidnight(y, mo, d + k, tz); starts.push(s);
      if (k < days) { const [yy, mm, dd] = localParts(s + 3600000, tz); out.days.push(`${yy}-${String(mm).padStart(2, "0")}-${String(dd).padStart(2, "0")}`); }
    }
    for (const [tid, task] of Object.entries(tasks)) {
      const need = stepsFor(task.min_hours, pack.step_min);
      const M = margins(pack, task, 0, T.n), ok = stepOk(M, T.n), wins = windows(ok, T.at, need, T.step);
      out.tasks[tid] = [];
      for (let k = 0; k < days; k++) {
        const a = starts[k], b = a + 86400000;          // python uses +1 day in UTC terms after tz conversion
        let ws = wins.filter(([x, yv]) => (a <= x && x < b) || (x < a && a < yv && yv - a >= task.min_hours * 3600000));
        ws = ws.map(([x, yv]) => [Math.max(x, a), yv]);
        const hz = hazards(pack, task, M, 0, T.at, T.step, a, b);
        let main = null, mm = -1; for (const h of hz) if (h.minutes > mm) { mm = h.minutes; main = h.variable; }
        out.tasks[tid].push({ status: ws.length ? "OK" : "NONE", windows: ws.map(([x, yv]) => [iso(x), iso(yv)]), main_hazard: main });
      }
    }
    return out;
  }

  /* Live value at a time (for the agent and the "conditions now" card) */
  function valuesAt(pack, ms) {
    const T = timeline(pack), i = Math.min(T.n - 1, Math.max(0, Math.floor((ms - T.t0) / T.step))), o = {};
    for (const [v, xs] of Object.entries(pack.series)) o[v] = xs[i];
    return o;
  }

  return { assess, week, valuesAt, ruleKey, iso, tzOffset, localParts, localMidnight };
});

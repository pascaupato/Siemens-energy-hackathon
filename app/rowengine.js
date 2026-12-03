/* The phone's decisions from the server checker's rows (contract 2.0), with the same functions agent.js, orders.js
 * and index.html used from engine.js: assess, week, valuesAt and the time-zone helpers.
 * The server decides (core/checker.py); this file only reads its can-start rows (app/api.js keeps them, fresh or stored).
 *   rows(jobId)    → ROW {t0, step_min, starts:"0101…", need_steps, min_hours, data_until} or null
 *   reasons(jobId) → {t0, step_min, fail:"..0.1?", conditions:[{variable, op, limit}]} or null (server reason cache;
 *                    fail[i] = index of the first failing condition at step i, "." all hold, "?" no data)
 *   weather(ms)    → {variable: value} at that time, or {} (only used for wording, never for a verdict)
 * engine.js is no longer used by the app (see docs/FRONTEND.md); it stays for the parity tests.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.RowEngine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const MIN = 60000, H = 3600000;
  const iso = (ms) => new Date(ms).toISOString().replace(".000Z", "+00:00");
  const ruleKey = (r) => `${r.variable} ${r.op} ${String(Number(r.limit))}`;
  const ms = (x) => (typeof x === "number" ? (x < 1e11 ? x * 1000 : x) : Date.parse(x));

  /* --- time zones without libraries (same as engine.js) --- */
  function tzOffset(t, tz) {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit",
      day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(new Date(t)).map((x) => [x.type, x.value]));
    return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - Math.floor(t / 1000) * 1000;
  }
  function localParts(t, tz) {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" })
      .formatToParts(new Date(t)).map((x) => [x.type, x.value]));
    return [+p.year, +p.month, +p.day];
  }
  function localMidnight(y, mo, d, tz) {
    let g = Date.UTC(y, mo - 1, d);
    for (let k = 0; k < 3; k++) g = Date.UTC(y, mo - 1, d) - tzOffset(g, tz);
    return g;
  }

  /* working hours [start, end) in hours: the pack's (build_pack.py, from config/logic.json; the server's /api/reasons
     sends the same as working_hours). No hours = no limit, never a constant. */
  function workday(pack) { return (pack && pack.settings && pack.settings.workday) || [0, 24]; }
  function make(src) {
    const rows = src.rows, reasons = src.reasons || (() => null), weather = src.weather || (() => ({}));

    function grid(row) {
      const t0 = ms(row.t0), step = (row.step_min || 10) * MIN, s = row.starts;
      const nd = row.data_until == null ? s.length : Math.max(0, Math.min(s.length, Math.ceil((ms(row.data_until) - t0) / step)));
      return { t0, step, s, nd, need: row.need_steps, at: (i) => t0 + i * step, col: (t) => Math.ceil((t - t0) / step) };
    }
    /* OK windows from start runs: starts i..j-1 ⇒ every condition holds on [i, j-1+need) */
    function okWindows(g, lo, hi) {
      const out = [];
      let i = Math.max(0, lo);
      while (i < Math.min(hi, g.s.length)) {
        if (g.s[i] !== "1") { i++; continue; }
        let j = i; while (j < g.s.length && g.s[j] === "1") j++;
        out.push([g.at(i), g.at(j - 1 + g.need)]);
        i = j;
      }
      return out;
    }
    /* hazards between a and b from the server's reason cache (same shape as engine.js hazards_in_plan) */
    function hazards(task, a, b) {
      const R = reasons(task.id);
      if (!R || !R.fail) return [];
      const t0 = ms(R.t0), step = (R.step_min || 10) * MIN, conds = R.conditions || task.rules, by = {};
      for (let i = Math.max(0, Math.floor((a - t0) / step)); i < R.fail.length && t0 + i * step < b; i++) {
        const c = R.fail[i]; if (c === "." || c === "?") continue;
        const r = c === "w" ? { variable: "work_hours", op: ">=", limit: 1 } : conds[parseInt(c, 36)]; if (!r) continue;   // "0"-"9", "a"-"z"
        const k = ruleKey(r), w = weather(t0 + i * step)[r.variable];
        const h = by[k] || (by[k] = { rule: k, variable: r.variable, op: r.op, limit: r.limit, from: iso(t0 + i * step), to: null, minutes: 0, worst: null });
        h.to = iso(t0 + (i + 1) * step); h.minutes += step / MIN;
        if (w != null) h.worst = h.worst == null ? w : (r.op[0] === "<" ? Math.max(h.worst, w) : Math.min(h.worst, w));
      }
      return Object.values(by).sort((x, y) => Date.parse(x.from) - Date.parse(y.from));
    }

    /* NO_DATA: which variables have no forecast in [a, b) (server vars, "?" = no forecast for that step) */
    function missing(task, a, b) {
      const R = reasons(task.id);
      if (!R || !R.vars) return [];
      const t0 = ms(R.t0), step = (R.step_min || 10) * MIN, out = [];
      for (const [v, bits] of Object.entries(R.vars)) {
        if (v === "work_hours") continue;
        let first = -1, last = -1, n = 0;
        for (let i = Math.max(0, Math.floor((a - t0) / step)); i < bits.length && t0 + i * step < b; i++) if (bits[i] === "?") { if (first < 0) first = i; last = i; n++; }
        if (n) out.push({ variable: v, from: iso(t0 + first * step), to: iso(t0 + (last + 1) * step), minutes: n * step / MIN });
      }
      return out;
    }
    /* Same result shape as engine.js assess; the status is the server checker's (Api.verdict). */
    function assess(pack, task, planStart, opts = {}) {
      const { horizonH = 24 } = opts;
      const base = { task: task.id, plan_start: iso(planStart) };
      const row = rows(task.id);
      const nodata = () => { const hrs = Math.max(opts.planHours || task.min_hours, task.min_hours), m = missing(task, planStart, planStart + hrs * H); return m.length ? { ...base, status: "NO_DATA", missing: m } : { ...base, status: "NO_DATA" }; };
      if (!row) return nodata();
      const g = grid(row), hours = Math.max(opts.planHours || task.min_hours, task.min_hours);
      const c = Math.max(0, g.col(planStart)), planNeed = Math.ceil(Math.round(hours * 3600000) / g.step), H6 = Math.round(horizonH * 6);   // ceil: same rule as steps_for
      if (c + Math.max(planNeed, g.need) > g.nd || c + planNeed > c + H6) return nodata();
      const planEnd = planStart + hours * H, end = g.at(Math.min(c + H6, g.nd));
      const wins = okWindows(g, c - g.s.length, c + H6 - g.need + 1).map(([x, y]) => [Math.max(x, planStart), Math.min(y, end)]).filter(([x, y]) => y - x >= task.min_hours * H);
      const res = { ...base, plan_end: iso(planEnd), required_h: task.min_hours, horizon_h: horizonH,
        windows: wins.map(([x, y]) => [iso(x), iso(y)]), hazards_in_plan: hazards(task, planStart, planEnd), source: "server" };
      const inWin = (t) => wins.find(([x, y]) => x <= t && t < y);
      const w0 = inWin(planStart);
      if (g.s[c] === "1" && w0 && w0[1] >= planEnd) {
        return Object.assign(res, { status: "GO", window: [iso(w0[0]), iso(w0[1])], latest_start: iso(w0[1] - hours * H), caution: [] });
      }
      for (let k = c + 1; k <= c + H6 - g.need && k < g.nd; k++) if (g.s[k] === "1") {
        const w = inWin(g.at(k)) || [g.at(k), g.at(k + g.need)];
        return Object.assign(res, { status: "DELAY", window: [iso(w[0]), iso(w[1])], earliest_start: iso(g.at(k)), latest_start: iso(w[1] - task.min_hours * H) });
      }
      return Object.assign(res, { status: "NO_GO", window: null });
    }

    /* Site manager: per local day and task, the windows starting that day (same shape as engine.js week) */
    function week(pack, tasks, startMs, days = 7, tz = "Europe/Berlin") {
      const [y, mo, d] = localParts(startMs, tz), out = { days: [], tasks: {} }, starts = [];
      for (let k = 0; k <= days; k++) {
        const s = localMidnight(y, mo, d + k, tz); starts.push(s);
        if (k < days) { const [yy, mm, dd] = localParts(s + H, tz); out.days.push(`${yy}-${String(mm).padStart(2, "0")}-${String(dd).padStart(2, "0")}`); }
      }
      for (const [tid, task] of Object.entries(tasks)) {
        const row = rows(tid), g = row && grid(row), wins = g ? okWindows(g, 0, g.nd) : [];
        out.tasks[tid] = [];
        for (let k = 0; k < days; k++) {
          const a = starts[k], b = a + 86400000;
          const ws = wins.filter(([x, yv]) => (a <= x && x < b) || (x < a && a < yv && yv - a >= task.min_hours * H)).map(([x, yv]) => [Math.max(x, a), yv]);
          let main = null, mm = -1; for (const h of hazards(task, a, b)) if (h.minutes > mm) { mm = h.minutes; main = h.variable; }
          out.tasks[tid].push({ status: ws.length ? "OK" : g && a < g.at(g.nd) ? "NONE" : "NO_DATA", windows: ws.map(([x, yv]) => [iso(x), iso(yv)]), main_hazard: main });
        }
      }
      return out;
    }

    const valuesAt = (pack, t) => weather(t) || {};
    return { assess, week, valuesAt, ruleKey, iso, tzOffset, localParts, localMidnight, workday, server: true };
  }

  return { make, tzOffset, localParts, localMidnight, iso, ruleKey, workday };
});

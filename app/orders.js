/* Manager planning: maintenance work orders (CSV export from SAP PM / IBM Maximo) checked against the forecast.
 * Per order: verdict at the planned time (engine), the best slot this week inside working hours, assignment to a
 * technician, live field status, and a CSV back for the ERP. The engine decides; this file only plans around it. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./engine.js"));
  else root.Orders = factory(root.Engine);
})(typeof self !== "undefined" ? self : this, function (E) {
  "use strict";
  const H = 3600000, MIN = 60000;

  function parseCSV(text) {
    const lines = text.split(/\r?\n/).filter((l) => l.trim() && !l.trim().startsWith("#"));
    const split = (l) => { const out = []; let cur = "", q = false;
      for (const ch of l) { if (ch === '"') q = !q; else if ((ch === "," || ch === ";") && !q) { out.push(cur.trim()); cur = ""; } else cur += ch; }
      out.push(cur.trim()); return out; };
    const head = split(lines[0]).map((h) => h.toLowerCase());
    return lines.slice(1).map((l) => Object.fromEntries(split(l).map((v, i) => [head[i], v])));
  }
  // "2025-06-04 08:30" (local site time) → UTC ms
  function localToMs(s, tz) {
    const m = String(s).match(/(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2})/);
    if (!m) return NaN;
    return E.localMidnight(+m[1], +m[2], +m[3], tz) + (+m[4]) * H + (+m[5]) * MIN;
  }
  const TASK_ALIASES = { inspection: "inspection", insp: "inspection", blade_delamination: "blade_delamination", blade_repair: "blade_delamination",
    blade_replacement: "blade_replacement", blade_swap: "blade_replacement", crane: "crane", major_corrective: "major_corrective",
    corrective: "major_corrective", site_access: "site_access", access: "site_access" };

  function load(text, pack) {
    const tz = pack.site.tz;
    return parseCSV(text).map((r) => {
      const task = TASK_ALIASES[(r.task || "").toLowerCase()] || null;
      return { id: r.order_id || r.wonum || r.order || "?", location: r.functional_location || r.location || "", task,
        description: r.description || "", hours: parseFloat(r.duration_h || r.duration || "0") || (task ? pack.tasks[task].min_hours : 0),
        planned: localToMs(r.planned_start || r.start || "", tz), technician: r.technician || r.crew || "", priority: r.priority || "",
        field: null, assigned: false, proposedAccepted: false };
    });
  }

  // first start ≥ from where the whole job fits inside one engine window AND inside working hours
  function bestSlot(pack, task, from, hours, days = 7) {
    const tz = pack.site.tz, [w0, w1] = pack.settings.workday, need = hours * H;
    const r = E.assess(pack, task, from, { planHours: hours, horizonH: 24 * days });
    if (!r.windows) return null;
    for (const [a, b] of r.windows.map(([x, y]) => [Date.parse(x), Date.parse(y)])) {
      let s = Math.max(a, from);
      for (let guard = 0; guard < days + 1 && s + need <= b; guard++) {
        const [y, m, d] = E.localParts(s, tz), mid = E.localMidnight(y, m, d, tz);
        const dayStart = mid + w0 * H, dayEnd = mid + w1 * H;
        const st = Math.ceil(Math.max(s, dayStart) / (10 * MIN)) * 10 * MIN;
        if (st + need <= Math.min(b, dayEnd)) return { start: st, end: st + need };
        s = E.localMidnight(y, m, d + 1, tz) + w0 * H;           // try next working day inside the same window
      }
    }
    return null;
  }

  // earliest start ≥ from: GO for the whole job (engine windows), inside one working day, not overlapping `busy`
  function findSlot(pack, task, from, hours, busy = [], days = 7) {
    const tz = pack.site.tz, [w0, w1] = pack.settings.workday, need = hours * H, step = 10 * MIN;
    const r = E.assess(pack, task, from, { planHours: hours, horizonH: 24 * days });
    for (const [a, b] of (r.windows || []).map(([x, y]) => [Date.parse(x), Date.parse(y)])) {
      for (let st = Math.ceil(Math.max(a, from) / step) * step; st + need <= b; st += step) {
        const [y, m, d] = E.localParts(st, tz), mid = E.localMidnight(y, m, d, tz);
        if (st < mid + w0 * H) { st = mid + w0 * H - step; continue; }
        if (st + need > mid + w1 * H) { st = E.localMidnight(y, m, d + 1, tz) + w0 * H - step; continue; }
        const clash = busy.find(([x, z]) => st < z && x < st + need);
        if (clash) { st = Math.ceil(clash[1] / step) * step - step; continue; }
        return { start: st, end: st + need };
      }
    }
    return null;
  }

  // crew plan: highest priority first; each order goes to a certified worker at the earliest safe, free slot
  function scheduleCrew(pack, orders, crew, now, days = 7) {
    const busy = Object.fromEntries(crew.map((w) => [w.id, []])), plan = [], unplaced = [];
    const byName = (n) => crew.find((w) => w.name.toLowerCase() === String(n || "").toLowerCase());
    const sorted = orders.map((o, i) => ({ o, i })).filter((x) => x.o.task && pack.tasks[x.o.task])
      .sort((a, b) => (+a.o.priority || 9) - (+b.o.priority || 9) || a.o.planned - b.o.planned);
    for (const { o } of sorted) {
      const task = pack.tasks[o.task], hours = Math.max(o.hours, task.min_hours), from = Math.max(now, o.planned || now);
      const certified = crew.filter((w) => w.skills.includes(o.task)), asked = byName(o.technician);
      const note = asked && !asked.skills.includes(o.task) ? { code: "not_certified", who: asked.name } : null;
      if (!certified.length) { unplaced.push({ order: o, reason: { code: "nobody_certified" } }); continue; }
      let best = null;
      for (const w of certified) {
        const s = findSlot(pack, task, from, hours, busy[w.id], days);
        if (s && (!best || s.start < best.slot.start || (s.start === best.slot.start && asked && w.id === asked.id))) best = { w, slot: s };
      }
      if (!best) {
        const weatherOnly = findSlot(pack, task, from, hours, [], days);
        const hz = (E.assess(pack, task, from, { planHours: hours, horizonH: 24 }).hazards_in_plan || [])[0] || null;
        unplaced.push({ order: o, reason: weatherOnly ? { code: "crew_busy" } : { code: "no_weather_window", hazard: hz } });
        continue;
      }
      busy[best.w.id].push([best.slot.start, best.slot.end]);
      plan.push({ order: o, worker: best.w, start: best.slot.start, end: best.slot.end, moved: best.slot.start !== o.planned,
        reassigned: asked && asked.id !== best.w.id ? (note || { code: "busy_or_later", who: asked.name }) : null });
    }
    return { plan, unplaced };
  }

  // Plan A / Plan B for one technician: each day, Plan A if the weather allows the whole job inside working hours;
  // if not, Plan B; if neither, no outdoor job. The engine decides every slot (findSlot = same windows as Check);
  // this only picks which job goes first. Both plans are checked every day, so the backup is known even on an A day.
  // `why` = the first limit broken in working hours that day (+ how many more).
  function planAB(pack, taskA, taskB, now, days = 5) {
    const tz = pack.site.tz, [w0, w1] = pack.settings.workday, step = 10 * MIN;
    const dataEnd = Date.parse(pack.t0) + (pack.n || (pack.series.wind_speed || []).length) * pack.step_min * MIN;
    const [y, m, d] = E.localParts(now, tz), out = [];
    const tryTask = (id, a, b) => {
      const task = pack.tasks[id]; if (!task) return { ok: false, why: { code: "unknown" } };
      const need = task.min_hours * H;
      if (a >= dataEnd) return { ok: false, why: { code: "no_data" } };
      if (a + need > b) return { ok: false, why: { code: "too_late" } };
      const s = findSlot(pack, task, a, task.min_hours, [], 1);
      if (s && s.end <= b) return { ok: true, start: s.start, end: s.end };
      const r = E.assess(pack, task, a, { planHours: (b - a) / H, horizonH: 24 });
      if (r.status === "NO_DATA") return { ok: false, why: { code: "no_data" } };
      const hs = (r.hazards_in_plan || []).filter((h) => h.variable !== "work_hours"), hz = hs[0];   // earliest breach: what stops a job started that morning
      return { ok: false, why: hz ? (hz.worst === null ? { code: "no_data" } : { code: "hazard", hazard: hz, more: hs.length - 1 }) : { code: "short", hours: task.min_hours } };
    };
    for (let k = 0; k < days; k++) {
      const mid = E.localMidnight(y, m, d + k, tz), b = mid + w1 * H;
      const a = Math.ceil(Math.max(now, mid + w0 * H) / step) * step;
      const A = tryTask(taskA, a, b), B = taskB && taskB !== taskA ? tryTask(taskB, a, b) : null;
      const P = A.ok ? A : B && B.ok ? B : null, pick = A.ok ? "A" : P ? "B" : null;
      out.push({ day: mid, pick, task: pick === "A" ? taskA : pick === "B" ? taskB : null, start: P ? P.start : null, end: P ? P.end : null, A, B });
    }
    return out;
  }

  // Default plans for a person from the thresholds alone: B = the job the weather allows most often (highest gust limit,
  // then shortest), A = the most demanding of the others (lowest gust limit, then longest). Ana: major repair / inspection.
  function defaultAB(pack, skills) {
    const lim = (id) => { const r = (pack.tasks[id].rules || []).find((x) => x.variable === "wind_gust") || (pack.tasks[id].rules || []).find((x) => x.variable === "wind_speed"); return r ? +r.limit : 0; };
    const sk = Object.keys(pack.tasks).filter((k) => (skills || []).includes(k));
    if (!sk.length) return { a: null, b: null };
    const b = sk.slice().sort((x, y) => lim(y) - lim(x) || pack.tasks[x].min_hours - pack.tasks[y].min_hours)[0];
    const rest = sk.filter((k) => k !== b);
    if (!rest.length) return { a: b, b: null };
    const a = rest.sort((x, y) => lim(x) - lim(y) || pack.tasks[y].min_hours - pack.tasks[x].min_hours)[0];
    return { a, b };
  }

  // the whole crew: one row per person, their own A/B (cfg[id] if valid for their certifications, else the default)
  function planTeam(pack, crew, cfg, now, days = 5) {
    return crew.map((w) => {
      const c = (cfg || {})[w.id], ok = (id) => id && pack.tasks[id] && w.skills.includes(id);
      const ab = c && ok(c.a) && (!c.b || ok(c.b)) && c.a !== c.b ? { a: c.a, b: c.b || null } : defaultAB(pack, w.skills);
      return { worker: w, a: ab.a, b: ab.b, days: ab.a ? planAB(pack, ab.a, ab.b, now, days) : [] };
    });
  }

  function evaluate(pack, o, now) {
    if (!o.task || !pack.tasks[o.task] || !isFinite(o.planned)) return { status: "INVALID" };
    const task = pack.tasks[o.task], hours = Math.max(o.hours, task.min_hours);
    const start = Math.max(o.planned, now);
    const r = E.assess(pack, task, start, { planHours: hours, horizonH: 24 });
    const res = { status: r.status, result: r, hours };
    if (o.planned < now - 10 * MIN) res.past = true;
    if (r.status !== "GO") res.slot = bestSlot(pack, task, Math.max(now, Math.floor(o.planned / (10 * MIN)) * 10 * MIN), hours, 7);
    if (r.status === "NO_DATA") res.missing = r.missing;
    res.reason = (r.hazards_in_plan || [])[0] || null;
    return res;
  }

  // own words (orders.js cannot depend on agent.js): the reason column in the interface language
  const ND = { en: "no data: {v} {t} UTC", es: "sin dato: {v} {t} UTC", de: "keine Daten: {v} {t} UTC" };
  const VN = { en: { wind_speed: "wind speed", wind_gust: "wind gusts", lightning: "lightning risk", precipitation: "rain", blade_ice: "blade ice" },
    es: { wind_speed: "viento", wind_gust: "rachas", lightning: "riesgo de rayos", precipitation: "lluvia", blade_ice: "hielo en pala" },
    de: { wind_speed: "Wind", wind_gust: "Böen", lightning: "Blitzrisiko", precipitation: "Regen", blade_ice: "Blatteis" } };
  function noDataReason(missing, lang) {
    const l = ND[lang] ? lang : "en";
    return (missing || []).filter((x) => x && x.variable)
      .map((x) => ND[l].replace("{v}", VN[l][x.variable] || String(x.variable).replace(/_/g, " ")).replace("{t}", String(x.from).slice(11, 16))).join("; ");
  }
  function toCSV(orders, evals, pack, fmt, lang = "en") {
    const head = ["order_id", "functional_location", "task", "planned_start", "verdict", "reason", "proposed_start", "technician", "field_status", "updated"];
    const rows = orders.map((o, i) => {
      const e = evals[i] || {}, rs = e.status === "NO_DATA" ? noDataReason(e.missing, lang) : e.reason && e.reason.worst != null ? `${e.reason.variable} ${e.reason.op} ${e.reason.limit} (worst ${e.reason.worst}) from ${fmt(Date.parse(e.reason.from))}` : e.reason ? `${e.reason.variable} ${e.reason.op} ${e.reason.limit} from ${fmt(Date.parse(e.reason.from))}` : "";
      return [o.id, o.location, o.task, fmt(o.planned), e.status, rs, e.slot ? fmt(e.slot.start) : "", o.technician, o.field ? o.field.state : (o.assigned ? "assigned" : "open"), o.field ? fmt(o.field.at) : ""]
        .map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",");
    });
    return head.join(",") + "\n" + rows.join("\n") + "\n";
  }

  return { parseCSV, load, evaluate, bestSlot, findSlot, scheduleCrew, planAB, defaultAB, planTeam, toCSV, localToMs, noDataReason };
});

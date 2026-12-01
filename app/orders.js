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

  function evaluate(pack, o, now) {
    if (!o.task || !pack.tasks[o.task] || !isFinite(o.planned)) return { status: "INVALID" };
    const task = pack.tasks[o.task], hours = Math.max(o.hours, task.min_hours);
    const start = Math.max(o.planned, now);
    const r = E.assess(pack, task, start, { planHours: hours, horizonH: 24 });
    const res = { status: r.status, result: r, hours };
    if (o.planned < now - 10 * MIN) res.past = true;
    if (r.status !== "GO") res.slot = bestSlot(pack, task, Math.max(now, Math.floor(o.planned / (10 * MIN)) * 10 * MIN), hours, 7);
    res.reason = (r.hazards_in_plan || [])[0] || null;
    return res;
  }

  function toCSV(orders, evals, pack, fmt) {
    const head = ["order_id", "functional_location", "task", "planned_start", "verdict", "reason", "proposed_start", "technician", "field_status", "updated"];
    const rows = orders.map((o, i) => {
      const e = evals[i] || {}, rs = e.reason ? `${e.reason.variable} ${e.reason.op} ${e.reason.limit} (worst ${e.reason.worst}) from ${fmt(Date.parse(e.reason.from))}` : "";
      return [o.id, o.location, o.task, fmt(o.planned), e.status, rs, e.slot ? fmt(e.slot.start) : "", o.technician, o.field ? o.field.state : (o.assigned ? "assigned" : "open"), o.field ? fmt(o.field.at) : ""]
        .map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",");
    });
    return head.join(",") + "\n" + rows.join("\n") + "\n";
  }

  return { parseCSV, load, evaluate, bestSlot, toCSV, localToMs };
});

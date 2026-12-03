/* Margin and time-at-risk texts (English, 24 h UTC) from an Engine.assess() result. Pure: no DOM, no clock, no I/O.
   Not wired into any screen yet — see tests/test_margin_text.js for the expected output.

   The engine only stores ONE relative number (plan_margin for GO, safest.margin otherwise), without saying which
   variable it belongs to. To name the variable and show the real value, pass the same pack/task used for assess():
     MarginText.lines(result, { pack, task })  →  ["Margin to the limit: gusts 11.2 of 12 m/s (7 % under)", "Time at risk: 40 min"]
   Without pack/task the lines still work, with the percentage only. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.MarginText = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const MIN = 60000;
  const NAME = { wind_speed: "wind", wind_gust: "gusts", lightning: "lightning", precipitation: "rain", blade_ice: "blade ice",
    temperature: "temperature", humidity: "humidity", work_hours: "working hours" };
  const name = (v) => NAME[v] || v;
  const num = (x) => String(Math.round(x * 10) / 10);
  const hm = (isoStr) => String(isoStr).slice(11, 16);                 // engine ISO strings are already UTC
  const unit = (pack, v) => (pack && pack.units && pack.units[v] ? " " + pack.units[v] : "");

  function duration(min) {
    const h = Math.floor(min / 60), m = Math.round(min % 60);
    return h ? (m ? `${h} h ${m} min` : `${h} h`) : `${m} min`;
  }

  /* Tightest weather rule inside [startIso, endIso): same arithmetic as the engine's margins(), so the number matches. */
  function tightest(pack, task, startIso, endIso) {
    const t0 = Date.parse(pack.t0), step = (pack.step_min || 10) * MIN, a = Date.parse(startIso), b = Date.parse(endIso);
    let best = null;
    for (let i = Math.ceil((a - t0) / step); t0 + i * step < b && i < pack.n; i++) {
      for (const r of task.rules) {
        if (r.variable === "work_hours") continue;                       // not weather
        const x = (pack.series[r.variable] || [])[i];
        if (x === null || x === undefined || Number.isNaN(x)) continue;
        const upper = r.op[0] === "<", scale = Math.max(Math.abs(r.limit), 1);
        let m = (upper ? r.limit - x : x - r.limit) / scale;
        if (r.limit === 0 && x === 0) m = 1;                              // engine: "0 with limit 0" is fully safe
        if (!best || m < best.m) best = { m, x, rule: r, upper };
      }
    }
    return best;
  }

  function marginLine(result, ctx) {
    const worstHz = (result.hazards_in_plan || []).filter((h) => h.variable !== "work_hours" && h.worst !== null)
      .sort((p, q) => q.minutes - p.minutes)[0];
    const win = result.status === "GO" ? [result.plan_start, result.plan_end] : result.safest ? [result.safest.start, result.safest.end] : null;
    const margin = result.status === "GO" ? result.plan_margin : result.safest ? result.safest.margin : undefined;
    const where = result.status !== "GO" && win ? ` in the safest window ${hm(win[0])}–${hm(win[1])} UTC` : "";

    if (margin === undefined) {                                           // no safe window at all: nothing to measure a margin on
      if (!worstHz) return "Margin to the limit: none";
      return `Margin to the limit: none (${name(worstHz.variable)} ${num(worstHz.worst)} vs limit ${num(worstHz.limit)}${unit(ctx.pack, worstHz.variable)})`;
    }
    const pct = Math.round(margin * 100);
    const t = ctx.pack && ctx.task && win ? tightest(ctx.pack, ctx.task, win[0], win[1]) : null;
    if (!t) return `Margin to the limit: ${pct} % under the tightest limit${where}`;
    const u = unit(ctx.pack, t.rule.variable), v = name(t.rule.variable);
    if (t.rule.limit === 0) return `Margin to the limit: ${v} ${num(t.x)}${u} (limit 0)${where}`;
    return t.upper
      ? `Margin to the limit: ${v} ${num(t.x)} of ${num(t.rule.limit)}${u} (${Math.round(t.m * 100)} % under)${where}`
      : `Margin to the limit: ${v} ${num(t.x)}${u}, minimum ${num(t.rule.limit)} (${Math.round(t.m * 100)} % above)${where}`;
  }

  /* Time at risk = the longest single weather hazard in the planned window (hazards overlap, so they are not summed). */
  function riskLine(result) {
    const hz = (result.hazards_in_plan || []).filter((h) => h.variable !== "work_hours");
    if (!hz.length) return "Time at risk: none";
    const top = hz.reduce((p, q) => (q.minutes > p.minutes ? q : p));
    return `Time at risk: ${duration(top.minutes)}` + (hz.length > 1 ? ` (${name(top.variable)}; ${hz.length} limits exceeded)` : "");
  }

  function lines(result, ctx) {
    if (!result || result.status === "NO_DATA") return [];
    ctx = ctx || {};
    return [marginLine(result, ctx), riskLine(result)];
  }

  return { lines, duration };
});

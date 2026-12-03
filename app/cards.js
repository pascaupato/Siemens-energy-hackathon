/* Standard report cards (tito, 3 Dec): weather values, GO / NO-GO and why are ALWAYS shown with the same widget, the
   same tables and the same formats — whoever answered (server model, on-device rules, no signal).

   - Cards.job(pack, taskId, startMs, {now, horizonH}) → [verdict, window, options?] built from the phone's own data,
     the SAME shapes the server builds in ai/cards.py (tests/test_cards_parity.py compares them on the 12 packs).
   - Cards.weather(pack, fromMs, {variables, step, hours}) → a weather card (time × variable).
   - Cards.html(cards, lang) → the one renderer for every card, in chat and in Details.

   Card shapes and the time format ("YYYY-MM-DDTHH:MMZ") are documented in ai/cards.py. Fixed formats: times
   "Thu 16 Mar 08:00 UTC", numbers with fixed decimals per variable, the unit always shown, verdict colours as the app. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./engine.js"), require("./details.js"));
  else root.Cards = factory(root.Engine, root.Details);
})(typeof self !== "undefined" ? self : this, function (Engine, Details) {
  "use strict";
  const MIN = 60000, H = 60 * MIN, STEP = 10 * MIN;
  const iso = (ms) => new Date(ms).toISOString().slice(0, 16) + "Z";
  const ms = (s) => Date.parse(s.length === 17 ? s.replace("Z", ":00Z") : s);
  const r2 = (x) => (x === null || x === undefined || Number.isNaN(x) ? null : Math.round(x * 100) / 100);
  const needSteps = (hours) => Math.ceil(hours * 6 - 1e-9);                       // = core.logic_engine.steps_for
  const WEATHER = ["wind_speed", "wind_gust", "precipitation", "lightning", "temperature", "humidity", "blade_ice"];
  const DEC = { wind_speed: 1, wind_gust: 1, precipitation: 1, lightning: 0, temperature: 1, humidity: 0, blade_ice: 2 };

  /* ------------------------------------------------------------------ builders (local data) */
  const dataEnd = (pack) => Date.parse(pack.t0) + (pack.series.wind_speed || []).length * STEP;   // = tools.available()
  function job(pack, taskId, startMs, o) {
    const opts = o || {}, task = pack.tasks[taskId], n = needSteps(task.min_hours), hours = n / 6;
    const start = Math.floor(startMs / STEP) * STEP, end = start + n * STEP, horizonH = opts.horizonH || 24;
    const now = Math.ceil((opts.now === undefined ? start : opts.now) / STEP) * STEP;
    const lo = Math.floor((opts.now === undefined ? start : opts.now) / STEP) * STEP, hi = dataEnd(pack);
    if (start < lo || end > hi)                     // outside the forecast (now .. end of data): no table, no guess
      return [{ type: "verdict", job: taskId, name: task.name, status: "NO_DATA", start: iso(start), end: iso(end),
        latest_start: null, earliest_start: null, reason: null, better: null, blocking: null },
        { type: "no_data", job: taskId, from: iso(start), to: iso(end), available_from: iso(lo), available_to: iso(hi) }];
    const r = Engine.assess(pack, task, start, { planHours: hours, horizonH });
    const st = r.status;
    const v = { type: "verdict", job: taskId, name: task.name, status: st, start: iso(start), end: iso(end),
      latest_start: null, earliest_start: null, reason: null, better: null, blocking: null };
    if (st === "GO") {
      if (r.latest_start) v.latest_start = iso(Date.parse(r.latest_start));
      const b = Details.bestWindow(pack, task, start, hours, r.windows, now);
      if (b) v.better = { start: iso(b.start), end: iso(b.end), margin: Math.round(b.margin * 1000) / 1000, current_margin: Math.round(b.current * 1000) / 1000 };
    } else if (st !== "NO_DATA") {
      const f = Details.firstFailure(pack, task, start, hours, true);   // working hours are never a cause
      if (f) v.reason = { at: iso(f.at), variable: f.variable, op: f.op, limit: f.limit, value: r2(f.value), unit: (pack.units || {})[f.variable] || "" };
    }
    if (st === "DELAY" && r.earliest_start) v.earliest_start = iso(Date.parse(r.earliest_start));
    if (st === "NO_GO") { const bl = Details.blocker(pack, task, start, horizonH); v.blocking = bl ? bl.all.filter((x) => x.variable !== "work_hours").slice(0, 3).map((x) => x.variable) : []; }
    const [wa, wb] = Engine.workday(pack);
    const rows = Details.windowStats(pack, task, start, hours).filter((s) => s.variable !== "work_hours" || s.ok).map((s) => {   // failing hours: no row
      const row = { variable: s.variable, rules: s.rules, unit: (pack.units || {})[s.variable] || "", min: r2(s.min), max: r2(s.max), worst: r2(s.worst), ok: s.ok };
      if (s.variable === "work_hours") row.hours_utc = [wa, wb];
      return row;
    });
    const out = [v, { type: "window", job: taskId, start: iso(start), end: iso(end), rows }];
    if (st === "DELAY") {
      const op = Details.delayOptions(r.windows, hours, now).map((x) => ({ start: iso(x.start), end: iso(x.end), until: iso(x.until) }));
      if (op.length) out.push({ type: "options", job: taskId, options: op });
    }
    return out;
  }

  function weather(pack, fromMs, o) {
    const opts = o || {}, step = opts.step === "10m" || opts.step === "10min" ? 1 : 6, vars = opts.variables || WEATHER;
    const n = Math.round((opts.hours || (step === 1 ? 3 : 24)) * 6), t0 = Date.parse(pack.t0), a = Math.floor(fromMs / STEP) * STEP;
    const lo = Math.floor((opts.now === undefined ? a : opts.now) / STEP) * STEP, hi = dataEnd(pack);
    if (a < lo || a + n * STEP > hi) return { type: "no_data", job: null, from: iso(a), to: iso(a + n * STEP), available_from: iso(lo), available_to: iso(hi) };
    const rows = [];
    for (let k = 0; k < n; k += step) {
      const i = Math.round((a + k * STEP - t0) / STEP);
      rows.push({ time: iso(a + k * STEP), values: vars.map((v) => r2((pack.series[v] || [])[i])) });
    }
    return { type: "weather", site: String(pack.site.name).toLowerCase(), step_min: 10 * step, variables: vars.map((v) => ({ variable: v, unit: (pack.units || {})[v] || "" })), rows };
  }

  /* ------------------------------------------------------------------ renderer */
  const W = {
    en: { st: { GO: "GO", DELAY: "DELAY", NO_GO: "NO-GO", NO_DATA: "NO DATA" },
      v: { wind_speed: "wind", wind_gust: "gusts", lightning: "lightning risk", precipitation: "rain", blade_ice: "blade ice", temperature: "temperature", humidity: "humidity", work_hours: "working hours" },
      win: "Window", latest: "Latest start", earliest: "Earliest start", why: "Why", at: "at", better: "Better window", betterWhy: "closest limit {p} % away instead of {q} %",
      block: "No window in the horizon. Blocking", cond: "Condition", lim: "Limit", worst: "Worst", range: "Range", other: "Other windows", until: "until", time: "Time", limits: "Limits", minH: "needs {h} h in a row", noData: "no data", noFc: "No forecast for this time. Never guessed. Forecast available", req: "Asked", next: "Next safe window", startBy: "start by" },
    es: { st: { GO: "GO", DELAY: "ESPERAR", NO_GO: "NO-GO", NO_DATA: "SIN DATOS" },
      v: { wind_speed: "viento", wind_gust: "rachas", lightning: "riesgo de rayos", precipitation: "lluvia", blade_ice: "hielo en pala", temperature: "temperatura", humidity: "humedad", work_hours: "horario laboral" },
      win: "Ventana", latest: "Inicio máximo", earliest: "Primer inicio", why: "Por qué", at: "a las", better: "Mejor ventana", betterWhy: "el límite más cercano queda a un {p} % en vez de un {q} %",
      block: "Ninguna ventana en el horizonte. Lo impide", cond: "Condición", lim: "Límite", worst: "Peor", range: "Rango", other: "Otras ventanas", until: "hasta", time: "Hora", limits: "Límites", minH: "necesita {h} h seguidas", noData: "sin datos", noFc: "No hay previsión para ese momento. Nunca se adivina. Previsión disponible", req: "Pedido", next: "Próxima ventana segura", startBy: "empezar antes de las" },
    de: { st: { GO: "GO", DELAY: "WARTEN", NO_GO: "NO-GO", NO_DATA: "KEINE DATEN" },
      v: { wind_speed: "Wind", wind_gust: "Böen", lightning: "Blitzrisiko", precipitation: "Regen", blade_ice: "Blatteis", temperature: "Temperatur", humidity: "Feuchte", work_hours: "Arbeitszeit" },
      win: "Fenster", latest: "Spätester Beginn", earliest: "Frühester Beginn", why: "Warum", at: "um", better: "Besseres Fenster", betterWhy: "nächster Grenzwert {p} % entfernt statt {q} %",
      block: "Kein Fenster im Horizont. Grund", cond: "Bedingung", lim: "Grenze", worst: "Schlechtester", range: "Bereich", other: "Andere Fenster", until: "bis", time: "Zeit", limits: "Grenzwerte", minH: "braucht {h} h am Stück", noData: "keine Daten", noFc: "Keine Vorhersage für diese Zeit. Es wird nie geraten. Vorhersage verfügbar", req: "Angefragt", next: "Nächstes sicheres Fenster", startBy: "Beginn spätestens" },
  };
  const LOC = { en: "en-GB", es: "es-ES", de: "de-DE" };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // text with numbers, units or operators goes through the shared formatter (app/fmt.js) when the page has it
  const T = (s) => (typeof Fmt !== "undefined" ? Fmt.text(s) : esc(s));
  const Tu = (u, space = true) => (typeof Fmt !== "undefined" ? Fmt.unit(u, space) : esc((space ? " " : "") + u));
  const fill = (s, o) => s.replace(/\{(\w+)\}/g, (_, k) => o[k]);

  function fmt(lang) {
    const loc = LOC[lang] || "en-GB", L = W[lang] || W.en;
    const day = (t) => new Intl.DateTimeFormat(loc, { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" }).format(new Date(ms(t))).replace(/\./g, "").replace(",", "");
    const hm = (t) => new Date(ms(t)).toISOString().slice(11, 16);
    const span = (a, b) => `${day(a)} ${hm(a)}–${day(b) === day(a) ? "" : day(b) + " "}${hm(b)} UTC`;
    const when = (t) => `${day(t)} ${hm(t)} UTC`;
    const num = (v, x) => (x === null || x === undefined ? "–" : new Intl.NumberFormat(loc, { minimumFractionDigits: DEC[v] ?? 1, maximumFractionDigits: DEC[v] ?? 1 }).format(x));
    const val = (v, x, u) => (x === null || x === undefined ? "–" : num(v, x) + (u ? " " + u : ""));
    const rule = (v, r, u) => `${r.op} ${num(v, r.limit)}${u ? " " + u : ""}`;
    const name = (c) => (c.name && (c.name[lang] || c.name.en)) || c.job;
    return { L, day, hm, span, when, num, val, rule, name };
  }

  function verdictHtml(c, f, all) {
    const L = f.L, lines = [];
    const opt = c.status === "DELAY" && !c.reason ? ((all || []).find((x) => x.type === "options" && x.job === c.job) || { options: [] }).options[0] : null;
    if (opt) {   // only working hours stop it now: no cause, no "not at …", straight to the next safe window
      const by = new Date(ms(opt.until) - (ms(opt.end) - ms(opt.start))).toISOString();   // the safe window runs start..until
      lines.push(`<div class="cw"><b>${esc(L.next)}: ${T(f.span(opt.start, opt.until))}</b> (${esc(L.startBy)} ${T(f.when(by))})</div>`);
      return `<div class="card cv ${esc(c.status)}"><div class="ch"><b class="cst">${esc(L.st[c.status] || c.status)}</b><span>${esc(f.name(c))}</span></div>${lines.join("")}</div>`;
    }
    lines.push(`<div class="cw">${esc(L.win)}: ${T(f.span(c.start, c.end))}</div>`);
    if (c.latest_start) lines.push(`<div>${esc(L.latest)}: <b>${T(f.when(c.latest_start))}</b></div>`);
    if (c.earliest_start) lines.push(`<div>${esc(L.earliest)}: <b>${T(f.when(c.earliest_start))}</b></div>`);
    if (c.reason) {
      const r = c.reason, x = r.variable === "work_hours" ? `${L.v.work_hours}` : `${L.v[r.variable] || r.variable} ${r.value === null ? L.noData : f.val(r.variable, r.value, r.unit)} (${f.rule(r.variable, r, r.unit)})`;
      lines.push(`<div>${esc(L.why)}: <b>${T(x)}</b> ${esc(L.at)} ${T(f.hm(r.at) + " UTC")}</div>`);
    }
    if (c.better) lines.push(`<div class="cb"><b>${esc(L.better)}: ${T(f.span(c.better.start, c.better.end))}</b><br><span class="small">${T(fill(L.betterWhy, { p: Math.round(c.better.margin * 100), q: Math.max(0, Math.round(c.better.current_margin * 100)) }))}</span><br><button class="chip" data-job="${esc(c.job)}" data-at="${esc(c.better.start)}">${esc(f.span(c.better.start, c.better.end))}</button></div>`);
    if (c.blocking) lines.push(`<div>${esc(L.block)}: <b>${esc(c.blocking.map((v) => L.v[v] || v).join(", ") || "–")}</b></div>`);
    return `<div class="card cv ${esc(c.status)}"><div class="ch"><b class="cst">${esc(L.st[c.status] || c.status)}</b><span>${esc(f.name(c))}</span></div>${lines.join("")}</div>`;
  }

  // a limit cell: one rule per line ("> -10.0 °C" over "< 32.0 °C"), each with its unit, so a two-sided limit reads clearly
  const limCell = (f, r) => [...r.rules].sort((a, b) => (b.op[0] === ">") - (a.op[0] === ">")).map((x) => T(f.rule(r.variable, x, r.unit))).join("<br>");   // lower bound first
  function windowHtml(c, f) {
    const L = f.L;
    const rows = c.rows.map((r) => r.variable === "work_hours"
      ? `<tr class="${r.ok ? "y" : "n"}"><td>${esc(L.v.work_hours)}</td><td class="l">${esc(r.hours_utc.map((h) => String(h).padStart(2, "0")).join("–"))}${Tu("UTC")}</td><td class="w"></td><td class="mk">${r.ok ? "✓" : "✕"}</td></tr>`
      : `<tr class="${r.ok ? "y" : "n"}"><td>${esc(L.v[r.variable] || r.variable)}</td><td class="l">${limCell(f, r)}</td>`
        + `<td class="w">${T(f.val(r.variable, r.worst, r.unit))}${r.min !== null && r.min !== r.max ? `<small class="rg" title="${esc(L.range)}">${esc(f.num(r.variable, r.min) + " – " + f.num(r.variable, r.max))}</small>` : ""}</td><td class="mk">${r.ok ? "✓" : "✕"}</td></tr>`).join("");
    return `<div class="card"><div class="wtw"><table class="wt"><tr><th>${esc(L.cond)}</th><th class="l">${esc(L.lim)}</th><th class="w">${esc(L.worst)}</th><th class="mk" aria-label="ok"></th></tr>${rows}</table></div></div>`;
  }

  function optionsHtml(c, f) {
    return `<div class="card"><b>${esc(f.L.other)}</b><div class="chips">${c.options.map((o) => `<button class="chip" data-job="${esc(c.job)}" data-at="${esc(o.start)}">${esc(f.span(o.start, o.end))}</button>`).join("")}</div></div>`;
  }

  function weatherHtml(c, f) {
    const L = f.L, head = c.variables.map((x) => `<th>${esc(L.v[x.variable] || x.variable)}<small>${Tu(x.unit, false)}</small></th>`).join("");
    const rows = c.rows.map((r) => `<tr><td class="t">${esc(f.day(r.time))} ${T(f.hm(r.time))}</td>${r.values.map((x, i) => `<td>${esc(f.num(c.variables[i].variable, x))}</td>`).join("")}</tr>`).join("");
    return `<div class="card"><div class="vg"><table><tr><th>${esc(L.time)}${Tu("UTC")}</th>${head}</tr>${rows}</table></div></div>`;
  }

  function limitsHtml(c, f) {
    const L = f.L, rows = c.conditions.map((x) => `<tr><td>${esc(L.v[x.variable] || x.variable)}</td><td>${T(f.rule(x.variable, x, x.unit))}</td></tr>`).join("");
    return `<div class="card"><b>${esc(L.limits)} · ${esc(f.name(c))}</b><div class="small">${T(fill(L.minH, { h: c.min_hours }))} · ${esc(L.v.work_hours)} ${esc(c.working_hours_utc.map((h) => String(h).padStart(2, "0")).join("–"))}${Tu("UTC")}</div><table class="wt">${rows}</table></div>`;
  }

  function noDataHtml(c, f) {
    const head = c.job ? "" : `<div class="ch"><b class="cst">${esc(f.L.st.NO_DATA)}</b></div>`;   // a job's verdict card already says it
    return `<div class="card cv NO_DATA">${head}<div>${esc(f.L.req)}: ${T(f.span(c.from, c.to))}</div>`
      + `<div>${esc(f.L.noFc)}: <b>${T(f.span(c.available_from, c.available_to))}</b></div></div>`;
  }

  const R = { no_data: noDataHtml, verdict: verdictHtml, window: windowHtml, options: optionsHtml, weather: weatherHtml, limits: limitsHtml };
  function html(cards, lang) {
    const f = fmt(lang);
    return (cards || []).filter((c) => R[c.type]).map((c) => R[c.type](c, f, cards)).join("");
  }

  return { job, weather, html, iso, ms, WEATHER, DEC };
});

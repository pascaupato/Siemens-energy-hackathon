// node tests/test_details.js — Details view helpers (app/details.js): window slicing, best window, DELAY options, NO-GO blocker.
const assert = require("assert");
const path = require("path");
const D = require(path.join(__dirname, "..", "app", "details.js"));
const Engine = require(path.join(__dirname, "..", "app", "engine.js"));

let ok = 0;
const check = (c, what) => { assert(c, what); ok++; };
const MIN = 60000, H = 60 * MIN, T0 = Date.parse("2025-03-01T00:00:00Z");
const at = (h, m = 0) => T0 + h * H + m * MIN;
const iso = (ms) => new Date(ms).toISOString();

// synthetic pack: 24 h of 10-min steps; gusts limit <= 12, rain < 2
const n = 144, gust = new Array(n).fill(6), rain = new Array(n).fill(0);
for (let i = 48; i < 54; i++) gust[i] = 11.5;       // 08:00–09:00 close to the limit (still OK)
for (let i = 60; i < 66; i++) gust[i] = 13;         // 10:00–11:00 over the limit
gust[70] = null;                                     // 11:40 missing
const work = Array.from({ length: n }, (_, i) => (i >= 36 && i < 108 ? 1 : 0));   // working hours 06–18
const pack = { t0: iso(T0), step_min: 10, n, series: { wind_gust: gust, precipitation: rain, work_hours: work } };
const task = { rules: [{ variable: "wind_gust", op: "<=", limit: 12 }, { variable: "precipitation", op: "<", limit: 2 }, { variable: "work_hours", op: ">", limit: 0.5 }] };

// ---- window slicing: only [start, start + hours), one row per weather variable, never work_hours
let w = D.windowStats(pack, task, at(8), 1);
check(w.length === 3 && w.map((r) => r.variable).join() === "wind_gust,precipitation,work_hours", "one row per condition, working hours last");
check(w[2].ok === true && D.windowStats(pack, task, at(17), 2)[2].ok === false, "17:00–19:00 leaves working hours → that row fails");
const g = w[0];
check(g.min === 11.5 && g.max === 11.5 && g.worst === 11.5 && g.ok === true, "08:00–09:00 only: gusts 11.5 all OK");
check(Math.abs(g.margin - 0.5 / 12) < 1e-9, "margin = (limit - x) / limit");
w = D.windowStats(pack, task, at(7, 30), 1);
check(w[0].min === 6 && w[0].max === 11.5 && w[0].worst === 11.5, "07:30–08:30: min 6, max 11.5, worst = nearest the limit");
w = D.windowStats(pack, task, at(9, 30), 1);
check(w[0].ok === false && w[0].worst === 13 && w[0].failSteps === 3 && w[0].margin < 0, "09:30–10:30: gusts fail 3 steps");
check(w[1].ok === true && w[1].worst === 0, "rain row stays OK (0 with limit 2)");
w = D.windowStats(pack, task, at(11, 30), 0.5);
check(w[0].missing === true && w[0].ok === false, "a missing value is never OK");
check(D.windowStats(pack, task, at(8), 1)[0].min === 11.5 && D.windowStats(pack, task, at(8, 50), 1 / 6)[0].max === 11.5, "window end exclusive, start inclusive");

// ---- minMargin
check(D.minMargin(pack, task, at(8), at(9)) === 0.5 / 12, "min margin over the window = the gust margin");
check(D.minMargin(pack, task, at(2), at(3)) === 0.5, "calm: gusts 6 of 12 → 50 %");
check(D.minMargin(pack, task, at(11, 30), at(12)) === -Infinity, "missing data → -Infinity");

// ---- best window: largest minimum margin, earliest on ties, only if ≥ 5 points better
const wins = [[iso(at(6)), iso(at(10))], [iso(at(12)), iso(at(17))]];
let b = D.bestWindow(pack, task, at(7, 30), 2, wins, at(6));
check(b && b.start === at(6) && b.end === at(8) && b.margin === 0.5, "07:30 (touches 11.5) → better 06:00–08:00 (gusts 6; ties with 12:00, earliest wins)");
check(Math.abs(b.current - 0.5 / 12) < 1e-9, "…reports the current margin too");
check(D.bestWindow(pack, task, at(12), 2, wins, at(6)) === null, "already the best start → none");
check(D.bestWindow(pack, task, at(6), 2, wins, at(6)) === null, "06:00 is already the best → none");
check(D.bestWindow(pack, task, at(13), 2, wins, at(6)) === null, "13:00 ties with the best → no move for an equal margin");
b = D.bestWindow(pack, task, at(7, 30), 2, wins, at(13));
check(b && b.start === at(13), "never before `from`");
check(D.bestWindow(pack, task, at(7, 30), 6, wins, at(6)) === null, "no window long enough → none");

// ---- DELAY options
let o = D.delayOptions(wins, 2, at(6, 5));
check(o.length === 2 && o[0].start === at(6, 10) && o[0].end === at(8, 10) && o[0].until === at(10) && o[1].start === at(12), "from rounded up to the step, both windows");
o = D.delayOptions(wins, 4.5, at(6));
check(o.length === 1 && o[0].start === at(12), "only windows where the whole job fits");
o = D.delayOptions(wins, 2, at(6), { skipStart: at(7) });
check(o.length === 1 && o[0].start === at(12), "skip the window holding the chosen start");
check(D.delayOptions([], 2, at(6)).length === 0 && D.delayOptions(null, 2, at(6)).length === 0, "no windows → none");
check(D.delayOptions(Array.from({ length: 9 }, (_, k) => [iso(at(k * 2)), iso(at(k * 2 + 1))]), 1, 0).length === 6, "at most 6 chips");

// ---- NO-GO blocker
const rainy = { ...pack, series: { work_hours: work, wind_gust: gust.map(() => 6), precipitation: rain.map((x, i) => (i % 3 ? 3 : 0)) } };
check(D.blocker(rainy, task, at(0), 24).variable === "precipitation", "rain fails most steps → blocker");
const nightIce = { ...pack, series: { work_hours: work, wind_gust: gust.map((x, i) => (i < 36 ? 30 : 6)), precipitation: rain.map((x, i) => (i === 50 ? 3 : 0)) } };
check(D.blocker(nightIce, task, at(0), 24).variable === "precipitation" && D.blocker(nightIce, task, at(0), 24).all.length === 1, "gusts fail only at night → rain (in working hours) blocks, alone");
const both = { ...pack, series: { work_hours: work, wind_gust: gust.map((x, i) => (i >= 40 && i < 44 ? 30 : 6)), precipitation: rain.map((x, i) => (i === 50 ? 3 : 0)) } };
check(D.blocker(both, task, at(0), 24).all.map((x) => x.variable).join() === "wind_gust,precipitation", "all failing variables, most steps first");
check(D.blocker({ ...pack, series: { work_hours: work, wind_gust: gust.map(() => 6), precipitation: rain } }, task, at(0), 24).variable === "work_hours", "no weather limit fails in working hours → working hours");
check(D.blocker({ ...pack, series: { wind_gust: gust.map(() => 6), precipitation: rain } }, { rules: task.rules.slice(0, 2) }, at(0), 24) === null, "nothing fails at all → no blocker");
check(D.blocker({ ...pack, series: { work_hours: work.map(() => 0), wind_gust: gust.map(() => 6), precipitation: rain } }, task, at(0), 24).variable === "work_hours", "only working hours fail → working hours");

// ---- on a real pack: the best window agrees with the engine's windows and margins
const real = require(path.join(__dirname, "..", "app", "packs", "crane_1.json"));
const crane = real.tasks.crane, start = Date.parse(real.now) + 2 * H, hours = crane.min_hours;
const r = Engine.assess(real, crane, start, { planHours: hours, horizonH: 24 });
const best = D.bestWindow(real, crane, start, hours, r.windows, Date.parse(real.now));
if (best) {
  check(r.windows.some(([a, z]) => Date.parse(a) <= best.start && best.end <= Date.parse(z)), "real pack: best window inside a checker window");
  const e = Engine.assess(real, crane, best.start, { planHours: hours, horizonH: 24 });
  check(e.status === "GO", "real pack: the engine says GO at the best start");
} else check(true, "real pack: no better window");
const ws = D.windowStats(real, crane, start, hours);
check(ws.length === new Set(crane.rules.map((x) => x.variable)).size, "real pack: one row per condition");

console.log(`details: ${ok} checks · window slicing, best window (largest minimum margin), DELAY options, NO-GO blocker`);

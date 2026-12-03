// The draggable job box (app/slider.js): 10-min snapping, clamped so the job fits in the day and never starts in the
// past, pointer position -> start, keyboard steps. Run: node tests/test_slider.js
const J = require("../app/slider.js");
const M = 60000, H = 60 * M, d0 = Date.UTC(2025, 2, 16), d1 = d0 + 24 * H;
let ok = 0;
const eq = (a, b, what) => { if (a !== b) { console.error("FAIL", what, a && new Date(a).toISOString(), "!=", b && new Date(b).toISOString()); process.exit(1); } ok++; };
const o = { d0, d1, dur: 2 * H, min: d0 };

eq(J.snap(d0 + 8 * H + 4 * M, o), d0 + 8 * H, "08:04 snaps to 08:00");
eq(J.snap(d0 + 8 * H + 5 * M, o), d0 + 8 * H + 10 * M, "08:05 snaps to 08:10");
eq(J.snap(d0 + 23 * H, o), d0 + 22 * H, "a 2 h job ends by 24:00: latest start 22:00");
eq(J.snap(d0 - 3 * H, o), d0, "never before the day");
const now = { ...o, min: d0 + 9 * H + 3 * M };
eq(J.snap(d0 + 8 * H, now), d0 + 9 * H + 10 * M, "never in the past: the first step after now");
eq(J.snap(d0 + 15 * H + 2 * M, { ...o, dur: 2.75 * H }), d0 + 15 * H, "2 h 45 job: still 10-min steps");
eq(J.snap(d0 + 23 * H, { ...o, dur: 2.75 * H }), d0 + 21 * H + 10 * M, "2 h 45 job: latest start 21:10 (ends 23:55)");
eq(J.snap(d0 + 12 * H, { ...o, dur: 30 * H }), d0, "a job longer than the bar starts at the bar's start");
eq(J.fromX(0, 300, o), d0, "left edge");
eq(J.fromX(150, 300, o), d0 + 12 * H, "middle = 12:00");
eq(J.fromX(150, 300, o, true), d0 + 11 * H, "tap: the box is centred on the spot");
eq(J.fromX(400, 300, o), d0 + 22 * H, "past the right edge: clamped");
eq(J.key("ArrowRight", d0 + 8 * H, o), d0 + 8 * H + 10 * M, "→ +10 min");
eq(J.key("ArrowLeft", d0 + 8 * H, o), d0 + 7 * H + 50 * M, "← −10 min");
eq(J.key("PageUp", d0 + 8 * H, o), d0 + 9 * H, "PageUp +1 h");
eq(J.key("PageDown", d0 + 30 * M, o), d0, "PageDown clamped at the start");
eq(J.key("End", d0 + 8 * H, o), d0 + 22 * H, "End = latest start");
eq(J.key("Home", d0 + 8 * H, now), d0 + 9 * H + 10 * M, "Home = earliest start (now)");
eq(J.key("a", d0, o), null, "other keys: nothing");
// phases and boundary labels
const cells = []; for (let x = d0; x < d1; x += 10 * M) cells.push([x, x < d0 + 8 * H + 20 * M ? "no" : x < d0 + 12 * H + 20 * M ? "ok" : x < d0 + 13 * H ? "no" : "nd"]);
const runs = J.runs(cells, d1);
eq(runs.length, 4, "4 phases");
eq(runs[1].a, d0 + 8 * H + 20 * M, "green from 08:20 (exact, not the hour)");
eq(runs[1].b, d0 + 12 * H + 20 * M, "green until 12:20");
eq(runs[3].b, d1, "last phase ends at 24:00");
const tk = J.ticks(runs, d0, d1);
eq(tk.map((x) => x.t).join(), [8 * H + 20 * M, 12 * H + 20 * M, 13 * H].map((x) => d0 + x).join(), "a label at each boundary");
eq(tk.map((x) => x.row).join(), "0,0,1", "12:20 and 13:00 too close: staggered on two rows");
const three = J.ticks([{ a: d0 }, { a: d0 + 10 * H }, { a: d0 + 10 * H + 30 * M }, { a: d0 + 11 * H }], d0, d1);
eq(three.map((x) => x.row).join(), "0,1,-1", "a third close one keeps only its mark");
eq(J.ticks(J.runs(cells.map(([a]) => [a, "ok"]), d1), d0, d1).map((x) => x.t).join(), [d0, d1].join(), "one phase: the two ends");
console.log(`job slider: ${ok} checks · 10-min snap, clamped to the day / now / job length, pointer and keys · phases and staggered boundary labels`);

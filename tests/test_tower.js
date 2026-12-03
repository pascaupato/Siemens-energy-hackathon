// The tower panel's countdown (app/tower.js): wording EN/ES/DE, rounding, amber in the last 15 min, red when over.
// Run: node tests/test_tower.js
const T = require("../app/tower.js");
const M = 60000;
let ok = 0;
const eq = (a, b, what) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.error("FAIL", what, JSON.stringify(a), "!=", JSON.stringify(b)); process.exit(1); } ok++; };

eq(T.left(72 * M, "en"), { text: "1 h 12 min left", level: "ok" }, "1 h 12 min");
eq(T.left(120 * M, "en"), { text: "2 h left", level: "ok" }, "whole hours");
eq(T.left(16 * M, "en"), { text: "16 min left", level: "ok" }, "16 min is still ok");
eq(T.left(15 * M, "en"), { text: "15 min left", level: "warn" }, "15 min is amber");
eq(T.left(12 * M + 1, "en"), { text: "13 min left", level: "warn" }, "rounded up while left");
eq(T.left(30 * 1000, "en"), { text: "1 min left", level: "warn" }, "30 s is 1 min, never 0");
eq(T.left(0, "en"), { text: "0 min left", level: "warn" }, "exactly at the end");
eq(T.left(-1000, "en"), { text: "1 min over time", level: "over" }, "just over");
eq(T.left(-(65 * M + 59000), "en"), { text: "1 h 5 min over time", level: "over" }, "rounded down when over");
eq(T.left(72 * M, "es"), { text: "Quedan 1 h 12 min", level: "ok" }, "es left");
eq(T.left(-5 * M, "es"), { text: "5 min pasado de hora", level: "over" }, "es over");
eq(T.left(10 * M, "de"), { text: "Noch 10 min", level: "warn" }, "de left");
eq(T.left(-90 * M, "de"), { text: "1 h 30 min überzogen", level: "over" }, "de over");
eq(T.left(5 * M, "fr"), { text: "5 min left", level: "warn" }, "unknown language falls back to English");
console.log(`tower countdown: ${ok} checks · EN/ES/DE, rounding up while left and down when over, amber <= 15 min, red over`);

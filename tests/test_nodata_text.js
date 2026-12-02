// node tests/test_nodata_text.js — NO_DATA / unknown-worst texts: clear, per language, never "null" or "worst null"
const assert = require("assert"), A = require("../app/agent.js"), O = require("../app/orders.js"), pack = require("./fixtures/demo_pack.json");
const now = Date.parse(pack.now);
const miss = [{ variable: "wind_speed", from: "2025-06-04T06:20:00Z", to: "2025-06-04T07:00:00Z", minutes: 40 }];
const miss2 = miss.concat([{ variable: "wind_gust", from: "2025-06-04T06:30:00Z", to: "2025-06-04T07:00:00Z", minutes: 30 }]);
const clean = (s) => { assert.ok(!/null|undefined|NaN/.test(s), "bad text: " + s); return s; };
const exp = { en: "no data: wind 06:20 UTC", es: "sin dato: viento 06:20 UTC", de: "keine Daten: Wind 06:20 UTC" };
let n = 0;
for (const lang of ["en", "es", "de"]) {
  const ag = A.create(pack, { lang }), W = ag.words();
  assert.strictEqual(clean(ag.noDataText({ missing: miss })), exp[lang]); n++;
  const two = clean(ag.noDataText({ missing: miss2 })); assert.strictEqual(two.split("; ").length, 2, two); n++;
  assert.strictEqual(ag.noDataText({}), W.nodata); n++;                                     // no missing → generic
  assert.strictEqual(ag.noDataText({ missing: [] }), W.nodata); n++;
  const w = clean(ag.why({ variable: "wind_speed", op: "<", limit: 12, worst: null, from: "2025-06-04T06:20:00Z" }));   // worst null
  assert.strictEqual(w, exp[lang]); n++;
  const d = ag.describe ? null : null;
  assert.ok(/\d/.test(clean(ag.why({ variable: "wind_speed", op: "<", limit: 12, worst: 14.2, from: "2025-06-04T06:20:00Z" })))); n++;   // normal path intact
}
// work orders: evaluate keeps missing, CSV reason in the UI language
const task = Object.keys(pack.tasks)[0], ord = { id: "WO1", location: "T1", task, hours: pack.tasks[task].min_hours, planned: now, technician: "", priority: "1" };
const fmt = (ms) => new Date(ms).toISOString().slice(0, 16);
const ev = { status: "NO_DATA", missing: miss, reason: null };
const csvOf = (lang) => O.toCSV([ord], [ev], pack, fmt, lang);
assert.ok(csvOf().includes('"no data: wind speed 06:20 UTC"')); n++;                         // default en
assert.ok(csvOf("es").includes('"sin dato: viento 06:20 UTC"')); n++;
assert.ok(csvOf("de").includes('"keine Daten: Wind 06:20 UTC"')); n++;
const bad = O.toCSV([ord], [{ status: "NO_GO", reason: { variable: "wind_speed", op: "<", limit: 12, worst: null, from: "2025-06-04T06:20:00Z" } }], pack, fmt);
assert.ok(!/null/.test(bad)); n++;
for (const l of ["en", "es", "de"]) assert.ok(!/null/.test(csvOf(l))); 
// evaluate(): a real NO_DATA from the engine carries missing
const holey = JSON.parse(JSON.stringify(pack)); for (const k of Object.keys(holey.series)) holey.series[k] = holey.series[k].map(() => null);
const e = O.evaluate(holey, ord, now);
assert.strictEqual(e.status, "NO_DATA"); assert.ok(Array.isArray(e.missing) && e.missing.length); n++;
clean(O.toCSV([ord], [e], holey, fmt, "es"));
console.log(`nodata text: ${n} checks OK`);

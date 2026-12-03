// node tests/test_margin_text.js — margin / time-at-risk texts on 3 official scenarios (2.1 DELAY, 5.2 NO-GO, 1.1 GO).
const assert = require("assert"), fs = require("fs"), E = require("../app/engine.js"), M = require("../app/margin_text.js");
const P = (id) => JSON.parse(fs.readFileSync(`${__dirname}/../app/packs/${id}.json`, "utf8"));
const H = 3600e3, results = [];
function t(name, fn) { try { fn(); results.push(1); console.log("ok  ", name); } catch (e) { results.push(0); console.log("FAIL", name, "—", e.message); } }
function run(id, hour) {
  const pack = P(id), task = pack.tasks[pack.scenario.task], r = E.assess(pack, task, Date.parse(pack.scenario.date_ini) + hour * H, { horizonH: 24, planHours: task.min_hours });
  return { r, lines: M.lines(r, { pack, task }) };
}

t("2.1 crane 08:00 → DELAY: margin of the safest window 11:00–15:00 (gusts), 30 min at risk", () => {
  const { r, lines } = run("crane_1", 8);
  assert.strictEqual(r.status, "DELAY");
  assert.strictEqual(lines.length, 2);
  assert.ok(/^Margin to the limit: [a-z ]+ \d+(\.\d)? of \d+(\.\d)? [^ ]+ \(13 % under\) in the safest window 11:00–15:00 UTC$/.test(lines[0]), lines[0]);
  assert.strictEqual(lines[1], "Time at risk: 30 min");
  assert.ok(Math.abs(Math.round(r.safest.margin * 100) - 13) === 0);   // same number the engine reports
});
t("5.2 blade swap 10:00 → NO-GO: no margin, says which limit is exceeded; 1 h 10 min at risk", () => {
  const { r, lines } = run("blade_replacement_2", 10);
  assert.strictEqual(r.status, "NO_GO");
  assert.strictEqual(lines[0], "Margin to the limit: none (gusts 13.3 vs limit 12 m/s)");
  assert.strictEqual(lines[1], "Time at risk: 1 h 10 min");
});
t("1.1 major corrective 08:00 → GO: margin on the plan (6 %), no time at risk", () => {
  const { r, lines } = run("major_corrective_1", 8);
  assert.strictEqual(r.status, "GO");
  assert.ok(/^Margin to the limit: [a-z ]+ \d+(\.\d)? of \d+(\.\d)? [^ ]+ \(6 % under\)$/.test(lines[0]), lines[0]);
  assert.strictEqual(lines[1], "Time at risk: none");
  assert.strictEqual(Math.round(r.plan_margin * 100), 6);
});
t("without pack/task it still works (percentage only); NO_DATA gives no lines", () => {
  const pack = P("major_corrective_1"), task = pack.tasks.major_corrective;
  const r = E.assess(pack, task, Date.parse(pack.scenario.date_ini) + 8 * H, { horizonH: 24 });
  assert.strictEqual(M.lines(r)[0], "Margin to the limit: 6 % under the tightest limit");
  assert.deepStrictEqual(M.lines({ status: "NO_DATA" }), []);
  assert.strictEqual(M.duration(90), "1 h 30 min");
});

const ok = results.reduce((a, b) => a + b, 0);
console.log(`margin text ${ok}/${results.length}`);
process.exit(ok === results.length ? 0 : 1);

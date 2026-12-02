// node tests/test_orders.js — manager planning: CSV import, verdict per order, best slot in working hours, export
const assert = require("assert"), fs = require("fs"), O = require("../app/orders.js"), E = require("../app/engine.js"), pack = require("./fixtures/demo_pack.json");
const now = Date.parse(pack.now), tz = pack.site.tz;
const orders = O.load(fs.readFileSync(__dirname + "/../app/work_orders_sample.csv", "utf8"), pack);
assert.strictEqual(orders.length, 13);
let checked = 0;
for (const o of orders) {
  const e = O.evaluate(pack, o, now), task = pack.tasks[o.task];
  // the verdict at the planned time is exactly the engine's
  assert.strictEqual(e.status, E.assess(pack, task, Math.max(o.planned, now), { planHours: o.hours, horizonH: 24 }).status);
  if (e.slot) {                                    // a proposed slot must itself be GO for the full duration, inside working hours
    const r = E.assess(pack, task, e.slot.start, { planHours: o.hours, horizonH: 24 });
    assert.strictEqual(r.status, "GO", `${o.id}: proposed slot is not GO`);
    const h = +new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", hourCycle: "h23" }).format(new Date(e.slot.start));
    assert(h >= pack.settings.workday[0] && h + o.hours <= pack.settings.workday[1], `${o.id}: outside working hours`);
    checked++;
  }
}
const csv = O.toCSV(orders, orders.map((o) => O.evaluate(pack, o, now)), pack, (ms) => new Date(ms).toISOString());
assert(csv.startsWith("order_id,") && csv.trim().split("\n").length === 14);
console.log(`orders 13/13 · ${checked} proposed slots re-checked GO in working hours · export OK`);

// crew plan: every job is certified, GO for its full duration, inside working hours, and no worker is in two places at once
const crew = require("../app/crew_sample.json").crew;
const cp = O.scheduleCrew(pack, orders, crew, now, 7);
for (const x of cp.plan) {
  assert(x.worker.skills.includes(x.order.task), `${x.order.id}: ${x.worker.name} not certified`);
  assert.strictEqual(E.assess(pack, pack.tasks[x.order.task], x.start, { planHours: x.order.hours, horizonH: 24 }).status, "GO", `${x.order.id} not GO`);
  const h = +new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", hourCycle: "h23" }).format(new Date(x.start));
  assert(h >= pack.settings.workday[0] && h + x.order.hours <= pack.settings.workday[1]);
  for (const y of cp.plan) if (y !== x && y.worker.id === x.worker.id) assert(!(x.start < y.end && y.start < x.end), `${x.order.id} overlaps ${y.order.id}`);
}
console.log(`crew plan: ${cp.plan.length} jobs for ${crew.length} workers · certified, GO, working hours, no overlaps · ${cp.unplaced.length} unplaced`);

// node tests/test_plan_ab.js — Plan A / Plan B: each person has two certified jobs; each day the job the weather allows
const assert = require("assert"), fs = require("fs"), path = require("path"), O = require("../app/orders.js"), E = require("../app/engine.js");
const dir = path.join(__dirname, "../app/packs");
const packs = fs.readdirSync(dir).filter((f) => f !== "index.json").map((f) => [f, require(path.join(dir, f))]);
const crew = require("../app/crew_sample.json").crew;
const H = 3600000;
const gust = (pack, id) => +pack.tasks[id].rules.find((r) => r.variable === "wind_gust").limit;

// 1. default plans come from the thresholds: B = the job the weather allows most often, A = the most demanding one
const demo = require("../app/pack.json");
const def = Object.fromEntries(crew.map((w) => [w.name, O.defaultAB(demo, w.skills)]));
assert.deepStrictEqual(def.Ana, { a: "major_corrective", b: "inspection" });
assert.deepStrictEqual(def.Ben, { a: "blade_replacement", b: "inspection" });
assert.deepStrictEqual(def.Carla, { a: "crane", b: "site_access" });          // crane is her main job, site access the backup
assert.deepStrictEqual(def.David, { a: "blade_delamination", b: "inspection" });
for (const w of crew) { const d = O.defaultAB(demo, w.skills); assert(gust(demo, d.a) <= gust(demo, d.b), `${w.name}: B stricter than A`); }
assert.deepStrictEqual(O.defaultAB(demo, ["inspection"]), { a: "inspection", b: null });

// 2. every pack, every person: chosen slots are GO for the whole job inside that day's working hours; A wins when it fits
let days = 0, picks = { A: 0, B: 0, none: 0 }, backups = 0;
for (const [f, pack] of packs) {
  const now = Date.parse(pack.now), [w0, w1] = pack.settings.workday;
  const team = O.planTeam(pack, crew, {}, now, pack.settings.manager_days);
  assert.strictEqual(team.length, crew.length);
  for (const r of team) {
    assert.strictEqual(r.days.length, pack.settings.manager_days, `${f}: one cell per day`);
    for (const x of r.days) {
      days++;
      for (const [p, q, id] of [["A", x.A, r.a], ["B", x.B, r.b]]) {
        if (!q || !q.ok) continue;
        const task = pack.tasks[id];
        assert.strictEqual(E.assess(pack, task, q.start, { planHours: task.min_hours, horizonH: 24 }).status, "GO", `${f} ${r.worker.name} plan ${p}: slot not GO`);
        assert(q.start >= Math.max(now, x.day + w0 * H) - 10 * 60000 && q.end <= x.day + w1 * H, `${f} ${r.worker.name}: outside working hours`);
        assert.strictEqual(q.end - q.start, task.min_hours * H);
      }
      if (x.A.ok) assert.strictEqual(x.pick, "A");
      if (x.pick === "B") assert(!x.A.ok && x.A.why && x.B.ok, `${f}: B chosen while A fits`);
      if (!x.pick) assert(!x.A.ok && x.A.why && (!x.B || (!x.B.ok && x.B.why)), `${f}: no job without a reason`);
      if (x.A.ok && x.B && x.B.ok) backups++;
      for (const q of [x.A, x.B]) if (q && q.why && q.why.code === "hazard") assert.notStrictEqual(q.why.hazard.variable, "work_hours");
      picks[x.pick || "none"]++;
    }
  }
}

// 3. a person's own choice is kept; an invalid one (not certified) falls back to the default
const own = O.planTeam(demo, crew, { ana: { a: "inspection", b: "major_corrective" }, ben: { a: "crane", b: "inspection" } }, Date.parse(demo.now), 5);
assert.strictEqual(own[0].a, "inspection"); assert.strictEqual(own[1].a, "blade_replacement");

// 4. the default demo pack (2–6 Jan 2025, Suderdeich)
const row = (name) => O.planTeam(demo, crew, {}, Date.parse(demo.now), 5).find((r) => r.worker.name === name).days.map((x) => x.pick || "-").join("");
assert.strictEqual(row("Ana"), "ABBB-");
console.log(`plan A/B: defaults from thresholds (Ana, Ben, Carla, David) · ${days} person-days on ${packs.length} packs (A ${picks.A}, B ${picks.B}, none ${picks.none}, backup known on ${backups} A-days) · every slot GO in working hours · A first · reasons given · own choice kept · demo Ana ${row("Ana")}, David ${row("David")}`);

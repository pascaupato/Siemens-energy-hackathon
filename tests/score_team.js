// node tests/score_team.js — team questions (app/team_eval.json) with keyword rules only. eval.html runs the same set with the on-device model.
const fs = require("fs"), O = require("../app/orders.js"), T = require("../app/team_eval.js"), pack = require("./fixtures/demo_pack.json");
const crew = require("../app/crew_sample.json").crew, set = require("../app/team_eval.json").cases;
const plan = O.scheduleCrew(pack, O.load(fs.readFileSync(__dirname + "/../app/work_orders_sample.csv", "utf8"), pack), crew, Date.parse(pack.now), 7).plan;
(async () => {
  const rows = await T.run(pack, set, crew, plan);
  rows.filter((r) => !r.ok).forEach((r) => console.log("  miss:", r.who, "«" + r.text + "» →", r.tool, r.worker || r.person || r.task || "", "| want", JSON.stringify(r.gold)));
  console.log(`team questions, rules only: ${rows.filter((r) => r.ok).length}/${rows.length}`);
})();

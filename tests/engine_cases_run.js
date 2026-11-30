// node tests/engine_cases_run.js cases.json  -> JSON list with the JS engine's assess() result for each case.
// Used by tests/test_engine_cases.py so the SAME edge cases run through both engines. Does not change the engine.
const fs = require("fs"), path = require("path");
const E = require(path.join(__dirname, "..", "app", "engine.js"));
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = cases.map((c) => {
  const opts = {};
  if (c.horizon_h != null) opts.horizonH = c.horizon_h;
  if (c.plan_hours != null) opts.planHours = c.plan_hours;
  return E.assess(c.pack, c.task, Date.parse(c.start), opts);
});
console.log(JSON.stringify(out));

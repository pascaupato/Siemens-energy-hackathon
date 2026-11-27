// node tests/parity_cases.js app/pack.json  -> prints JSON results of the JS engine for the parity grid
const fs = require("fs"), E = require("../app/engine.js");
const pack = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const t0 = Date.parse(pack.now), out = { assess: [], week: null };
for (const [tid, task] of Object.entries(pack.tasks))
  for (let h = 0; h < 7 * 24; h += 5) for (const ph of [null, task.min_hours + 1])
    out.assess.push(E.assess(pack, task, t0 + h * 3600000 + 10 * 60000 * (h % 3), { planHours: ph }));
out.week = E.week(pack, pack.tasks, t0, 7);
console.log(JSON.stringify(out));

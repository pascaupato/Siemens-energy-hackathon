// node tests/official_results.js  — the answer for each of the 12 official scenarios (app/packs), with the JS engine.
// For its task: every safe window inside working hours (08–17 UTC) in the official forecast period, and what blocks the rest.
const fs = require("fs"), E = require("../app/engine.js");
const idx = JSON.parse(fs.readFileSync(__dirname + "/../app/packs/index.json", "utf8"));
const H = 3600e3, out = [];
for (const sc of idx.scenarios) {
  const pack = JSON.parse(fs.readFileSync(`${__dirname}/../app/packs/${sc.id}.json`, "utf8"));
  const task = pack.tasks[sc.task], a = Date.parse(sc.date_ini), b = Date.parse(sc.date_end);
  const r = E.assess(pack, task, a, { horizonH: (b - a) / H, caution: 0.1 });
  const wins = (r.windows || []).map(([x, y]) => [x.slice(0, 16).replace("T", " "), y.slice(11, 16)]);
  // per working day: verdict for the whole window starting 08:00, and the first broken rule if any
  const days = [];
  for (let d = a; d < b; d += 24 * H) {
    const s = E.assess(pack, task, d + 8 * H, { horizonH: 9, caution: 0.1 });
    const bad = (s.hazards_in_plan || []).filter((h) => h.variable !== "work_hours").slice(0, 3).map((h) => `${h.variable} ${h.worst ?? ""}`.trim());
    days.push({ day: new Date(d).toISOString().slice(0, 10), status: s.status, earliest: s.earliest_start || s.plan_start, bad });
  }
  out.push({ id: sc.id, task: sc.task, role: sc.role, site: sc.site, from: sc.date_ini.slice(0, 10), to: sc.date_end.slice(0, 10), need_h: task.min_hours, windows: wins, days });
  console.log(`${sc.id.padEnd(22)} ${sc.site.padEnd(11)} ${sc.date_ini.slice(0, 10)}  need ${task.min_hours} h  →  ${wins.length ? wins.map((w) => w[0] + "–" + w[1]).join(", ") : "NO safe window"}`);
  for (const d of days) console.log(`      ${d.day} ${d.status.padEnd(7)} ${d.status === "DELAY" ? "from " + d.earliest.slice(11, 16) : ""} ${d.bad.join(", ")}`);
}
fs.writeFileSync(__dirname + "/official_results.json", JSON.stringify(out, null, 1));

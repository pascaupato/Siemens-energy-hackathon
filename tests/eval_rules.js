/* Stress test of the keyword understanding layer.  node tests/eval_rules.js [N=200000] [seed=1]
   Scores: tool, slots, full match; SAFETY: recall of confirm_down/report_hazard, and FALSE "down" (the worst error:
   the app would stop watching a technician who is still up). Prints the most frequent failures to fix next. */
const A = require("../app/agent.js"), U = require("./utterances.js");
const N = +(process.argv[2] || 200000), seed = +(process.argv[3] || 1), SHOW = +(process.argv[4] || 25);
const by = {}, fails = new Map();
let full = 0, toolOk = 0, falseDown = 0, falseDownEx = [], missSafety = 0, netSafety = 0, nSafety = 0;
const add = (k, ok) => { by[k] = by[k] || [0, 0]; by[k][0] += ok; by[k][1]++; };
const t0 = Date.now();
for (const c of U.sample(N, seed)) {
  const p = A.parseKeywords(c.text, "en"), g = c.gold;
  if (g.tool === "confirm_down" || g.tool === "report_hazard") nSafety++;
  const okTool = p.tool === g.tool;
  const slots = ["task", "day", "time", "hours", "hazard"].filter((k) => g[k] !== null && g[k] !== undefined);
  const okSlots = slots.every((k) => p[k] === g[k]);
  const ok = okTool && okSlots;
  toolOk += okTool; full += ok;
  add("tool:" + g.tool, ok); add("lang:" + c.lang, ok); add("noise:" + c.noise, ok);
  if (p.tool === "confirm_down" && g.tool !== "confirm_down") { falseDown++; if (falseDownEx.length < 10) falseDownEx.push(c.text); }
  if ((g.tool === "confirm_down" || g.tool === "report_hazard") && p.tool !== g.tool) { missSafety++; if (p.clarify) netSafety++; }
  if (!ok) {
    const why = !okTool ? `${g.tool}→${p.tool}` : slots.filter((k) => p[k] !== g[k]).map((k) => `${k}:${g[k]}→${p[k]}`).join(",");
    const key = `${c.lang} ${why} | ${c.clean}`;
    const f = fails.get(key) || { n: 0, ex: c.text }; f.n++; fails.set(key, f);
  }
}
const pct = (a, b) => (100 * a / b).toFixed(2) + "%";
console.log(`cases ${N.toLocaleString()} in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
console.log(`tool accuracy ${pct(toolOk, N)} · full match ${pct(full, N)} · FALSE "down" ${falseDown}`);
console.log(`SAFETY phrases (${nSafety.toLocaleString()}): understood ${pct(nSafety - missSafety, nSafety)} · understood or asked back with buttons ${pct(nSafety - missSafety + netSafety, nSafety)}`);
for (const [k, [a, b]] of Object.entries(by).sort()) console.log(`  ${k.padEnd(22)} ${pct(a, b).padStart(8)}  (${b})`);
if (falseDownEx.length) console.log("false down examples:", falseDownEx);
console.log("top failures:");
[...fails.entries()].sort((a, b) => b[1].n - a[1].n).slice(0, SHOW).forEach(([k, f]) => console.log(`  ${String(f.n).padStart(6)}  ${k}   e.g. «${f.ex}»`));

// ---- held-out, hand-written set (never used for tuning)
const HO = require("./holdout.js");
let hoOk = 0, hoTool = 0, hoFD = 0; const hoFail = [];
for (const [text, tool, task, day, time, hours, hazard] of HO) {
  const p = A.parseKeywords(text, "en"), g = { tool, task, day, time, hours, hazard };
  const okT = p.tool === tool, okS = ["task", "day", "time", "hours", "hazard"].every((k) => g[k] === null || p[k] === g[k]);
  hoTool += okT; hoOk += okT && okS; if (p.tool === "confirm_down" && tool !== "confirm_down") hoFD++;
  if (!(okT && okS)) hoFail.push(`${text}  →  ${p.tool}/${p.task}/${p.day}/${p.time}/${p.hours}/${p.hazard}  (gold ${tool}/${task}/${day}/${time}/${hours}/${hazard})`);
}
console.log(`HOLDOUT (${HO.length} hand-written): tool ${pct(hoTool, HO.length)} · full ${pct(hoOk, HO.length)} · false down ${hoFD}`);
if (SHOW) hoFail.forEach((f) => console.log("  ✗ " + f));

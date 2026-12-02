/* Blind test: teammates write phrases WITHOUT looking at the rules, one per line:  text | tool | task
   node tests/score_phrases.js tests/team_phrases.txt   → accuracy + every miss (fix, re-run, repeat) */
const fs = require("fs"), A = require("../app/agent.js");
const lines = fs.readFileSync(process.argv[2] || __dirname + "/team_phrases.txt", "utf8").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
let ok = 0;
for (const l of lines) {
  const [text, tool, task] = l.split("|").map((x) => (x || "").trim());
  const p = A.parseKeywords(text, "en");
  // team review 3: "not down yet" answers with still_up, which also acknowledges the alert — same safety outcome as acknowledge
  const same = p.tool === tool || (tool === "acknowledge" && p.tool === "still_up");
  const good = same && (!task || task === "-" || p.task === task);
  ok += good;
  if (!good) console.log(`✗ ${text}  →  ${p.tool}/${p.task}${p.clarify ? " (asks back: " + p.clarify + ")" : ""}   expected ${tool}/${task || "-"}`);
}
console.log(`${ok}/${lines.length} = ${(100 * ok / Math.max(1, lines.length)).toFixed(1)}%`);

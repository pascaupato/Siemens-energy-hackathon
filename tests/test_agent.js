// node tests/test_agent.js — keyword understanding (EN/ES/DE) + tools + alerts on the real pack
const assert = require("assert"), fs = require("fs");
const A = require("../app/agent.js");
const pack = JSON.parse(fs.readFileSync(__dirname + "/fixtures/demo_pack.json", "utf8"));
const cases = [
  ["Can I do the inspection at 10?", "check_task", "inspection", "en"],
  ["¿Puedo hacer la inspección a las 10?", "check_task", "inspection", "es"],
  ["Kann ich morgen um 8 die Inspektion machen?", "check_task", "inspection", "de"],
  ["¿Cuándo podemos reparar la pala?", "find_window", "blade_delamination", "es"],
  ["When can we swap the blade tomorrow?", "find_window", "blade_replacement", "en"],
  ["Wann geht der Kran?", "find_window", "crane", "de"],
  ["estoy abajo", "confirm_down", null, "es"],
  ["I'm down", "confirm_down", null, "en"],
  ["Ich bin unten", "confirm_down", null, "de"],
  ["Veo rayos al oeste", "report_hazard", null, "es"],
  ["I see lightning!", "report_hazard", null, "en"],
  ["Ich sehe Blitze", "report_hazard", null, "de"],
  ["¿Hay tormenta hoy?", "conditions_now", null, "es"],
  ["plan de la semana", "week_overview", null, "es"],
  ["What's the weather now?", "conditions_now", null, "en"],
  ["grúa mañana a las 9 durante 6 horas", "check_task", "crane", "es"],
  ["ok", "acknowledge", null, null],
];
let pass = 0;
for (const [t, tool, task, lang] of cases) {
  const it = A.parseKeywords(t, "en");
  try { assert.strictEqual(it.tool, tool); assert.strictEqual(it.task, task); if (lang) assert.strictEqual(it.lang, lang); pass++; }
  catch (e) { console.log("FAIL", t, JSON.stringify(it)); }
}
const g = A.parseKeywords("grúa mañana a las 9 durante 6 horas", "en");
assert.strictEqual(g.time, "09:00"); assert.strictEqual(g.hours, 6); assert.strictEqual(g.day, "tomorrow");
console.log(`keywords ${pass}/${cases.length}`);

(async () => {
  const sent = [];
  const ag = A.create(pack, { lang: "en", send: (m) => { sent.push(m); return "sent"; } });
  const now = Date.parse(pack.now);
  for (const q of ["Can I do the blade repair now?", "¿y la inspección?", "Kran morgen um 8?", "week overview", "What's the weather now?", "When can we swap the blade?"]) {
    const r = await ag.ask(q, { now });
    console.log("Q:", q, "\n  ->", r.text, `[${r.byLabel}]`);
  }
  // alert run: start a long job at 06:00 UTC and walk the clock until something fires
  ag.setLang("en");
  ag.startJob("blade_delamination", now, 10, now);
  let fired = [];
  const opts = ag.state.alerts;
  for (let t = now; t < now + 12 * 3600000; t += 10 * 60000) { ag.tick(t); }
  console.log("alerts:", ag.state.alerts.slice().reverse().map((a) => `${new Date(a.at).toISOString().slice(11, 16)} ${a.level}: ${a.text}`).join("\n  "));
  const d = await ag.ask("I'm down", { now: now + 12 * 3600000 });
  assert(!ag.state.job); console.log(d.text, sent.map((s) => s.type).join(","));
  if (pass !== cases.length) process.exit(1);
})();

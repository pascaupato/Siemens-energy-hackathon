// node tests/test_challenge_needs.js — the key needs in the challenge document, on the official packs:
// Site manager: "early weather-risk alerts for the coming week", "which days are suitable" (+ best day).
// Technician: "is it safe to work tomorrow?", "what are the main weather risks I should be aware of?"
const assert = require("assert"), fs = require("fs"), A = require("../app/agent.js");
const P = (id) => JSON.parse(fs.readFileSync(`${__dirname}/../app/packs/${id}.json`, "utf8"));
const results = [];
async function t(name, fn) { try { await fn(); results.push(1); console.log("ok  ", name); } catch (e) { results.push(0); console.log("FAIL", name, "—", e.message); } }
const ask = async (id, q, lang = "es") => { const p = P(id); return A.create(p, { lang }).ask(q, { now: Date.parse(p.now), wallNow: 0, task: p.scenario.task }); };

(async () => {
  await t("manager #1.1: early warnings per day, Correctivo day by day, best day = Thu 2 08:00–13:50", async () => {
    const r = await ask("major_corrective_1", "¿qué tal la semana?");
    assert.strictEqual(r.intent.tool, "week_overview");
    assert.ok(/Avisos tempranos:.*vie 3 viento 26\.3/.test(r.text), r.text);
    assert.ok(/Correctivo: jue 2 ✓ 08:00 UTC–13:50 UTC · vie 3 ✗/.test(r.text), r.text);
    assert.ok(/Mejor día para Correctivo: jue 2 \(08:00 UTC–13:50 UTC\)/.test(r.text), r.text);
  });
  await t("manager #2.2 (EN): no safe crane window in 5 days, said plainly, with the blockers (humidity, ice)", async () => {
    const r = await ask("crane_2", "week outlook", "en");
    assert.ok(/No safe window for Crane in these 5 days/.test(r.text) && /blade ice/.test(r.text) && /humidity/.test(r.text), r.text);
  });
  await t("technician #5.2: 'is it safe tomorrow?' → NO-GO + main risk gusts 13.3 (≤ 12), wind close to the limit", async () => {
    const r = await ask("blade_replacement_2", "¿es seguro trabajar mañana?");
    assert.strictEqual(r.status, "NO_GO");
    assert.ok(/✗ rachas 13\.3 m\/s \(≤ 12\)/.test(r.text) && /⚠ viento 10\.8 m\/s \(≤ 11\)/.test(r.text), r.text);
  });
  await t("technician #6.2: 'main risks tomorrow' → ESPERAR from 10:20, humidity 99 % the only risk", async () => {
    const r = await ask("inspection_2", "¿cuáles son los riesgos de mañana?");
    assert.ok(/ESPERAR/.test(r.text) && /10:20/.test(r.text) && /✗ humedad 99 %/.test(r.text) && !/✗ (viento|rachas)/.test(r.text), r.text);
  });
  await t("technician (EN/DE): tomorrow's weather is judged against the task, not just listed", async () => {
    const e = await ask("blade_replacement_2", "what are the main risks tomorrow?", "en");
    assert.ok(/Tomorrow \(08:00–17:00 UTC\) for Blade swap: NO-GO/.test(e.text) && /✗ gusts/.test(e.text), e.text);
    const d = await ask("blade_delamination_1", "Wie wird das Wetter morgen?", "de");
    assert.ok(/Blattreparatur/.test(d.text) && /(GO|WARTEN|NO-GO)/.test(d.text), d.text);
  });
  const ok = results.reduce((a, b) => a + b, 0);
  console.log(`challenge needs ${ok}/${results.length}`);
  process.exit(ok === results.length ? 0 : 1);
})();

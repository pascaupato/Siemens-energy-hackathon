// node tests/test_review2.js — one test per issue from the team's second review (2 Dec):
// 1 emergencies without weather, 2a "¿ya estoy abajo?" is a question, 2b denied hazards are not reports,
// 3 hours/dates it cannot read + "now" overrides the remembered hour, 4 bare hazard words ask first.
const assert = require("assert"), A = require("../app/agent.js"), pack = require("./fixtures/demo_pack.json");
const now = Date.parse(pack.now);   // 2025-06-04 08:00 local
const results = [];
async function t(name, fn) { try { await fn(); results.push(1); console.log("ok  ", name); } catch (e) { results.push(0); console.log("FAIL", name, "—", e.message); } }
function onJob(lang = "es", queued = false) {   // a technician up on a turbine, with what the app sends to ground
  const sent = [];
  const ag = A.create(pack, { lang, send: (m) => { sent.push(m); return queued ? "queued" : "sent"; } });
  ag.startJob("inspection", now, 2, now);
  return { ag, sent, ask: (q, w = 0) => ag.ask(q, { now, wallNow: w, task: "inspection" }) };
}

(async () => {
  await t("#1 emergencies (es/en/de) → critical alert to ground + call 112", async () => {
    for (const [lang, q] of [["es", "me he caído"], ["es", "necesito ayuda"], ["es", "emergencia"], ["es", "hay un herido"], ["es", "hay fuego"],
      ["es", "mi compañero se ha caído"], ["en", "I fell"], ["en", "help me"], ["en", "there's a fire"], ["en", "man down"], ["de", "Notfall!"], ["de", "ich bin verletzt"], ["de", "es brennt"]]) {
      const j = onJob(lang), r = await j.ask(q);
      assert.strictEqual(r.intent.tool, "emergency", q);
      assert.ok(j.sent.some((m) => m.type === "emergency"), q + ": no emergency event to ground");
      assert.ok(j.sent.some((m) => m.type === "alert" && m.level === "crit"), q + ": no critical alert");
      assert.ok(/112/.test(r.text), q + ": " + r.text);
      assert.ok(j.ag.state.job, q + ": the job must stay watched");
    }
  });
  await t("#1 denied or hypothetical emergencies do not raise the alarm; offline says it is queued", async () => {
    for (const q of ["no hay heridos", "nadie herido", "no hay fuego", "nobody hurt", "keine Verletzten"]) {
      const j = onJob(), r = await j.ask(q);
      assert.notStrictEqual(r.intent.tool, "emergency", q); assert.ok(!j.sent.some((m) => m.type === "emergency"), q);
    }
    const j = onJob(), r = await j.ask("¿qué hago si hay fuego?");
    assert.ok(/112/.test(r.text) && !j.sent.some((m) => m.type === "emergency"), "hypothetical: advice, no alarm");
    const off = onJob("es", true), r2 = await off.ask("me he caído");
    assert.ok(/Sin cobertura/.test(r2.text), r2.text);
  });
  await t("#2a '¿ya estoy abajo?' asks with the button and keeps watching; the statement still confirms", async () => {
    for (const q of ["ya estoy abajo?", "¿estoy abajo?", "I'm down?", "bin ich unten?"]) {
      const j = onJob(), r = await j.ask(q);
      assert.notStrictEqual(r.intent.tool, "confirm_down", q); assert.strictEqual(r.intent.clarify, "down", q);
      assert.ok(j.ag.state.job, q + ": watching stopped"); assert.ok(!j.sent.some((m) => m.type === "down"), q);
    }
    const j = onJob(), r = await j.ask("ya estoy abajo");
    assert.strictEqual(r.intent.tool, "confirm_down"); assert.strictEqual(j.ag.state.job, null);
  });
  await t("#2b denied / finished hazards are not logged; real ones still are", async () => {
    for (const q of ["ya no veo rayos", "no veo rayos", "no hay rayos", "ya ha parado de llover", "no lightning anymore", "the rain has stopped", "kein Regen mehr", "es regnet nicht mehr", "ya no hay niebla"]) {
      const j = onJob(), r = await j.ask(q);
      assert.notStrictEqual(r.intent.tool, "report_hazard", q); assert.strictEqual(j.ag.state.reports.length, 0, q);
      assert.ok(!j.sent.some((m) => m.type === "report"), q);
    }
    for (const q of ["veo rayos", "no veo nada, niebla", "I see lightning", "ich sehe Blitze"]) {
      const j = onJob(), r = await j.ask(q);
      assert.strictEqual(r.intent.tool, "report_hazard", q);
    }
  });
  await t("#3 an hour or date it cannot read is said, never answered as GO", async () => {
    for (const q of ["¿puedo hacer la inspección a las 25?", "a las 10:75", "can I do the crane at 25?", "Inspektion um 26 Uhr?"]) {
      const r = await A.create(pack, { lang: "es" }).ask(q, { now, wallNow: 0 });
      assert.notStrictEqual(r.status, "GO", q); assert.ok(/(hora|time|Uhrzeit)/.test(r.text), q + ": " + r.text);
    }
    const bad = await A.create(pack, { lang: "es" }).ask("¿puedo hacer la grúa el 32 de enero?", { now, wallNow: 0 });
    assert.ok(/fecha/.test(bad.text) && bad.status !== "GO", bad.text);
    const far = await A.create(pack, { lang: "es" }).ask("¿puedo hacer la grúa el 20 de junio?", { now, wallNow: 0 });
    assert.ok(/7 días/.test(far.text) && far.status !== "GO", far.text);
  });
  await t("#3 '30 min', 'in 2 hours' and a date within the week are understood", async () => {
    const a = await A.create(pack, { lang: "es" }).ask("¿puedo hacer la inspección en 30 min?", { now, wallNow: 0 });
    assert.strictEqual(a.intent.time, "08:30"); assert.ok(/08:30/.test(a.text), a.text);
    const b = await A.create(pack, { lang: "en" }).ask("can I do the crane in 2 hours?", { now, wallNow: 0 });
    assert.strictEqual(b.intent.time, "10:00");
    const c = await A.create(pack, { lang: "es" }).ask("¿puedo hacer la grúa el 5 de junio?", { now, wallNow: 0 });
    assert.strictEqual(c.intent.day, "tomorrow"); assert.ok(/mañana/.test(c.text), c.text);
  });
  await t("#3 'ahora' / 'can I go up now' overrides the hour remembered in the conversation", async () => {
    const ag = A.create(pack, { lang: "es" });
    await ag.ask("¿puedo hacer la inspección a las 15?", { now, wallNow: 0 });
    const r = await ag.ask("¿y ahora?", { now, wallNow: 1000 });
    assert.strictEqual(r.intent.task, "inspection"); assert.strictEqual(r.intent.time ?? null, null); assert.ok(/08:00/.test(r.text), r.text);
    const en = A.create(pack, { lang: "en" });
    await en.ask("can I do the inspection at 3pm?", { now, wallNow: 0 });
    const e = await en.ask("can i go up now", { now, wallNow: 1000 });
    assert.strictEqual(e.intent.tool, "check_task"); assert.strictEqual(e.intent.time ?? null, null); assert.ok(/08:00/.test(e.text), e.text);
  });
  await t("#4 a bare hazard word asks (report or question?) instead of logging a NO-GO", async () => {
    for (const q of ["rachas", "hay lluvia", "mucho viento", "heavy rain", "Hagel"]) {
      const j = onJob(), r = await j.ask(q);
      assert.strictEqual(r.intent.clarify, "hazard", q); assert.strictEqual(j.ag.state.reports.length, 0, q);
      assert.ok(/aviso|warning|Warnung/.test(r.text), q + ": " + r.text);
    }
    for (const q of ["rachas fuertes aquí arriba", "hail started", "es hagelt", "rayos"]) {   // statements and lightning are still logged
      const j = onJob(), r = await j.ask(q);
      assert.strictEqual(r.intent.tool, "report_hazard", q);
    }
  });
  const ok = results.reduce((a, b) => a + b, 0);
  console.log(`review 2 fixes ${ok}/${results.length}`);
  process.exit(ok === results.length ? 0 : 1);
})();

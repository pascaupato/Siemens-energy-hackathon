// node tests/test_bugfixes.js (#7 'ayúdame a ver si…' is not an emergency, #8 'es blitzt' is lightning) — one regression test per reported bug (agent + understanding side).
// Server-side bugs (#2 keys/roles, #3 limits) are in tests/test_server.py.
const assert = require("assert"), A = require("../app/agent.js"), R = require("../app/rules.js"), pack = require("./fixtures/demo_pack.json");
const now = Date.parse(pack.now);
const results = [];
async function t(name, fn) {
  try { await fn(); results.push(true); console.log("ok  ", name); }
  catch (e) { results.push(false); console.log("FAIL", name, "—", e.message); }
}

(async () => {
  // #1 A very long message must not freeze the app: cut to 300 chars before anything (rules, model, history).
  await t("#1 long input is cut to 300 chars and answers fast", async () => {
    const ag = A.create(pack, { lang: "es" });
    let seen = null;   // fake on-device model: records what it is sent
    A.llm.engine = { chat: { completions: { create: async ({ messages }) => { seen = messages; return { choices: [{ message: { content: "{}" } }] }; } } } };
    try {
      const long = "oye una cosa " + "blablabla ".repeat(20000);   // ~200k chars, unclear → goes to the model
      const t0 = Date.now();
      const r = await ag.ask(long, { now, wallNow: 0 });
      assert.ok(Date.now() - t0 < 500, `took ${Date.now() - t0} ms`);
      assert.ok(r.text, "answers");
      assert.ok(seen, "model was asked");
      for (const m of seen.filter(m => m.role === "user")) assert.ok(m.content.length <= 300, `model got ${m.content.length} chars`);
      // the long text still gets understood if the useful part is at the start
      const r2 = await ag.ask("¿puedo hacer la inspección a las 10? " + "x".repeat(100000), { now, wallNow: 1 });
      assert.strictEqual(r2.intent.task, "inspection"); assert.strictEqual(r2.intent.time, "10:00");
    } finally { A.llm.engine = null; }
  });

  // #4 "¿y a las 3?" without am/pm means 15:00 (work hours), not 03:00.
  await t("#4 'a las 3' without am/pm → 15:00, but explicit morning stays", async () => {
    const T = q => R.parse(q, "es").time;
    assert.strictEqual(T("¿y a las 3?"), "15:00");
    assert.strictEqual(T("at 4"), "16:00");
    assert.strictEqual(T("um 3 Uhr"), "15:00");
    assert.strictEqual(T("a las 3 de la madrugada"), "03:00");
    assert.strictEqual(T("a las 3 de la mañana"), "03:00");
    assert.strictEqual(T("at 3 am"), "03:00");
    assert.strictEqual(T("a las 03:00"), "03:00");
    assert.strictEqual(T("a las 10"), "10:00");   // 6–12 untouched
    assert.strictEqual(T("a las 7"), "07:00");
    // and inside a conversation
    const ag = A.create(pack, { lang: "es" });
    await ag.ask("¿puedo hacer la inspección a las 10?", { now, wallNow: 0 });
    const r = await ag.ask("¿y a las 3?", { now, wallNow: 1000 });
    assert.strictEqual(r.intent.tool, "check_task"); assert.strictEqual(r.intent.time, "15:00");
  });

  // #5 After "¿cuándo puedo…?", "¿y a las 14?" must check 14:00, not silently drop the hour.
  await t("#5 find_window then '¿y a las 14?' → check_task at 14:00", async () => {
    const ag = A.create(pack, { lang: "es" });
    const r1 = await ag.ask("¿cuándo puedo hacer la inspección mañana?", { now, wallNow: 0 });
    assert.strictEqual(r1.intent.tool, "find_window");
    const r2 = await ag.ask("¿y a las 14?", { now, wallNow: 1000 });
    assert.strictEqual(r2.intent.tool, "check_task");
    assert.strictEqual(r2.intent.task, "inspection");
    assert.strictEqual(r2.intent.day, "tomorrow");
    assert.strictEqual(r2.intent.time, "14:00");
    assert.ok(/14:00/.test(r2.text), "the answer mentions 14:00: " + r2.text);
    // English too, and "¿y cuándo mañana?" style (no hour) still searches a window
    const ag2 = A.create(pack, { lang: "en" });
    await ag2.ask("when can I do the crane lift?", { now, wallNow: 0 });
    const e = await ag2.ask("and at 2pm?", { now, wallNow: 1000 });
    assert.strictEqual(e.intent.tool, "check_task"); assert.strictEqual(e.intent.time, "14:00");
    const w = await ag2.ask("and when tomorrow?", { now, wallNow: 2000 });
    assert.strictEqual(w.intent.tool, "find_window"); assert.strictEqual(w.intent.time ?? null, null);
  });

  // #6 The conversation card expires after a while with no messages (default 15 min, real time).
  await t("#6 frame expires after 15 min of silence, not before", async () => {
    const ag = A.create(pack, { lang: "es" });
    await ag.ask("¿puedo hacer la reparación de la pala a las 10?", { now, wallNow: 0 });
    const soon = await ag.ask("¿y mañana?", { now, wallNow: 5 * 60000 });            // 5 min later: still the blade repair
    assert.strictEqual(soon.intent.task, "blade_delamination");
    const late = await ag.ask("¿y mañana?", { now, wallNow: 5 * 60000 + 16 * 60000 }); // 16 min of silence: card is gone
    assert.notStrictEqual(late.intent.task, "blade_delamination");
    assert.strictEqual(late.intent.carried, undefined);
    // a pending "which task?" also expires
    await ag.ask("¿puedo empezar a las 9?", { now, wallNow: 30 * 60000 });
    const ans = await ag.ask("la inspección", { now, wallNow: 30 * 60000 + 20 * 60000 });
    assert.notStrictEqual(ans.intent.time, "09:00");
    // configurable
    const ag2 = A.create(pack, { lang: "es", settings: { frameTtlMin: 1 } });
    await ag2.ask("¿puedo hacer la inspección a las 10?", { now, wallNow: 0 });
    const r = await ag2.ask("¿y mañana?", { now, wallNow: 2 * 60000 });
    assert.notStrictEqual(r.intent.task, "inspection");
  });

  // #7 "ayúdame a ver si puedo subir" asks the assistant for a check; it is not an emergency. A bare plea still is.
  await t("#7 'ayúdame a ver si…' → check_task, no alarm; 'ayúdame' / 'ayudame a bajar' stay emergencies", async () => {
    const P = (q, lang = "es") => A.parseKeywords(q, lang);
    for (const lang of ["es", "en", "de"]) {
      assert.strictEqual(P("ayúdame a ver si puedo subir ahora", lang).tool, "check_task", lang);
      assert.strictEqual(P("ayúdame", lang).tool, "emergency", lang);
      assert.strictEqual(P("ayudame a bajar", lang).tool, "emergency", lang);
    }
    // inside a watched job: the question sends no emergency event or critical alert, the real plea does
    const job = () => { const sent = []; const ag = A.create(pack, { lang: "es", send: (m) => { sent.push(m); return "sent"; } }); ag.startJob("inspection", now, 2, now); return { ag, sent }; };
    const a = job(), r = await a.ag.ask("ayúdame a ver si puedo subir ahora", { now, wallNow: 0, task: "inspection" });
    assert.notStrictEqual(r.intent.tool, "emergency");
    assert.ok(!a.sent.some(m => m.type === "emergency" || (m.type === "alert" && m.level === "crit")), "false alarm sent to ground");
    for (const q of ["ayúdame", "ayudame a bajar"]) {
      const b = job(), e = await b.ag.ask(q, { now, wallNow: 0, task: "inspection" });
      assert.strictEqual(e.intent.tool, "emergency", q);
      assert.ok(b.sent.some(m => m.type === "emergency"), q + ": no emergency event");
    }
  });

  // #8 German "es blitzt" is lightning happening now (report_hazard); asking about lightning risk or "no more lightning" is not.
  await t("#8 'es blitzt gerade' → report_hazard; Blitzrisiko → conditions_now; 'kein Blitz mehr' → no hazard", async () => {
    const P = (q, lang = "de") => A.parseKeywords(q, lang);
    for (const lang of ["de", "es", "en"]) {
      const h = P("es blitzt gerade", lang);
      assert.strictEqual(h.tool, "report_hazard", lang); assert.strictEqual(h.hazard, "lightning", lang);
      assert.strictEqual(P("wie ist das Blitzrisiko gerade", lang).tool, "conditions_now", lang);
      const n = P("kein Blitz mehr zu sehen", lang);
      assert.notStrictEqual(n.tool, "report_hazard", lang); assert.ok(!n.hazard, lang + ": hazard " + n.hazard);
    }
  });

  const ok = results.filter(Boolean).length;
  console.log(`bugfixes (agent) ${ok}/${results.length}`);
  process.exit(ok === results.length ? 0 : 1);
})();

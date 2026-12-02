// node tests/test_team_llm.js — the on-device model gets the team tools when the app knows who is talking.
// A fake model returns fixed JSON, so this checks the plumbing and the guards (the real model is measured in eval.html).
const assert = require("assert"), fs = require("fs"), A = require("../app/agent.js"), O = require("../app/orders.js"), pack = require("./fixtures/demo_pack.json");
const crew = require("../app/crew_sample.json").crew, now = Date.parse(pack.now);
const plan = O.scheduleCrew(pack, O.load(fs.readFileSync(__dirname + "/../app/work_orders_sample.csv", "utf8"), pack), crew, now, 7).plan;
const team = () => ({ crew, plan });
const boss = { id: "manager", name: "Site manager", role: "manager" }, carla = { ...crew[2], role: "tech" };
const N = { task: "none", day: "none", time: "none", hours: 0, hazard: "none", lang: "es" };
let answers = {}, lastSys = null, lastSchema = null;
A.llm.engine = { chat: { completions: { create: async ({ messages, response_format }) => {
  lastSys = messages[0].content; lastSchema = response_format && response_format.schema;
  const q = messages[messages.length - 1].content;
  return { choices: [{ message: { content: JSON.stringify(answers[q] || { tool: "help", ...N, person: "none" }) } }] };
} } } };
const results = [];
async function t(name, fn) { try { await fn(); results.push(1); console.log("ok  ", name); } catch (e) { results.push(0); console.log("FAIL", name, "—", e.message); } }
const ask = (u, q, a) => { answers[q] = a; return A.create(pack, { lang: "es", user: u, team }).ask(q, { now, wallNow: 0 }); };

(async () => {
  await t("the model is told who writes, the crew and the team tools", async () => {
    await ask(boss, "¿en qué anda Benja esta tarde?", { tool: "worker_plan", ...N, day: "today", person: "Benja" });
    assert.ok(/SITE MANAGER/.test(lastSys) && /Ana, Ben, Carla, David/.test(lastSys), "prompt");
    assert.ok(/worker_plan/.test(lastSchema) && /person/.test(lastSchema), "schema");
  });
  await t("nickname the rules miss → model → Ben's plan", async () => {
    const r = await ask(boss, "¿en qué anda Benja esta tarde?", { tool: "worker_plan", ...N, day: "today", person: "Benja" });
    assert.strictEqual(r.by, "llm"); assert.strictEqual(r.intent.worker, "ben"); assert.ok(/^Ben/.test(r.text), r.text);
  });
  await t("a name the model invents (not in the message) is thrown away", async () => {
    const r = await ask(boss, "¿y el chaval de las palas qué hace?", { tool: "worker_plan", ...N, person: "Ben" });
    assert.notStrictEqual(r.intent.worker, "ben"); assert.ok(!/^Ben ·/.test(r.text), r.text);
  });
  await t("someone not in the crew → 'nobody called …'", async () => {
    const r = await ask(boss, "¿en qué anda Marisa?", { tool: "worker_plan", ...N, person: "Marisa" });
    assert.ok(/nadie llamado Marisa/.test(r.text), r.text);
  });
  await t("who_can from odd phrasing", async () => {
    const r = await ask(boss, "is anyone free for the crane on Thursday?", { tool: "who_can", ...N, task: "crane", day: "thu", lang: "en", person: "none" });
    assert.strictEqual(r.intent.tool, "who_can"); assert.ok(/Carla/.test(r.text), r.text);
  });
  await t("team_status for the manager", async () => {
    const r = await ask(boss, "wie läuft es bei den Jungs da draußen?", { tool: "team_status", ...N, lang: "de", person: "none" });
    assert.strictEqual(r.intent.tool, "team_status"); assert.ok(["Ana", "Ben", "Carla", "David"].every((n) => r.text.includes(n)));
  });
  await t("a technician asking about the team only gets their own jobs", async () => {
    const r = await ask(carla, "cómo vamos todos hoy", { tool: "team_status", ...N, person: "none" });
    assert.ok(/^Carla/.test(r.text), r.text);
  });
  await t("the model still cannot confirm 'I'm down'", async () => {
    const r = await ask(carla, "ya está, todo recogido", { tool: "confirm_down", ...N, person: "none" });
    assert.notStrictEqual(r.intent.tool, "confirm_down");
  });
  await t("without a signed-in user the model sees the old prompt (eval.html unchanged)", async () => {
    answers["mmm la pala"] = { tool: "help", ...N };
    await A.create(pack, { lang: "es" }).ask("mmm la pala", { now, wallNow: 0 });
    assert.ok(!/TEAM/.test(lastSys) && !/worker_plan/.test(lastSchema));
  });
  A.llm.engine = null;
  const ok = results.reduce((a, b) => a + b, 0);
  console.log(`team via model ${ok}/${results.length}`);
  process.exit(ok === results.length ? 0 : 1);
})();

// node tests/test_dialogue.js — multi-turn dialogue management: follow-ups, corrections, slot filling, cancel, safety preemption
const assert = require("assert"), A = require("../app/agent.js"), pack = require("./fixtures/demo_pack.json");
const now = Date.parse(pack.now);
const convo = [
  ["¿puedo hacer la reparación de la pala a las 10?", { tool: "check_task", task: "blade_delamination", time: "10:00" }],
  ["¿y mañana?", { tool: "check_task", task: "blade_delamination", day: "tomorrow", time: "10:00" }],      // follow-up keeps task + time
  ["no, la grúa", { tool: "check_task", task: "crane", day: "tomorrow" }],                                  // correction swaps the task only
  ["¿cuándo entonces?", { tool: "find_window", task: "crane", day: "tomorrow" }],                           // topic continues
  ["veo rayos", { tool: "report_hazard" }],                                                                 // safety preempts any frame
  ["olvídalo", { tool: "help" }],                                                                           // cancel resets
  ["¿puedo empezar a las 9?", { tool: "check_task", task: null, time: "09:00" }],                           // asks "which task?"
  ["la inspección", { tool: "check_task", task: "inspection", time: "09:00" }],                             // slot filled, request resumed
  ["and tomorrow?", { tool: "check_task", task: "inspection", day: "tomorrow" }],                            // works across languages
  ["estoy abajo", { tool: "confirm_down" }],
];
(async () => {
  const ag = A.create(pack, { lang: "es" });
  let ok = 0;
  for (const [q, exp] of convo) {
    const r = await ag.ask(q, { now });
    try { for (const [k, v] of Object.entries(exp)) assert.strictEqual(r.intent[k] ?? null, v, `${q}: ${k}`); ok++; }
    catch (e) { console.log("FAIL", e.message, JSON.stringify(r.intent)); }
  }
  console.log(`dialogue ${ok}/${convo.length}`);
  process.exit(ok === convo.length ? 0 : 1);
})();

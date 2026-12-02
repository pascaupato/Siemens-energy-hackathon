// node tests/test_roles.js — the assistant knows who it talks to: technician (name, certifications, own jobs) or site manager (team questions)
const assert = require("assert"), fs = require("fs"), A = require("../app/agent.js"), O = require("../app/orders.js"), pack = require("./fixtures/demo_pack.json");
const crew = require("../app/crew_sample.json").crew, now = Date.parse(pack.now);
const plan = O.scheduleCrew(pack, O.load(fs.readFileSync(__dirname + "/../app/work_orders_sample.csv", "utf8"), pack), crew, now, 7).plan;
const team = () => ({ crew, plan });
const carla = { ...crew.find((w) => w.id === "carla"), role: "tech" }, boss = { id: "manager", name: "Site manager", role: "manager" };
const cases = [
  [carla, "hola", (r) => /Hola Carla/.test(r.text)],
  [carla, "¿qué tengo hoy?", (r) => r.intent.tool === "worker_plan" && /Carla/.test(r.text) && /Grúa/.test(r.text)],
  [carla, "¿puedo hacer la inspección a las 10?", (r) => r.intent.tool === "check_task" && /certificación de Inspección/.test(r.text)],
  [carla, "¿puedo hacer la grúa a las 10?", (r) => r.intent.tool === "check_task" && !/certificación/.test(r.text)],   // she is certified
  [carla, "¿qué hace Ben hoy?", (r) => /jefe de parque/.test(r.text) && !/Reparación/.test(r.text)],                     // not her business
  [carla, "estoy abajo", (r) => r.intent.tool === "confirm_down"],                                                     // safety unchanged
  [boss, "hola", (r) => /equipo/.test(r.text)],
  [boss, "¿quién puede hacer la grúa mañana?", (r) => r.intent.tool === "who_can" && /Carla/.test(r.text) && !/Ben/.test(r.text)],
  [boss, "who can do the blade repair tomorrow?", (r) => /Ben/.test(r.text) && /David/.test(r.text) && !/Carla/.test(r.text)],
  [boss, "¿qué hace Ben hoy?", (r) => r.intent.tool === "worker_plan" && /^Ben/.test(r.text)],
  [boss, "que va a hacer pedro hoy?", (r) => r.intent.tool === "unknown_person" && /Pedro/.test(r.text) && !/GO|Inspecci/.test(r.text)],
  [boss, "¿dónde está Lucía?", (r) => /nadie llamado Lucía/.test(r.text)],
  [carla, "what is John doing today?", (r) => /nobody called John/.test(r.text)],
  [boss, "que hace el viento?", (r) => r.intent.tool === "conditions_now"],                                           // not a person
  [boss, "¿qué tengo hoy?", (r) => r.intent.tool === "team_status"],
  [boss, "is anyone free for the crane on Thursday?", (r) => r.intent.tool === "who_can"],
  [boss, "wie läuft es bei den Jungs?", (r) => r.intent.tool === "team_status"],
  [carla, "¿cómo va el equipo?", (r) => /^Carla/.test(r.text)],
  [boss, "¿cómo está el equipo?", (r) => r.intent.tool === "team_status" && ["Ana", "Ben", "Carla", "David"].every((n) => r.text.includes(n))],
];
(async () => {
  let ok = 0;
  for (const [u, q, f] of cases) {
    const ag = A.create(pack, { lang: "es", user: u, team });
    const r = await ag.ask(q, { now, wallNow: 0 });
    if (f(r)) ok++; else console.log("FAIL", u.name, q, "→", r.intent.tool, r.text.slice(0, 160));
  }
  // follow-up keeps the team question: "¿qué hace Ben hoy?" → "¿y mañana?"
  const ag = A.create(pack, { lang: "es", user: boss, team });
  await ag.ask("¿qué hace Ben hoy?", { now, wallNow: 0 });
  const r = await ag.ask("¿y mañana?", { now, wallNow: 1 });
  if (r.intent.tool === "worker_plan" && /mañana/.test(r.text)) ok++; else console.log("FAIL follow-up", r.text);
  console.log(`roles ${ok}/${cases.length + 1}`);
  process.exit(ok === cases.length + 1 ? 0 : 1);
})();

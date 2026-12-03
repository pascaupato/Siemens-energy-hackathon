// node tests/test_conditions.js — photo → "conditions update" for ground control (app/photo.js + agent report_hazard).
// The image analysis is simulated in the demo (always "ice"); these checks pin what the phone sends to ground.
const assert = require("assert"), P = require("../app/photo.js"), A = require("../app/agent.js"), pack = require("./fixtures/demo_pack.json");
let n = 0;
const JPG = "data:image/jpeg;base64,/9j/4AAQSkZJRg==";
// simulated analysis: an image → ice; anything else → "other" with confidence 0
assert.deepStrictEqual(P.analyzePhoto(JPG), { hazard: "ice", confidence: 0.92, simulated: true }); n++;
assert.strictEqual(P.analyzePhoto("hello").confidence, 0); n++;
// labels per language
assert.match(P.label("ice", "es"), /Hielo en la pala/); assert.match(P.label("ice", "en"), /Ice on the blade/); assert.match(P.label("nope", "de"), /Gefahr/); n++;
// forecast backs the photo only with real values, never invents them
assert.strictEqual(P.forecastCheck("ice", { temperature: 6, humidity: 70, blade_ice: 0 }, "en"), ""); n++;
assert.strictEqual(P.forecastCheck("ice", {}, "en"), ""); n++;
assert.strictEqual(P.forecastCheck("lightning", { temperature: -2 }, "en"), ""); n++;
assert.strictEqual(P.forecastCheck("ice", { temperature: -0.5, humidity: 99, blade_ice: 1.22 }, "es"), "confirmado por la previsión: hielo en pala 1.22 kg/m², -0.5 °C, humedad 99 %"); n++;
// the agent sends ONE event to ground: type "conditions" with the photo; a spoken report stays type "report"
(async () => {
  const sent = [], ag = A.create(pack, { lang: "en", send: (m) => { sent.push(m); return "sent"; } });
  const now = Date.parse(pack.now);
  const x = ag.tools.report_hazard({ hazard: "ice", event: { type: "conditions", label: "Ice on the blade", confidence: 0.92, simulated: true, photo: JPG } }, now);
  assert.strictEqual(sent.length, 1); assert.strictEqual(sent[0].type, "conditions"); assert.strictEqual(sent[0].hazard, "ice");
  assert.strictEqual(sent[0].photo, JPG); assert.strictEqual(sent[0].at, now); assert.ok(x.text && x.status === "NO_GO"); n++;
  ag.tools.report_hazard({ hazard: "lightning" }, now);
  assert.strictEqual(sent[1].type, "report"); assert.strictEqual(sent[1].hazard, "lightning"); assert.ok(!("photo" in sent[1])); n++;
  // "I see lightning" typed in the assistant still reaches ground (no photo needed)
  const sent2 = [], ag2 = A.create(pack, { lang: "en", send: (m) => { sent2.push(m); return "sent"; } });
  await ag2.ask("I see lightning", { now, wallNow: 0 });
  assert.ok(sent2.some((m) => m.type === "report" && m.hazard === "lightning"), JSON.stringify(sent2)); n++;
  // risk: too much for the technician → come down (crit); otherwise ground control decides (warn, wait for the answer)
  assert.strictEqual(P.risk({ hazard: "ice", confidence: 0.92 }), "high"); assert.strictEqual(P.risk({ hazard: "ice", confidence: 0.5 }), "ground");
  assert.strictEqual(P.risk({ hazard: "fog", confidence: 0.99 }), "ground"); n++;
  for (const [haz, risk, level] of [["lightning", "high", "crit"], ["ice", "high", "crit"], ["wind", "high", "crit"], ["fog", "ground", "warn"], ["rain", "ground", "warn"]]) {
    const out = [], ag3 = A.create(pack, { lang: "es", send: (m) => { out.push(m); return "sent"; } });
    ag3.startJob("inspection", now);
    const r = ag3.tools.report_hazard({ hazard: haz }, now);
    const rep = out.find((m) => m.type === "report"), al = out.filter((m) => m.type === "alert").pop();
    assert.strictEqual(rep.risk, risk, haz); assert.strictEqual(r.risk, risk, haz); assert.strictEqual(al.level, level, haz);
    assert.match(al.text, risk === "high" ? /Para y baja/ : /Decide control de tierra/, haz); n++;
  }
  const out4 = [], ag4 = A.create(pack, { lang: "en", send: (m) => { out4.push(m); return "sent"; } });
  ag4.tools.report_hazard({ hazard: "ice", risk: "ground" }, now);   // the photo check can lower it: low confidence → ground decides
  assert.strictEqual(out4[0].risk, "ground"); n++;
  console.log(`conditions update: ${n} checks · simulated photo analysis, labels EN/ES/DE, forecast check from real values, one "conditions" event with the photo, typed reports still sent, high risk → come down, otherwise ground decides`);
})().catch((e) => { console.error(e); process.exit(1); });

// node tests/test_armando_fixes.js — Armando's acceptance findings (3 Dec): negated hazards in English, "help, my colleague fell",
// and the stale-forecast warning on a GO card. Same calls the phone makes (rules.parse / agent.ask / agent.staleGoNote).
const assert = require("assert"), R = require("../app/rules.js"), A = require("../app/agent.js"), pack = require("./fixtures/demo_pack.json");
let n = 0;
(async () => {
  // (a) a denied hazard is not a report
  for (const s of ["I don't see any lightning", "no lightning here", "we can't see any lightning", "I do not see lightning", "I didn't see lightning", "no veo rayos", "ich sehe keinen Blitz"]) {
    const p = R.parse(s); assert.notStrictEqual(p.tool, "report_hazard", s); n++;
    const sent = [], ag = A.create(pack, { lang: R.detectLang(s), send: (m) => { sent.push(m.type); return "sent"; } });
    await ag.ask(s, { now: Date.parse(pack.now), wallNow: 0 });
    assert.strictEqual(ag.state.reports.length, 0, s); assert.ok(!sent.includes("report"), s); n++;
  }
  for (const s of ["I see lightning", "lightning nearby", "veo rayos", "ich sehe Blitze"]) { assert.strictEqual(R.parse(s).tool, "report_hazard", s); n++; }   // real reports still logged
  // (b) a colleague's fall is an emergency, with or without "help"
  for (const s of ["help, my colleague fell", "my colleague fell", "someone has fallen", "my mate collapsed", "help me", "Hilfe", "socorro"]) {
    assert.strictEqual(R.parse(s).tool, "emergency", s); n++;
  }
  for (const s of ["did someone fall?", "the crane lift is at 10"]) { assert.notStrictEqual(R.parse(s).tool, "emergency", s); n++; }
  // (c) a GO from a forecast older than 6 h carries a visible warning, in each language; not for other verdicts or fresh data
  for (const [lang, rx] of [["en", /Forecast is 7 h old/], ["es", /previsión tiene 7 h/], ["de", /Prognose ist 7 h alt/]]) {
    const ag = A.create(pack, { lang });
    assert.match(ag.staleGoNote("GO", 7.2), rx); n++;
    assert.strictEqual(ag.staleGoNote("GO", 5.9), null); assert.strictEqual(ag.staleGoNote("GO", 6), null); n++;
    assert.strictEqual(ag.staleGoNote("DELAY", 12), null); assert.strictEqual(ag.staleGoNote("GO", Infinity), null); n++;
  }
  console.log(`armando fixes: ${n} checks · negated hazards (EN/ES/DE), colleague fell = emergency, stale GO warning > 6 h (EN/ES/DE)`);
})().catch((e) => { console.error(e); process.exit(1); });

// node tests/test_refine.js — rules -> AI on the phone (app/refine.js) with a mocked server, and the weather table shape
const assert = require("assert"), R = require("../app/refine.js"), Cards = require("../app/cards.js"), pack = require("../app/packs/blade_delamination_1.json");
let n = 0;
const now = Date.parse(pack.now), cards = [Cards.weather(pack, now, { now, variables: ["wind_speed", "wind_gust"], hours: 12 })];
const rules = "rachas ahora: 5.5 m/s.";
const api = (events, fail) => ({ refineStream: async (q, rt, card, cs, extra, on) => {
  if (fail) { const e = new Error("HTTP " + fail); e.status = fail; throw e; }
  const out = { cards: [], text: "" };
  for (const [ev, d] of events) { if (ev === "delta") out.text += (out.text ? " " : "") + d; if (ev === "done") Object.assign(out, d); on(ev, d); }
  return out;
} });
(async () => {
  // 1. online: the model's text replaces the rules text, the cards stay the same
  let shown = rules, cardsNow = cards;
  const ok = api([["cards", { cards, mismatch: false }], ["delta", "No te lo estás inventando del todo."], ["delta", "Las rachas están lejos del límite."],
    ["done", { text: "No te lo estás inventando del todo. Las rachas están lejos del límite.", provider: "ollama" }]]);
  let r = await R.run({ online: true, key: "k", api: ok, q: "¿hace viento?", rulesText: rules, card: { kind: "weather", from: now }, cards,
    onText: (t) => (shown = t), onCards: (c) => (cardsNow = c) });
  assert.ok(r && r.text.startsWith("No te lo") && shown === r.text && r.provider === "ollama"); n++;
  assert.strictEqual(cardsNow, cards); assert.ok(!r.mismatch && r.cards === cards); n++;
  // 2. offline / no key / 503 / error event: null -> the rules answer stays exactly
  for (const o of [{ online: false, key: "k", api: ok }, { online: true, key: null, api: ok }, { online: true, key: "k", api: api([], 503) },
                   { online: true, key: "k", api: { refineStream: async () => { throw new Error("stream error"); } } }]) {
    shown = rules;
    r = await R.run({ ...o, q: "x", rulesText: rules, card: { kind: "weather", from: now }, cards, onText: (t) => (shown = t) });
    assert.strictEqual(r, null); assert.strictEqual(shown, rules); n += 2;
  }
  // 3. the server's cards differ from the phone's: the server's win
  const server = [{ ...cards[0], rows: cards[0].rows.slice(0, 2) }];
  r = await R.run({ online: true, key: "k", api: api([["cards", { cards: server, mismatch: true }], ["done", { text: "Ok." }]]), q: "x", rulesText: rules,
    card: { kind: "weather", from: now }, cards, onCards: (c) => (cardsNow = c) });
  assert.ok(r.mismatch && r.cards === server && cardsNow === server); n++;
  // 4. weather table: every row has as many cells as the header (no phantom column), EN/ES/DE
  for (const lang of ["en", "es", "de"]) {
    const h = Cards.html(cards, lang), rows = h.split("<tr>").slice(1).map((x) => (x.match(/<t[hd][ >]/g) || []).length);
    assert.ok(rows.length === cards[0].rows.length + 1 && rows.every((c) => c === cards[0].variables.length + 1), lang + " " + rows); n++;
  }
  console.log(`refine (phone): ${n} checks · rules text replaced by the model's, cards kept · offline/no key/503/error -> rules stay · server cards win · weather table columns = header`);
})().catch((e) => { console.error(e); process.exit(1); });

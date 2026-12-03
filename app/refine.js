/* Rules -> AI on the phone (used by index.html, tested in tests/test_refine.js).
   run(o): with signal and a key, send the rules answer (text + card request + its cards) to the server model.
   o = {online, key, api, q, rulesText, card, cards, extra, onText(text), onCards(cards)}.
   Resolves {text, cards, mismatch, provider} when the model answered, or null: offline, no key, no cards, an HTTP
   error (503 = no model), an error event or the 20 s timeout. null means: keep the rules answer exactly as it is.
   The cards only change when the server's differ from the phone's (mismatch): for safety the server's win. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Refine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  async function run(o) {
    if (!o || !o.online || !o.key || !o.api || !o.api.refineStream || !o.card || !o.cards || !o.cards.length) return null;
    let acc = "", cards = o.cards, mismatch = false;
    try {
      const r = await o.api.refineStream(o.q, o.rulesText, o.card, o.cards, o.extra || {}, (ev, d) => {
        if (ev === "cards" && d && d.mismatch) { cards = d.cards; mismatch = true; o.onCards && o.onCards(cards); }
        if (ev === "delta") { acc += (acc ? " " : "") + d; o.onText && o.onText(acc); }
      }, o.timeoutMs);
      if (!r || !r.text) return null;
      return { text: r.text, cards, mismatch, provider: r.provider || null, guard: r.guard || null };
    } catch (e) {
      return null;
    }
  }
  return { run };
});

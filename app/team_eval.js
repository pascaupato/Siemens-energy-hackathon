// Shared by eval.html (browser, real model) and tests/score_team.js (node, rules only): run team questions through the real app path.
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./agent.js"), require("./rules.js"));
  else root.TeamEval = factory(root.Agent, root.Rules);
})(typeof self !== "undefined" ? self : this, function (Agent, R) {
  const n = (s) => R.normalise(String(s || "")).t.trim();
  function pass(r, g) {
    if (g.deny) return /jefe de parque|site manager|Parkleitung/.test(r.text) && !/·\s*\d/.test(r.text.split(".")[0]);
    if (r.intent.tool !== g.tool) return false;
    if (g.worker && r.intent.worker !== g.worker) return false;
    if (g.person && n(r.intent.person) !== g.person) return false;
    if (g.task && r.intent.task !== g.task) return false;
    return true;
  }
  async function run(pack, cases, crew, plan, onRow) {
    const team = () => ({ crew, plan }), rows = [];
    for (const c of cases) {
      const user = c.who === "manager" ? { id: "manager", name: "Site manager", role: "manager" } : { ...crew.find((w) => w.id === c.who), role: "tech" };
      const ag = Agent.create(pack, { lang: "es", user, team });
      const t0 = Date.now(); const r = await ag.ask(c.text, { now: Date.parse(pack.now), wallNow: 0 });
      const row = { who: c.who, text: c.text, gold: c.gold, tool: r.intent.tool, worker: r.intent.worker || null, person: r.intent.person || null, task: r.intent.task || null, by: r.by, ms: Date.now() - t0, ok: pass(r, c.gold), answer: r.text.slice(0, 140) };
      rows.push(row); onRow && onRow(row, rows.length);
    }
    return rows;
  }
  return { run, pass };
});

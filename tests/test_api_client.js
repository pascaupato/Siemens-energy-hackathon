// app/api.js (contract 2.0 rows): verdict from a stored row == core/checker.verdict (cases from tests/test_api_client.py),
// and the client: refresh every X min, row on demand when online, stored row + age when offline. No network.
const assert = require("assert");
const Api = require("../app/api.js");
let n = 0;

const Engine = require("../app/engine.js"), RowEngine = require("../app/rowengine.js"), packs = {};
let m = 0;
if (process.argv[2]) {
  for (const c of JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"))) {
    // the phone's old answers (engine.js on the pack) == the same answers from the server row (rowengine.js)
    const pack = packs[c.pack] || (packs[c.pack] = JSON.parse(require("fs").readFileSync(c.pack, "utf8"))), task = pack.tasks[c.job];
    const RE = RowEngine.make({ rows: () => c }), task_ = task;
    for (let col = 0; col < c.starts.length; col += 5) {
      const at = Date.parse(c.t0) + col * Api.STEP_MS, a = Engine.assess(pack, task, at, { horizonH: c.H }), b = RE.assess(pack, task, at, { horizonH: c.H });
      for (const k of ["status", "earliest_start", "latest_start"]) assert.deepStrictEqual(b[k], a[k], `${c.id} col ${col} ${k}: ${b[k]} != ${a[k]}`);
      if (a.status === "GO" || a.status === "DELAY") assert.deepStrictEqual(b.window, a.window, `${c.id} col ${col} window`);
      m++;
    }
    const t0 = Date.parse(c.t0);
    c.want.forEach((w, i) => {
      const col = i * c.stride, got = Api.verdict(c, t0 + col * Api.STEP_MS, c.H);
      assert.strictEqual(got.status, w, `${c.id} col ${col}: ${got.status} != ${w}`);
      if (w === "DELAY") assert.strictEqual((got.earliest_start - t0) / Api.STEP_MS, c.next[i], `${c.id} col ${col} earliest`);
      n++;
    });
  }
}

(async () => {
  const mem = {}, store = { get: (k, d) => (k in mem ? JSON.parse(mem[k]) : d), set: (k, v) => { mem[k] = JSON.stringify(v); } };
  let now = Date.parse("2025-02-22T08:00:00Z"), up = true, calls = [], q = { site: "a", now: "2025-02-22T08:00:00Z", role: "tech" };
  const T0 = new Date(now).toISOString(), DU = new Date(now + 12 * Api.STEP_MS).toISOString();
  const mk = (job, starts, need) => ({ job, kind: "can_start", t0: T0, step_min: 10, n: starts.length, starts, need_steps: need, min_hours: need / 6, data_until: DU, updated: now / 1000, data_age_s: 0, go: starts[0] === "1" });
  let crane = mk("crane", "0000000011110000", 6);
  const fakeFetch = async (url, o) => {
    calls.push(url);
    if (!up) throw new Error("offline");
    if (url.startsWith("api/checker?")) {
      const p = new URLSearchParams(url.split("?")[1]);
      assert.strictEqual(p.get("hours"), q.role === "manager" ? "144" : "48"); assert.strictEqual(p.get("site"), q.site);
      if (p.get("job")) { assert.strictEqual(p.get("refresh"), "1"); return { ok: true, json: async () => ({ contract: "2.0", rows: [crane] }) }; }
      return { ok: true, json: async () => ({ contract: "2.0", rows: [crane, mk("inspection", "1111", 3)] }) };
    }
    if (url === "api/chat") return { ok: true, json: async () => ({ message: { role: "assistant", content: "ok" }, got: JSON.parse(o.body) }) };
    return { ok: false, status: 404 };
  };
  const api = Api.create({ store, fetch: fakeFetch, clock: () => now, online: () => up, refreshMin: () => 15, key: () => "k", query: () => q });

  let r = await api.refresh(); assert.ok(r.ok && !r.cached); n++;
  r = await api.refresh(); assert.ok(r.cached, "younger than X min: no call"); n++;
  now += 16 * 60000; r = await api.refresh(); assert.ok(r.ok && !r.cached, "older than X min: refetch"); n++;

  // stored row says DELAY; online the row is recomputed before answering and wins
  assert.strictEqual(Api.verdict(api.rows().crane, Date.parse(T0)).status, "DELAY"); n++;
  crane = mk("crane", "1111111111110000", 6);
  r = await api.check("crane", Date.parse(T0)); assert.strictEqual(r.status, "GO"); assert.strictEqual(r.source, "server"); n++;
  assert.strictEqual(api.rows().crane.starts, crane.starts); n++;

  // offline: stored row, with its age
  up = false; now += 30 * 60000; calls = [];
  r = await api.check("inspection", Date.parse(T0)); assert.strictEqual(r.source, "stored"); assert.strictEqual(r.age_min, 30); n++;
  r = await api.refresh(); assert.ok(!r.ok && r.reason === "offline" && calls.length === 0); n++;
  r = await api.check("blade_replacement", now); assert.strictEqual(r.status, "NO_DATA"); n++;
  // past data_until = NO_DATA
  assert.strictEqual(Api.verdict(crane, Date.parse(T0) + 8 * Api.STEP_MS).status, "NO_DATA"); n++;
  // another scenario / site: stored rows are not reused
  q = { ...q, site: "b" }; assert.deepStrictEqual(api.rows(), {}); q = { ...q, site: "a" }; n++;

  assert.deepStrictEqual(Api.startWindows(mk("x", "0011100", 1), Date.parse(T0), Date.parse(T0) + 7 * Api.STEP_MS), [{ from: Date.parse(T0) + 2 * Api.STEP_MS, until: Date.parse(T0) + 5 * Api.STEP_MS }]); n++;

  // NO_DATA says which variable has no forecast (server vars "?")
  {
    const t0 = Date.parse("2025-03-16T08:00:00Z"), row = { t0: new Date(t0).toISOString(), step_min: 10, starts: "1111", need_steps: 2, data_until: new Date(t0 + 2 * Api.STEP_MS).toISOString() };
    const RE = RowEngine.make({ rows: () => row, reasons: () => ({ t0: row.t0, step_min: 10, vars: { wind_speed: "11??", lightning: "1111", work_hours: "????" } }) });
    const r = RE.assess({}, { id: "x", min_hours: 0.5, rules: [] }, t0 + Api.STEP_MS, {});
    assert.strictEqual(r.status, "NO_DATA"); assert.deepStrictEqual(r.missing.map((x) => [x.variable, x.from]), [["wind_speed", new Date(t0 + 2 * Api.STEP_MS).toISOString().replace(".000Z", "+00:00")]]); n++;
  }
  up = true;
  const msgs = [{ role: "user", content: "hola" }, { role: "assistant", content: "hi" }, { role: "user", content: "¿grúa?" }];
  r = await api.chat(msgs); assert.deepStrictEqual(r.got.messages, msgs); assert.strictEqual(r.got.site, "a"); n++;

  console.log(`api client: ${n} checks ok (stored-row verdict = core/checker.verdict) · rowengine = engine.js on ${m} plans`);
})().catch((e) => { console.error(e); process.exit(1); });

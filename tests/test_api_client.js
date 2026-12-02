// app/api.js: verdict from a stored row == core/checker.decide (cases from tests/test_api_client.py),
// and the client: refresh every X min, row on demand when online, stored row + age when offline. No network.
const assert = require("assert");
const Api = require("../app/api.js");
let n = 0;

if (process.argv[2]) {
  for (const c of JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"))) {
    c.want.forEach((w, i) => {
      const col = i * c.stride, got = Api.verdict(c, Api.stepTime(c.k0 + col), c.H);
      assert.strictEqual(got.status, w, `${c.id} col ${col}: ${got.status} != ${w}`);
      if (w === "DELAY") assert.strictEqual(Api.stepIndex(got.earliest_start) - c.k0, c.next[i], `${c.id} col ${col} earliest`);
      n++;
    });
  }
}

// ---- client behaviour with a fake server
(async () => {
  const mem = {}, store = { get: (k, d) => (k in mem ? JSON.parse(mem[k]) : d), set: (k, v) => { mem[k] = JSON.stringify(v); } };
  let now = Date.parse("2025-02-22T08:00:00Z"), up = true, calls = [];
  const k0 = Api.stepIndex(now);
  const full = { k0, jobs: ["crane", "inspection"], min_hours: { crane: 1, inspection: 0.5 }, can_start: { crane: "000000001111" + "-".repeat(4), inspection: "1111" } };
  const fakeFetch = async (url, o) => {
    calls.push(url);
    if (!up) throw new Error("offline");
    if (url.startsWith("api/checker/row")) return { ok: true, json: async () => ({ job: "crane", k0, can_start: "111111111111----", min_hours: 1, go: true }) };
    if (url.startsWith("api/checker")) return { ok: true, json: async () => full };
    if (url === "api/chat") return { ok: true, json: async () => ({ message: { role: "assistant", content: "ok" }, got: JSON.parse(o.body) }) };
    return { ok: false, status: 404 };
  };
  const api = Api.create({ store, fetch: fakeFetch, clock: () => now, online: () => up, refreshMin: () => 15, key: () => "k" });

  let r = await api.refresh({ site: "a" }); assert.ok(r.ok && !r.cached); n++;
  r = await api.refresh({ site: "a" }); assert.ok(r.cached, "younger than X min: no call"); n++;
  now += 16 * 60000; r = await api.refresh({ site: "a" }); assert.ok(r.ok && !r.cached, "older than X min: refetch"); n++;

  // online: the row is refreshed before answering and replaces the stored one
  r = await api.check("crane", now - 16 * 60000, 24); assert.strictEqual(r.status, "GO"); assert.strictEqual(r.source, "server"); n++;
  assert.strictEqual(api.matrix().can_start.crane, "111111111111----"); n++;

  // offline: stored row, with its age
  up = false; now += 30 * 60000; calls = [];
  r = await api.check("inspection", Api.stepTime(k0), 24); assert.strictEqual(r.status, "GO"); assert.strictEqual(r.source, "stored"); assert.strictEqual(r.age_min, 30); n++;
  r = await api.refresh({ site: "a" }); assert.ok(!r.ok && r.reason === "offline" && calls.length === 0); n++;
  r = await api.check("blade_replacement", now, 24); assert.strictEqual(r.status, "NO_DATA"); n++;

  // DELAY from a stored row
  up = true; mem.checker = JSON.stringify({ ...full, received_at: now });
  assert.strictEqual(Api.verdict({ k0, can_start: full.can_start.crane, min_hours: 1 }, Api.stepTime(k0), 24).status, "DELAY"); n++;
  assert.deepStrictEqual(Api.startWindows({ k0, can_start: full.can_start.crane }, Api.stepTime(k0), Api.stepTime(k0 + 16)), [{ from: Api.stepTime(k0 + 8), until: Api.stepTime(k0 + 12) }]); n++;

  // chat: the whole conversation goes to the server
  const msgs = [{ role: "user", content: "hola" }, { role: "assistant", content: "hi" }, { role: "user", content: "¿grúa?" }];
  r = await api.chat(msgs, { now: "2025-02-22T08:00:00Z" }); assert.deepStrictEqual(r.got.messages, msgs); n++;

  console.log(`api client: ${n} checks ok (stored-row verdict = core/checker.decide)`);
})().catch((e) => { console.error(e); process.exit(1); });

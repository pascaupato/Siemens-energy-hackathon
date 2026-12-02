// node tests/test_rules_utc.js — (1) wind values with a unit are understood wherever they sit in the sentence; (2) shown times say UTC.
const assert = require("assert"), fs = require("fs"), path = require("path"), R = require("../app/rules.js"), A = require("../app/agent.js");
const results = [];
async function t(name, fn) { try { await fn(); results.push(1); console.log("ok  ", name); } catch (e) { results.push(0); console.log("FAIL", name, "—", e.message); } }
const near = (a, b) => Math.abs(a - b) < 0.06;

(async () => {
  await t("39.7 km/h is read (with the keyword before, after, or none; dot or decimal comma)", async () => {
    for (const q of ["wind 39.7 km/h", "can I climb with 39.7 km/h wind", "puedo subir con 39.7 km/h", "viento de 39,7 km/h", "wind of 39,7 km/h", "39.7 km/h", "Wind: 39.7 km/h tomorrow at 10:00"]) {
      const v = R.parse(q).value;
      assert.ok(v, q + ": value ignored"); assert.ok(near(v.ms, 11), q + ": " + v.ms); assert.strictEqual(v.variable, "wind_speed", q);
    }
    assert.strictEqual(R.parse("rachas de 39,7 km/h").value.variable, "wind_gust");
    assert.strictEqual(R.parse("39.7 km/h gusts").value.variable, "wind_gust");
  });
  await t("other units unchanged; plain numbers are not winds", async () => {
    assert.strictEqual(R.parse("wind 14 m/s").value.ms, 14);
    assert.ok(near(R.parse("viento 25 nudos").value.ms, 12.9)); assert.ok(near(R.parse("wind 30 mph").value.ms, 13.4));
    for (const q of ["inspection at 10:00 for 2 hours", "5,6 de junio", "in 30 min", "I'm down", "week plan"]) assert.strictEqual(R.parse(q).value, null, q);
    assert.strictEqual(R.parse("inspection at 10:00, 2 hours").time, "10:00");
  });
  const base = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures/demo_pack.json"), "utf8"));
  const mk = (tz) => { const p = JSON.parse(JSON.stringify(base)); p.site.tz = tz; return p; };
  await t("39.7 km/h reaches the agent as a what-if against the limit (GO/NO-GO text mentions it)", async () => {
    const pack = mk("UTC"), r = await A.create(pack, { lang: "en" }).ask("can I do the inspection with 39.7 km/h wind?", { now: Date.parse(pack.now) });
    assert.ok(/39\.7 km\/h/.test(r.text), r.text);
  });
  await t("a UTC site shows UTC on every hour, once, and a Berlin site does not", async () => {
    for (const q of ["can I do the inspection now?", "when can we repair the blade?", "weather now"]) {
      const pu = mk("UTC"), ru = await A.create(pu, { lang: "en" }).ask(q, { now: Date.parse(pu.now) });
      assert.ok(/\d\d:\d\d UTC/.test(ru.text), q + ": " + ru.text); assert.ok(!/UTC UTC|UTC–\d\d:\d\d UTC UTC/.test(ru.text), q + ": " + ru.text);
      const pb = mk("Europe/Berlin"), rb = await A.create(pb, { lang: "en" }).ask(q, { now: Date.parse(pb.now) });
      assert.ok(!/UTC/.test(rb.text), q + ": " + rb.text);
    }
  });
  await t("'in 30 min' still resolves to a plain HH:MM on a UTC site", async () => {
    const pack = mk("UTC"), r = await A.create(pack, { lang: "en" }).ask("can I do the inspection in 30 min?", { now: Date.parse(pack.now) });
    assert.notStrictEqual(r.intent.tool, "help", r.text); assert.ok(/^\d\d:\d\d$/.test(r.intent.time), String(r.intent.time));
  });
  await t("interface: shown times go through hm() with UTC; axis labels stay bare", async () => {
    const html = fs.readFileSync(path.join(__dirname, "../app/index.html"), "utf8");
    assert.ok(/const hm = \(ms\) => hmRaw\(ms\) \+ \(tz\(\) === "UTC" \? " UTC" : ""\)/.test(html));
    assert.ok(/\$\{hmRaw\(a0 \+ h \* H\)\}/.test(html));
  });
  const ok = results.reduce((a, b) => a + b, 0);
  console.log(`rules km/h + UTC labels ${ok}/${results.length}`);
  process.exit(ok === results.length ? 0 : 1);
})();

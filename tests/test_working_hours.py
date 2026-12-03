"""Working hours: one source of truth (config/logic.json), the same in Python and JS.
  1. the default config is 08-17 UTC, every day, and the 12 official packs carry exactly that mask
  2. a fixture config 09-16 changes the windows, identically in the solver/checker (Python) and Engine.assess (JS)
  3. job specs get their hours from the config; no hours literals remain in the engine paths
Run: python3 tests/test_working_hours.py"""
import glob, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np
from core import checker, consumer, engine, logic_engine as le, workhours

ok = 0


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


PACKS = sorted(glob.glob(os.path.join(ROOT, "app", "packs", "*_[12].json")))
WH = workhours.load()

# ---- 1. default = the challenge's 08-17 UTC, Monday to Sunday = what the packs were built with
check(workhours.span() == (8, 17) and WH["tz"] == "UTC" and len(WH["days"]) == 7, f"default 08-17 UTC every day: {WH}")
for p in PACKS:
    pack = json.load(open(p))
    m = workhours.mask(le.step_index(pack["t0"]), pack["n"])
    check((m == np.array(pack["series"]["work_hours"], float)).all(), f"{p}: pack work_hours == config mask")
    check(list(pack["settings"]["workday"]) == [8, 17], f"{p}: settings.workday")
check(all(s["working_hours_utc"] == [8, 17] for s in le.job_specs(engine.JOBS_DIR).values()), "job specs: hours from the config")

# ---- 2. 09-16: Python solver/checker == JS Engine.assess, and the verdicts change
FX = workhours.load(os.path.join(ROOT, "tests", "fixtures", "logic_9_16.json"))
check(workhours.span(FX) == (9, 16), "fixture 09-16")
cases, changed = [], 0
for p in PACKS:
    pack = json.load(open(p))
    a = le.step_index(pack["t0"])
    p2 = {**pack, "series": {**pack["series"], "work_hours": [float(x) for x in workhours.mask(a, pack["n"], FX)]},
          "settings": {**pack["settings"], "workday": list(workhours.span(FX))}}
    res = {}
    for wh, pk in ((FX, p2), (True, pack)):
        solver = engine.LogicSolver(consumer.Consumer(consumer.pack_source(pk), workday=wh), 0, 0, le.jobs_from_pack(pk),
                                    start=pk["t0"], steps=pk["n"], align_day=False)
        chk = checker.Checker(solver)
        chk.refresh()
        res[id(pk)] = (solver, chk)
    solver, chk = res[id(p2)]
    solver0, chk0 = res[id(pack)]
    for j, job in enumerate(solver.jobs):
        for c in range(0, pack["n"] - job.need, 11):
            v = checker.verdict(chk.S[j], c, job.need, 24 * 6, solver.n_data)
            v0 = checker.verdict(chk0.S[j], c, job.need, 24 * 6, solver0.n_data)
            changed += v != v0
            cases.append({"pack": os.path.basename(p), "job": job.id, "c": c, "want": v[0],
                          "earliest": v[1]})
        # every start the checker allows lies with its whole window inside 09-16
        for c in np.flatnonzero(chk.S[j]):
            mins = ((a + c + np.arange(job.need)) * 10) % 1440
            assert ((mins >= 9 * 60) & (mins < 16 * 60)).all(), (p, job.id, c)
    with open(os.path.join("/tmp" if not os.environ.get("TMPDIR") else os.environ["TMPDIR"], "wh_" + os.path.basename(p)), "w") as f:
        json.dump(p2, f)
check(changed > 0, f"09-16 changes verdicts ({changed} of {len(cases)})")
JS = r"""
const E = require('./app/engine.js'), fs = require('fs'), path = require('path');
const cases = JSON.parse(fs.readFileSync(0, 'utf8')), dir = process.argv[1], packs = {}; let bad = [];
for (const c of cases) {
  const pk = packs[c.pack] || (packs[c.pack] = JSON.parse(fs.readFileSync(path.join(dir, 'wh_' + c.pack), 'utf8')));
  const t = Date.parse(pk.t0) + c.c * 600000;
  const r = E.assess(pk, pk.tasks[c.job], t, { horizonH: 24 });
  if (r.status !== c.want) bad.push([c.pack, c.job, c.c, r.status, c.want]);
}
console.log(JSON.stringify({ n: cases.length, bad: bad.slice(0, 5), nbad: bad.length }));
"""
r = subprocess.run(["node", "-e", JS, os.environ.get("TMPDIR") or "/tmp"], input=json.dumps(cases), capture_output=True, text=True, cwd=ROOT)
out = json.loads(r.stdout or "{}") if r.returncode == 0 else {"err": r.stderr}
check(out.get("nbad") == 0, f"JS Engine.assess == Python checker with 09-16: {out}")

# ---- 3. no hard-coded hours left in the engine paths (old_engine is frozen and has none)
paths = ["core/consumer.py", "core/logic_engine.py", "core/engine.py", "core/checker.py", "ai/tools.py", "ai/cards.py",
         "ai/report.py", "server.py", "build_pack.py", "app/engine.js", "app/rowengine.js", "app/details.js", "app/cards.js",
         "app/orders.js", "app/agent.js", "app/api.js", "app/index.html"]
pat = re.compile(r"\[\s*8\s*,\s*17\s*\]|\(\s*8\s*,\s*17\s*\)|\[\s*6\s*,\s*20\s*\]|08-17|08–17|workday\s*\|\|")
for p in paths:
    hits = [l for l in open(os.path.join(ROOT, p), encoding="utf-8") if pat.search(l) and "config/logic.json" not in l]
    check(not hits, f"{p}: hard-coded working hours: {hits[:2]}")
for p in glob.glob(os.path.join(ROOT, "config", "jobs", "*.json")):
    check("working_hours_utc" not in open(p).read(), f"{p}: hours belong in config/logic.json")
print(f"working hours: {ok} checks · config/logic.json 08-17 UTC = 12 packs · 09-16 fixture: {len(cases)} verdicts, "
      f"{changed} changed, Python checker == JS engine · no hard-coded hours")

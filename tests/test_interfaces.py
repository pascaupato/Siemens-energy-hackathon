"""The current classes satisfy core/interfaces.py, and the documented invariants hold. Run: python3 tests/test_interfaces.py"""
import json, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import checker, consumer, engine, interfaces as I, logic_engine as le

pack = json.load(open(os.path.join(ROOT, "app", "packs", "crane_1.json")))
src = consumer.pack_source(pack)
cons = consumer.Consumer(src)
eng = engine.Engine(cons, le.jobs_from_pack(pack))
chk = checker.Checker(eng)
a = le.step_index(pack["t0"])

assert isinstance(src, I.DataSource) and isinstance(cons, I.DataProvider)
assert isinstance(eng, I.MatrixEngine) and isinstance(chk, I.DecisionChecker)

# DataSource / DataProvider: arrays of length b - a, work_hours is 0/1
blk = cons.get(0, 0, le.step_time(a), le.step_time(a + 300))
assert blk.k0 == a and blk.n == 300 and all(len(x) == 300 for x in blk.series.values())
assert set(np.unique(blk.series["work_hours"])) <= {0.0, 1.0}

# Matrix: shapes, types, S = runs >= need, S implies OK
m = eng.run(0, 0, le.step_time(a), le.step_time(a + 300))
J = len(m.jobs)
assert m.ok.shape == (J, 300) and m.ok.dtype == bool and m.runs.shape == (J, 300)
assert (m.starts() <= m.ok).all() and m.n_data == 300

# Decisions: partition of the covered cells, NO_DATA = none true
_, d = chk.decisions(0, 0, le.step_time(a), le.step_time(a + 200), 24)
tot = d.go.astype(int) + d.delay + d.no_go
assert tot.max() == 1

# CheckResult: keys and types
r = chk.check("crane", 0, 0, le.step_time(a + 50), 24)
assert set(r) >= {"job", "start", "horizon_h", "status", "min_hours", "windows"}
assert r["status"] in ("GO", "DELAY", "NO_GO", "NO_DATA")
assert all(set(w) == {"start", "end", "latest_start", "hours"} and w["hours"] >= r["min_hours"] for w in r["windows"])
assert ("earliest_start" in r) == (r["status"] == "DELAY")
print(f"interfaces {I.CONTRACT_VERSION}: DataSource, DataProvider, MatrixEngine, DecisionChecker, CheckResult OK")

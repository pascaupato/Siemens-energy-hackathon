"""The current classes satisfy core/interfaces.py, and the documented shapes hold. Run: python3 tests/test_interfaces.py"""
import json, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import checker, consumer, engine, interfaces as I, logic_engine as le

pack = json.load(open(os.path.join(ROOT, "app", "packs", "crane_1.json")))
src = consumer.pack_source(pack)
cons = consumer.Consumer(src)
solver = engine.LogicSolver(cons, 0, 0, le.jobs_from_pack(pack), start=pack["t0"], days=5)
chk = checker.Checker(solver)
a = le.step_index(pack["t0"])

assert isinstance(src, I.DataSource) and isinstance(cons, I.DataProvider)
assert isinstance(solver, I.Solver) and isinstance(chk, I.StartChecker)

# DataSource / DataProvider: arrays of length b - a, work_hours is 0/1
blk = cons.get(0, 0, le.step_time(a), le.step_time(a + 300))
assert blk.k0 == a and blk.n == 300 and all(len(x) == 300 for x in blk.series.values())
assert set(np.unique(blk.series["work_hours"])) <= {0.0, 1.0}

# Solver: OK is bool J x n over [k0, k1); rows in config order; updated per row
J = len(solver.ids)
assert solver.ok.shape == (J, solver.n) and solver.ok.dtype == bool and solver.k1 - solver.k0 == solver.n
chk.refresh()
assert all(solver.updated[j] is not None for j in solver.ids) and 0 < solver.n_data <= solver.n

# Checker: S is bool J x n, S implies OK, rows have the StartRow keys
assert chk.S.shape == solver.ok.shape and chk.S.dtype == bool and (chk.S <= solver.ok).all()
r = chk.row("crane")
assert set(r) == set(I.StartRow.__annotations__) and len(r["starts"]) == r["n"]
assert chk.can_start("crane", le.step_time(a + 51)) in (True, False)

# CheckResult: keys and types
res = chk.check("crane", le.step_time(a + 50), 24)
assert set(res) >= {"job", "start", "horizon_h", "status", "min_hours", "windows"}
assert res["status"] in ("GO", "DELAY", "NO_GO", "NO_DATA")
assert all(set(w) == {"start", "end", "latest_start", "hours"} and w["hours"] >= res["min_hours"] for w in res["windows"])
assert ("earliest_start" in res) == (res["status"] == "DELAY")
print(f"interfaces {I.CONTRACT_VERSION}: DataSource, DataProvider, Solver, StartChecker, StartRow, CheckResult OK")

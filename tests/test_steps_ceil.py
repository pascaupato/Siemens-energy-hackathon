"""need_j rounds UP: a non-integer min_hours gives ceil steps, and the window is never shorter than min_hours.
python3 tests/test_steps_ceil.py"""
import os, subprocess, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np
from core.logic_engine import Job, STEP_MIN, steps_for, jobs_from_dir
from core.checker import starts_row

ok = 0
for h, want in [(2.75, 17), (2.5, 15), (0.05, 1), (1 / 6, 1), (0.17, 2), (3.0, 18), (9.0, 54), (2.0001, 13)]:
    n = steps_for(h)
    assert n == want, (h, n, want)
    assert n * STEP_MIN >= h * 60 - 1e-6, f"window {n * STEP_MIN} min shorter than {h} h"
    assert Job("x", h).need == n
    ok += 1
# a run of 16 OK steps (2 h 40) cannot host a 2.75 h job; 17 can
row = np.zeros(40, dtype=bool); row[5:21] = True
assert not starts_row(row, Job("x", 2.75).need).any(), "16 steps < 2.75 h"
row[21] = True
assert starts_row(row, Job("x", 2.75).need)[5], "17 steps >= 2.75 h"
ok += 2
# today's jobs: all whole steps, so ceil == round (no official result changes)
for j in jobs_from_dir(os.path.join(ROOT, "config", "jobs")):
    assert j.need == int(round(j.min_hours * 6)), j.id
    ok += 1
# the JS engine uses the same rule
js = "const E=require('./app/engine.js');" \
     "const p={t0:'2025-01-01T00:00:00Z',step_min:10,n:200,series:{w:Array(200).fill(1)},settings:{}};" \
     "const t={id:'x',min_hours:2.75,rules:[{variable:'w',op:'<',limit:5}]};" \
     "const r=E.assess(p,t,Date.parse('2025-01-01T00:00:00Z'),{horizonH:24});" \
     "console.log(JSON.stringify([r.status, r.window]))"
out = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
assert out[0] == "GO", out
ok += 1
print(f"steps ceil: {ok} checks · 2.75 h = 17 steps, window never shorter than min_hours, today's jobs unchanged")

"""Rounding + missing data, Python engine vs JS engine, on the same synthetic forecasts. Run: python3 tests/test_rounding_parity.py

One criterion in both engines (core/engine.py steps_for / app/engine.js stepsFor):
  - a duration is rounded UP to whole 10-min steps (2.75 h = 16.5 steps -> 17; no banker's rounding, no Math.round);
  - a plan covers EVERY step it touches (start 06:05 -> the 06:00 step counts, 06:00-06:10);
  - a null / absent variable inside the plan -> NO_DATA, reason 'sin dato: <variable> <HH:MM> UTC'.
We run many (start, duration, hazard position, null position) combinations through both and require the full results to be equal,
plus a few hand-checked values so the shared answer is the right one and not just the same one."""
import itertools, os, sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from core import engine  # noqa: E402
import test_engine_cases as ec  # noqa: E402  (pack(), TASK, t(), norm(), frame(), run_js_raw())

DURATIONS = [1.0, 1.05, 1.5, 2.5, 2.75, 3.25, 3.3, 4.0]
STARTS = ["06:00", "06:01", "06:05", "06:09", "06:10", "06:15", "07:05"]
BAD_AT = [None, "06:00", "06:10", "06:30", "07:20", "08:40", "09:00", "09:10"]    # wind 12 at that step
NULL_AT = [None, "06:00", "06:20", "08:40", "10:00"]                              # wind missing at that step
VARIANTS = [None, "no_temperature"]


def build(bad, nul, variant):
    ch = {}
    if bad:
        ch.setdefault("wind_speed", {})[bad] = 12.0
    if nul:
        ch.setdefault("wind_speed", {})[nul] = None
    p = ec.pack(ch)
    if variant == "no_temperature":
        p["series"].pop("temperature")
    return p


def main():
    combos = list(itertools.product(BAD_AT, NULL_AT, VARIANTS, STARTS, DURATIONS))
    payload = [{"pack": build(b, n, v), "task": ec.TASK, "start": ec.t(s), "horizon_h": None, "plan_hours": d}
               for b, n, v, s, d in combos]
    js = ec.run_js_raw(payload)
    assert len(js) == len(combos)
    py = [engine.assess(ec.frame(c["pack"]), ec.task_obj(ec.TASK), pd.Timestamp(c["start"]), plan_hours=c["plan_hours"]) for c in payload]
    bad = [(c, a, b) for c, a, b in zip(combos, py, js) if ec.norm(a) != ec.norm(b)]
    assert not bad, f"{len(bad)} of {len(combos)} differ; first: {bad[0][0]}\n py={bad[0][1]}\n js={bad[0][2]}"
    statuses = pd.Series([r["status"] for r in py]).value_counts().to_dict()
    print(f"python == js on {len(combos)} combinations", statuses)

    # hand-checked values (both engines)
    def both(changes, start, hours, task=None):
        p = ec.pack(changes)
        j = ec.run_js_raw([{"pack": p, "task": ec.TASK, "start": ec.t(start), "horizon_h": None, "plan_hours": hours}])[0]
        return engine.assess(ec.frame(p), ec.task_obj(ec.TASK), pd.Timestamp(ec.t(start)), plan_hours=hours), j

    assert engine.steps_for(2.75) == 17 and engine.steps_for(1.0) == 6 and engine.steps_for(1.05) == 7 and engine.steps_for(0.5) == 3
    for r in both({"wind_speed": {"08:40": 12.0}}, "06:00", 2.75):            # 2.75 h = 06:00-08:45 -> 17 steps -> reaches 08:40
        assert r["status"] == "DELAY", r
    for r in both({"wind_speed": {"08:50": 12.0}}, "06:00", 2.75):            # 08:50 is the 18th step: outside the plan
        assert r["status"] == "GO", r
    for r in both({"wind_speed": {"06:00": 12.0}}, "06:05", None):            # 06:05 start: the 06:00 step is covered
        assert r["status"] == "DELAY" and r["earliest_start"] == ec.t("06:10"), r
    for r in both({"wind_speed": {"07:00": 12.0}}, "06:05", None):            # 1 h from 06:05 ends 07:05 -> touches the 07:00 step
        assert r["status"] == "DELAY", r
    for r in both({"wind_speed": {"07:10": 12.0}}, "06:05", None):            # 07:10 is after the plan
        assert r["status"] == "GO", r
    for r in both({"wind_speed": {"06:20": None}}, "06:00", None):
        assert r["status"] == "NO_DATA" and r["reason"] == "sin dato: wind_speed 06:20 UTC", r
        assert r["missing"] == [{"variable": "wind_speed", "from": ec.t("06:20"), "to": ec.t("06:30"), "minutes": 10}], r
    print("hand-checked values OK (both engines)")


if __name__ == "__main__":
    main(); print("rounding parity OK")

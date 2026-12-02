"""Python reference engine vs JS port, same pack, many plans. Run: python -m pytest tests/test_parity.py -q"""
import json, os, subprocess, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import old_engine as engine

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "tests", "fixtures", "demo_pack.json")   # frozen demo data; official scenarios: tests/test_official.py


def frame(pack):
    idx = pd.date_range(pack["t0"], periods=pack["n"], freq=f"{pack['step_min']}min")
    return pd.DataFrame({k: pd.to_numeric(pd.Series(v, dtype="float")).values for k, v in pack["series"].items()}, index=idx)


def tasks(pack):
    return {tid: engine.Task(tid, t["min_hours"], [engine.Rule(**r) for r in t["rules"]], {}) for tid, t in pack["tasks"].items()}


def norm(o):
    if isinstance(o, float):
        return round(o, 6)
    if isinstance(o, dict):
        return {k: norm(v) for k, v in o.items()}
    if isinstance(o, list):
        return [norm(v) for v in o]
    return o


def test_parity():
    pack = json.load(open(PACK))
    js = json.loads(subprocess.check_output(["node", os.path.join(ROOT, "tests", "parity_cases.js"), PACK]))
    df, ts = frame(pack), tasks(pack)
    t0 = pd.Timestamp(pack["now"])
    py, k = [], 0
    for tid, t in ts.items():
        for h in range(0, 7 * 24, 5):
            for ph in (None, t.min_hours + 1):
                py.append(engine.assess(df, t, t0 + pd.Timedelta(hours=h, minutes=10 * (h % 3)), plan_hours=ph))
    assert len(py) == len(js["assess"])
    bad = [(a, b) for a, b in zip(py, js["assess"]) if norm(a) != norm(b)]
    assert not bad, json.dumps(bad[0], indent=1)[:3000]
    wk = engine.week(df, ts, t0, 7)
    assert norm(wk) == norm(js["week"])
    statuses = pd.Series([r["status"] for r in py]).value_counts().to_dict()
    print("cases", len(py), statuses)


if __name__ == "__main__":
    test_parity(); print("parity OK")

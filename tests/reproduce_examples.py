"""Reproduce the three real examples in ejemplos/ (GO, DELAY, NO_GO) from app/pack.json, with BOTH engines.

    python3 tests/reproduce_examples.py            # check: both engines give exactly the saved examples
    python3 tests/reproduce_examples.py --write    # (re)write ejemplos/real_*.json from the JS engine (what the app uses)

Fills the "Cómo reproducirlos: pendiente" gap of ejemplos/REFERENCIA_EJEMPLOS.md.
Task: blade_delamination (3 h), horizon 24 h, pack clock ("now") 4 Jun 2025 06:00 UTC. Times are UTC.
Run it again after a new pack or new thresholds: if a status changes, the examples (and the screen texts
built on them) must be updated. Reads the engines only; changes nothing in them.
"""
import json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_engine_cases as T  # noqa: E402  (reuses frame/task/js runner helpers)
from core import old_engine as engine  # noqa: E402
import pandas as pd  # noqa: E402

PACK = os.path.join(ROOT, "tests", "fixtures", "demo_pack.json")   # frozen demo data; official scenarios: tests/test_official.py
OUT = os.path.join(ROOT, "ejemplos")
EXAMPLES = [("real_GO.json", "GO", "2025-06-04T06:10:00+00:00"),
            ("real_DELAY.json", "DELAY", "2025-06-04T06:00:00+00:00"),
            ("real_NO_GO.json", "NO_GO", "2025-06-05T20:00:00+00:00")]
TASK_ID = "blade_delamination"


def main(write=False):
    pack = json.load(open(PACK, encoding="utf-8"))
    task = pack["tasks"][TASK_ID]
    js = T.run_js_raw([{"pack": pack, "task": task, "start": s, "horizon_h": 24, "plan_hours": None} for _, _, s in EXAMPLES])
    df = T.frame(pack)
    tk = T.task_obj(task)
    ok = True
    for (name, want, start), r_js in zip(EXAMPLES, js):
        r_py = engine.assess(df, tk, pd.Timestamp(start), horizon_h=24)
        path = os.path.join(OUT, name)
        msgs = []
        if r_js["status"] != want:
            msgs.append(f"status is {r_js['status']}, the example expects {want}")
        if T.norm(r_py) != T.norm(r_js):
            msgs.append("python and js engines differ")
        if write:
            os.makedirs(OUT, exist_ok=True)
            json.dump(r_js, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
            msgs.append("written")
        elif not os.path.exists(path):
            msgs.append("file missing (run with --write)")
        elif T.norm(json.load(open(path, encoding="utf-8"))) != T.norm(r_js):
            msgs.append("saved file differs from the engine output (pack or thresholds changed?)")
        bad = [m for m in msgs if m != "written"]
        ok &= not bad
        h = r_js.get("hazards_in_plan") or []
        why = "; ".join(f"{x['rule']} worst {x['worst']} {x['from'][11:16]}-{x['to'][11:16]}" for x in h) or "all limits met"
        print(f"{'OK  ' if not bad else 'FAIL'} {name:<16} start {start[:16]}  ->  {r_js['status']:<6} ({why})"
              + (f"   [{', '.join(msgs)}]" if msgs else ""))
    print("\nexamples reproduced" if ok else "\nSOMETHING CHANGED: check the messages above")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main("--write" in sys.argv) else 1)

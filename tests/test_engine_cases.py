"""Edge cases for the GO / DELAY / NO-GO engine, checked by hand and run through BOTH engines.

    python3 tests/test_engine_cases.py        (or: python3 -m pytest tests/test_engine_cases.py -q)

Each case is a tiny made-up forecast (10-minute steps from 06:00 UTC) with the answer we expect and why.
For every case we check:
  1. core/engine.py gives the expected answer,
  2. app/engine.js gives the expected answer,
  3. both engines give exactly the same full result (same idea as tests/test_parity.py, but on edge cases).
     A divergence we already know about is marked with `known_diff`: it is printed as KNOWN and does not fail.

Groups:
  "rule"     -> behaviour that follows the organisers' Q&A. If one of these fails, the engine is wrong.
  "pending"  -> CURRENT behaviour on a point the team has not decided yet (missing data, start between steps,
                longer plans, caution...). The test pins today's answer so nobody changes it by accident;
                if the team decides otherwise, update the expected value here in the same change.
This file only reads the engines; it changes nothing in them.
"""
import json, os, subprocess, sys, tempfile

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import engine  # noqa: E402

DAY = "2025-06-04"
T0 = f"{DAY}T06:00:00+00:00"
N = 48                                          # 8 hours of data: 06:00 .. 14:00 UTC
BASE = {"wind_speed": 5.0, "temperature": 15.0, "blade_ice": 0.0}
TASK = {"id": "test_task", "min_hours": 1.0,    # 1 h = 6 steps of 10 min
        "rules": [{"variable": "wind_speed", "op": "<", "limit": 10.0},
                  {"variable": "temperature", "op": ">", "limit": 5.0},
                  {"variable": "temperature", "op": "<", "limit": 35.0},
                  {"variable": "blade_ice", "op": "<=", "limit": 0.0}]}


def t(hhmm):
    """'06:30' -> '2025-06-04T06:30:00+00:00' (all times in these cases are UTC on 4 June 2025)."""
    return f"{DAY}T{hhmm}:00+00:00"


def slot(hhmm):
    h, m = map(int, hhmm.split(":"))
    return (h * 60 + m - 360) // 10


def pack(changes=None, n=N):
    """Safe forecast everywhere, then apply changes: {variable: {"HH:MM" or ("HH:MM","HH:MM"): value}}.
    A tuple means every step from the first time (included) to the second (excluded)."""
    series = {v: [x] * n for v, x in BASE.items()}
    for var, ch in (changes or {}).items():
        for when, val in ch.items():
            a, b = (slot(when[0]), slot(when[1])) if isinstance(when, tuple) else (slot(when), slot(when) + 1)
            for i in range(a, min(b, n)):
                series[var][i] = val
    return {"t0": T0, "step_min": 10, "n": n, "series": series}


def H(rule, a, b, minutes, worst):
    return {"rule": rule, "from": a, "to": b, "minutes": minutes, "worst": worst}


# ------------------------------------------------------------------------------------------------ the cases
CASES = [
    # ---------- rules from the organisers' Q&A
    dict(id="R01", group="rule", title="Everything within limits",
         why="All steps are safe, so the planned hour fits. The window runs until the data ends (14:00), "
             "so the latest start is 14:00 - 1 h = 13:00. Ice = 0 with 'ice <= 0' is fully safe, so no caution.",
         pack=pack(), start="06:00",
         expect=dict(status="GO", window=("06:00", "14:00"), latest_start="13:00", hazards=[], caution=[])),
    dict(id="R02", group="rule", title="Value exactly on a '<' limit counts as a failure",
         why="Wind 10 with 'wind < 10' does not meet the rule (this is the real DELAY example: humidity 85 vs < 85). "
             "The next step is fine, so the task can start at 06:10.",
         pack=pack({"wind_speed": {"06:00": 10.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="06:10", window=("06:10", "14:00"), latest_start="13:00",
                     hazards=[H("wind_speed < 10", "06:00", "06:10", 10, 10.0)])),
    dict(id="R03", group="rule", title="Value exactly on a '>' limit counts as a failure",
         why="Temperature 5 with 'temperature > 5' fails at 06:20. The first start with 1 h clean after it is 06:30.",
         pack=pack({"temperature": {"06:20": 5.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="06:30",
                     hazards=[H("temperature > 5", "06:20", "06:30", 10, 5.0)])),
    dict(id="R04", group="rule", title="Value exactly on a '<=' limit is safe",
         why="'blade_ice <= 0' with ice 0 is met, so it is GO (ice is 0 all day in the base forecast).",
         pack=pack(), start="09:00",
         expect=dict(status="GO", hazards=[])),
    dict(id="R05", group="rule", title="A failure in the LAST step of the task is enough to say no",
         why="The task needs 06:00-07:00. Wind 12 at 06:50 is inside, so it is not GO. The first clean hour starts at 07:00.",
         pack=pack({"wind_speed": {"06:50": 12.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="07:00",
                     hazards=[H("wind_speed < 10", "06:50", "07:00", 10, 12.0)])),
    dict(id="R06", group="rule", title="Window exactly as long as the task",
         why="Only 06:00-07:00 is safe, exactly 1 h. It is GO and the latest start is the planned start itself.",
         pack=pack({"wind_speed": {("07:00", "14:00"): 15.0}}), start="06:00",
         expect=dict(status="GO", window=("06:00", "07:00"), latest_start="06:00", windows=[("06:00", "07:00")])),
    dict(id="R07", group="rule", title="Window 10 minutes too short: NO-GO (a window cannot be split)",
         why="Only 06:00-06:50 is safe (50 min) and the task needs 60 continuous minutes. "
             "There is no other window, so NO-GO.",
         pack=pack({"wind_speed": {("06:50", "14:00"): 15.0}}), start="06:00",
         expect=dict(status="NO_GO", window=None, windows=[],
                     hazards=[H("wind_speed < 10", "06:50", "07:00", 10, 15.0)])),
    dict(id="R08", group="rule", title="Two safe pieces that only add up together do not count",
         why="06:00-06:30 and 06:40-07:10 are safe (30 + 30 min) with a bad step between them. "
             "No continuous hour before 07:10; after 07:10 everything is bad. NO-GO.",
         pack=pack({"wind_speed": {"06:30": 11.0, ("07:10", "14:00"): 15.0}}), start="06:00",
         expect=dict(status="NO_GO", windows=[])),
    dict(id="R09", group="rule", title="Several rules break at once: all are listed, in time order, with the worst value",
         why="Wind 11, 13, 12 at 06:10-06:40 (worst = highest, 13). Temperature 4 then 3 at 06:40-07:00 "
             "(for a '>' rule the worst is the lowest, 3). First clean hour starts at 07:00.",
         pack=pack({"wind_speed": {"06:10": 11.0, "06:20": 13.0, "06:30": 12.0},
                    "temperature": {"06:40": 4.0, "06:50": 3.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="07:00",
                     hazards=[H("wind_speed < 10", "06:10", "06:40", 30, 13.0),
                              H("temperature > 5", "06:40", "07:00", 20, 3.0)])),
    dict(id="R10", group="rule", title="Two limits on the same variable (minimum and maximum)",
         why="Temperature 36 at 06:10 breaks 'temperature < 35' but not 'temperature > 5'. Only that rule is reported.",
         pack=pack({"temperature": {"06:10": 36.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="06:20",
                     hazards=[H("temperature < 35", "06:10", "06:20", 10, 36.0)])),
    dict(id="R11", group="rule", title="DELAY gives the NEXT window, even if it is hours later",
         why="Bad until 10:00, safe after. The plan at 06:00 fails; the first clean hour starts at 10:00.",
         pack=pack({"wind_speed": {("06:00", "10:00"): 14.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="10:00", window=("10:00", "14:00"), latest_start="13:00",
                     windows=[("10:00", "14:00")])),
    dict(id="R12", group="rule", title="Not enough data to cover the task: NO_DATA (not NO-GO)",
         why="The data ends at 14:00. A 1 h task starting at 13:30 cannot be checked, so the engine says NO_DATA "
             "instead of pretending it is safe or unsafe.",
         pack=pack(), start="13:30",
         expect=dict(status="NO_DATA")),
    dict(id="R13", group="rule", title="The look-ahead period cuts windows that would end after it (horizon 5.5 h)",
         why="Bad until 11:00, safe after. With a 5.5 h horizon the period ends at 11:30: only 30 safe minutes "
             "fit inside, so there is no window. NO-GO.",
         pack=pack({"wind_speed": {("06:00", "11:00"): 14.0}}), start="06:00", horizon_h=5.5,
         expect=dict(status="NO_GO", windows=[])),
    dict(id="R14", group="rule", title="Same forecast, longer horizon (8 h): now the window fits",
         why="Same data as R13. With 8 h the period reaches 14:00, so 11:00-14:00 is a window. DELAY to 11:00.",
         pack=pack({"wind_speed": {("06:00", "11:00"): 14.0}}), start="06:00", horizon_h=8,
         expect=dict(status="DELAY", earliest_start="11:00", window=("11:00", "14:00"))),

    # ---------- current behaviour on points the team has NOT decided yet
    dict(id="P01", group="pending", title="Missing value inside the task: NO_DATA, 'sin dato' + variable + time",
         why="Wind has no data at 06:20. The engine gives NO_DATA (not DELAY, not GO) and says which variable and when: "
             "'sin dato: wind_speed 06:20 UTC'. Same in both engines.",
         pack=pack({"wind_speed": {"06:20": None}}), start="06:00",
         expect=dict(status="NO_DATA", reason="sin dato: wind_speed 06:20 UTC",
                     missing=[{"variable": "wind_speed", "from": t("06:20"), "to": t("06:30"), "minutes": 10}])),
    dict(id="P06", group="pending", title="Missing value next to a real failure: still NO_DATA, the same in both engines",
         why="Wind missing at 06:20 and 12 at 06:30. A missing value in the plan means no verdict, so NO_DATA "
             "(the old DELAY reported different reasons in each engine).",
         pack=pack({"wind_speed": {"06:20": None, "06:30": 12.0}}), start="06:00",
         expect=dict(status="NO_DATA", reason="sin dato: wind_speed 06:20 UTC")),
    dict(id="P07", group="pending", title="Missing value AFTER the plan does not block it",
         why="Wind missing at 12:00, the 1 h plan is 06:00-07:00. Only the plan's own steps need data: GO.",
         pack=pack({"wind_speed": {"12:00": None}}), start="06:00",
         expect=dict(status="GO", hazards=[])),
    dict(id="P08", group="pending", title="Variable absent from the data: NO_DATA (not a crash)",
         why="The task needs temperature but the forecast has no temperature series at all.",
         pack={**pack(), "series": {k: v for k, v in pack()["series"].items() if k != "temperature"}}, start="06:00",
         expect=dict(status="NO_DATA", reason="sin dato: temperature 06:00 UTC")),
    dict(id="P02", group="pending", title="Start between two steps: the step that already started IS checked",
         why="Plan at 06:05. The plan touches the 06:00 step (06:00-06:10), so wind 12 there counts: DELAY to 06:10. "
             "Both engines cover every step the plan touches (a 10-min value is taken to cover its whole step).",
         pack=pack({"wind_speed": {"06:00": 12.0}}), start="06:05",
         expect=dict(status="DELAY", earliest_start="06:10",
                     hazards=[H("wind_speed < 10", "06:00", "06:10", 10, 12.0)])),
    dict(id="P09", group="pending", title="Duration 2.75 h = 16.5 steps: rounded UP to 17 in both engines",
         why="Wind 12 at 08:40. A 2.75 h plan from 06:00 spans 06:00-08:45, i.e. 17 steps, so it reaches the 08:40 step: "
             "DELAY. (Python's round() used to give 16 steps and say GO; JS gave 17.)",
         pack=pack({"wind_speed": {"08:40": 12.0}}), start="06:00", plan_hours=2.75,
         expect=dict(status="DELAY", hazards=[H("wind_speed < 10", "08:40", "08:50", 10, 12.0)])),
    dict(id="P03", group="pending", title="Value close to the limit on a GO: 'caution' (our extra, not agreed)",
         why="Wind 9.5 is safe but within 10 % of the limit 10 (margin 0.05). It stays GO and lists the rule as caution.",
         pack=pack({"wind_speed": {"06:30": 9.5}}), start="06:00",
         expect=dict(status="GO", caution=["wind_speed < 10"], plan_margin=0.05)),
    dict(id="P04", group="pending", title="Plan longer than the minimum: DELAY proposes a start that only fits the minimum",
         why="The technician plans 2 h (minimum 1 h). Wind 12 at 07:20 breaks the 2 h plan. The engine proposes 06:10 "
             "(first start after the plan with 1 h clean) and latest start 06:20, both computed with the 1 h minimum, "
             "so a 2 h job started there would still cross 07:20. Also 06:00 itself is never offered.",
         pack=pack({"wind_speed": {"07:20": 12.0}}), start="06:00", plan_hours=2,
         expect=dict(status="DELAY", earliest_start="06:10", window=("06:00", "07:20"), latest_start="06:20")),
    dict(id="P05", group="pending", title="Data ends before the 24 h horizon: evaluated on what there is, horizon_h still says 24",
         why="The pack has 8 h. With the default 24 h horizon the engine silently uses only those 8 h "
             "and reports horizon_h = 24. Only if the TASK itself does not fit does it say NO_DATA (R12).",
         pack=pack({"wind_speed": {("06:00", "13:00"): 14.0}}), start="06:00",
         expect=dict(status="DELAY", earliest_start="13:00", horizon_h=24, window=("13:00", "14:00"))),
]


# ------------------------------------------------------------------------------------------------ running them
def frame(p):
    idx = pd.date_range(p["t0"], periods=p["n"], freq=f"{p['step_min']}min")
    return pd.DataFrame({k: pd.Series(v, dtype="float").values for k, v in p["series"].items()}, index=idx)


def task_obj(d):
    return engine.Task(d["id"], d["min_hours"], [engine.Rule(**r) for r in d["rules"]], {})


def run_python(c):
    return engine.assess(frame(c["pack"]), task_obj(TASK), pd.Timestamp(t(c["start"])),
                         plan_hours=c.get("plan_hours"), horizon_h=c.get("horizon_h", 24))


def run_js(cases):
    return run_js_raw([{"pack": c["pack"], "task": TASK, "start": t(c["start"]),
                        "horizon_h": c.get("horizon_h"), "plan_hours": c.get("plan_hours")} for c in cases])


def run_js_raw(payload):
    """[{pack, task, start (ISO), horizon_h, plan_hours}] -> JS engine results (one node call for all)."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
    try:
        out = subprocess.check_output(["node", os.path.join(ROOT, "tests", "engine_cases_run.js"), f.name])
    finally:
        os.unlink(f.name)
    return json.loads(out)


def norm(o):
    if isinstance(o, float):
        return None if o != o else round(o, 6)          # NaN -> None, like JSON null
    if isinstance(o, dict):
        return {k: norm(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [norm(v) for v in o]
    return o


def check(res, exp):
    """List of differences between an engine result and the expected values of a case."""
    errs = []
    for k, v in exp.items():
        got = res.get(k)
        if k in ("window",) and v is not None:
            v = [t(v[0]), t(v[1])]
        elif k == "windows":
            v = [[t(a), t(b)] for a, b in v]
        elif k in ("latest_start", "earliest_start"):
            v = t(v)
        elif k == "hazards":
            got = [{x: h[x] for x in ("rule", "from", "to", "minutes", "worst")} for h in res.get("hazards_in_plan", [])]
            v = [dict(h, **{"from": t(h["from"]), "to": t(h["to"])}) for h in v]
        if norm(got) != norm(v):
            errs.append(f"{k}: expected {v}, got {got}")
    return errs


def run_all(verbose=True):
    js = run_js(CASES)
    failures = []
    for c, r_js in zip(CASES, js):
        r_py = run_python(c)
        problems = [f"python {e}" for e in check(r_py, c["expect"])] + [f"js {e}" for e in check(r_js, c["expect"])]
        keys = sorted(k for k in set(r_py) | set(r_js) if norm(r_py.get(k)) != norm(r_js.get(k)))
        known, label = c.get("known_diff"), None
        if known and keys == sorted(known["keys"]):
            label = "KNOWN"                         # documented divergence: reported, does not fail the run
        elif known and not keys:
            label = "FIXED"                         # the bug is gone: remove known_diff from this case
        elif keys:
            problems.append("python and js differ in: " + ", ".join(keys))
        if verbose:
            tag = "FAIL" if problems else (label or "OK  ")
            print(f"{tag:<6}{c['id']} [{c['group']}] {c['title']} -> {r_py.get('status')}")
            for p in problems:
                print("       ", p)
            if label == "KNOWN":
                print("       ", known["note"])
            if label == "FIXED":
                print("        engines now agree: remove 'known_diff' from this case")
        if problems:
            failures.append((c["id"], problems))
    return failures


def test_engine_cases():
    failures = run_all(verbose=False)
    assert not failures, json.dumps(failures, indent=1)


if __name__ == "__main__":
    f = run_all()
    rules = sum(c["group"] == "rule" for c in CASES)
    print(f"\n{len(CASES)} cases ({rules} rule, {len(CASES) - rules} pending) x 2 engines: "
          + ("all OK" if not f else f"{len(f)} FAILED"))
    sys.exit(1 if f else 0)

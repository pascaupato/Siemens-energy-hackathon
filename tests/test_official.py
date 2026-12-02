"""Official challenge setup (HackSTEM challenge details, 2 Dec). Run: python3 tests/test_official.py
1 thresholds.csv == the tables in the document · 2 the 12 scenarios (sites, dates, +5/+1 days) · 3 every window inside 08–17 UTC
4 Python engine == JS engine on all 12 official packs (same parity grid as test_parity) · 5 the official answers file is current."""
import csv, json, os, subprocess, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import old_engine as engine
from tests.test_parity import frame, tasks, norm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The document's tables, typed by hand: (variable, operator, limit) per task + required window (h)
DOC = {
    "site_access":        (9, [("wind_speed", "<=", 15), ("wind_gust", "<=", 20), ("lightning", "<", 75), ("precipitation", "<", 2), ("blade_ice", "<=", 0), ("temperature", "<", 32), ("temperature", ">", -10), ("humidity", "<", 99)]),
    "major_corrective":   (5, [("wind_speed", "<=", 12), ("wind_gust", "<=", 15), ("lightning", "<", 25), ("precipitation", "<", 1), ("blade_ice", "<=", 0), ("temperature", "<", 32), ("temperature", ">", -5), ("humidity", "<", 95)]),
    "crane":              (4, [("wind_speed", "<=", 11), ("wind_gust", "<=", 12), ("lightning", "<", 25), ("precipitation", "<", 0.5), ("blade_ice", "<=", 0), ("temperature", "<", 32), ("temperature", ">", -5), ("humidity", "<", 95)]),
    "blade_replacement":  (5, [("wind_speed", "<=", 11), ("wind_gust", "<=", 12), ("lightning", "<", 25), ("precipitation", "<", 0.5), ("blade_ice", "<=", 0), ("temperature", "<", 30), ("temperature", ">", -5), ("humidity", "<", 92)]),
    "blade_delamination": (3, [("wind_speed", "<=", 11), ("wind_gust", "<=", 12), ("lightning", "<", 25), ("precipitation", "<", 0.5), ("blade_ice", "<=", 0), ("temperature", "<", 30), ("temperature", ">", -7), ("humidity", "<", 92)]),
    "inspection":         (2, [("wind_speed", "<=", 15), ("wind_gust", "<=", 20), ("lightning", "<", 75), ("precipitation", "<", 2), ("blade_ice", "<=", 0), ("temperature", "<", 32), ("temperature", ">", -10), ("humidity", "<", 95)]),
}
SCEN = {  # n: task, site, (lat, lon), attempts, role
    1: ("major_corrective", "Suderdeich", (54.2, 8.9), ("2025-01-02", "2025-10-10"), "manager"),
    2: ("crane", "Suderdeich", (54.2, 8.9), ("2025-02-22", "2025-12-20"), "manager"),
    3: ("site_access", "Schonwohld", (54.3, 10.0), ("2025-01-10", "2025-10-08"), "manager"),
    4: ("blade_delamination", "Schonwohld", (54.3, 10.0), ("2025-03-16", "2025-07-16"), "technician"),
    5: ("blade_replacement", "Natenstedt", (52.8, 8.5), ("2025-04-01", "2025-06-28"), "technician"),
    6: ("inspection", "Leiferde", (52.2, 10.5), ("2025-01-09", "2025-03-27"), "technician"),
}
PACKS = os.path.join(ROOT, "app", "packs")
results = []


def check(name, fn):
    try:
        fn(); results.append(True); print("ok  ", name)
    except AssertionError as e:
        results.append(False); print("FAIL", name, "—", e)


def t_thresholds():
    got = {}
    for r in csv.DictReader(open(os.path.join(ROOT, "config", "thresholds.csv"))):
        got.setdefault(r["task"], [float(r["min_window_h"]), []])[1].append((r["variable"], r["operator"], float(r["limit"])))
    assert set(got) == set(DOC), f"tasks {set(got) ^ set(DOC)}"
    for tid, (h, rules) in DOC.items():
        assert got[tid][0] == h, f"{tid} window {got[tid][0]} != {h}"
        assert sorted(got[tid][1]) == sorted((v, o, float(l)) for v, o, l in rules), f"{tid}: {sorted(got[tid][1])}"


def t_scenarios():
    idx = json.load(open(os.path.join(PACKS, "index.json")))["scenarios"]
    assert len(idx) == 12, len(idx)
    for sc in idx:
        task, site, (lat, lon), att, role = SCEN[sc["n"]]
        p = json.load(open(os.path.join(PACKS, sc["id"] + ".json")))
        assert sc["task"] == task and sc["site"] == site and sc["role"] == role, sc
        assert (p["site"]["lat"], p["site"]["lon"]) == (lat, lon), p["site"]
        d0 = pd.Timestamp(att[sc["attempt"] - 1], tz="UTC")
        assert pd.Timestamp(sc["date_ini"]) == d0, sc
        assert pd.Timestamp(sc["date_end"]) == d0 + pd.Timedelta(days=5 if role == "manager" else 1), sc
        # the pack covers the whole official period
        t0 = pd.Timestamp(p["t0"]); tN = t0 + pd.Timedelta(minutes=10 * (p["n"] - 1))
        assert t0 <= d0 and tN >= pd.Timestamp(sc["date_end"]) - pd.Timedelta(minutes=10), (sc["id"], t0, tN)
        assert p["site"]["grid"] and p["site"]["grid"]["lat"] is not None, "no API data"
        # official variables: 100 m wind, r_100m, single blade ice, all present
        for v in ("wind_speed", "wind_gust", "lightning", "precipitation", "blade_ice", "temperature", "humidity", "work_hours"):
            assert v in p["series"], (sc["id"], v)


def t_working_hours():
    for f in sorted(os.listdir(PACKS)):
        if f == "index.json":
            continue
        p = json.load(open(os.path.join(PACKS, f)))
        idx = pd.date_range(p["t0"], periods=p["n"], freq="10min")
        assert all((v == 1.0) == (8 <= t.hour < 17) for t, v in zip(idx, p["series"]["work_hours"])), f
        assert all(any(r["variable"] == "work_hours" for r in t["rules"]) for t in p["tasks"].values()), f
    for r in json.load(open(os.path.join(ROOT, "tests", "official_results.json"))):
        for a, b in r["windows"]:
            s = pd.Timestamp(a); e = pd.Timestamp(a[:11] + b)
            assert s.hour >= 8 and (e.hour < 17 or (e.hour == 17 and e.minute == 0)), (r["id"], a, b)


def t_parity_official():
    for f in sorted(os.listdir(PACKS)):
        if f == "index.json":
            continue
        path = os.path.join(PACKS, f)
        pack = json.load(open(path))
        js = json.loads(subprocess.check_output(["node", os.path.join(ROOT, "tests", "parity_cases.js"), path]))
        df, ts = frame(pack), tasks(pack)
        t0 = pd.Timestamp(pack["now"])
        py = []
        for tid, t in ts.items():
            for h in range(0, 7 * 24, 5):
                for ph in (None, t.min_hours + 1):
                    py.append(engine.assess(df, t, t0 + pd.Timedelta(hours=h, minutes=10 * (h % 3)), plan_hours=ph))
        assert len(py) == len(js["assess"]), f
        bad = [i for i, (a, b) in enumerate(zip(py, js["assess"])) if norm(a) != norm(b)]
        assert not bad, f"{f}: {len(bad)} plans differ, first {bad[0]}"


def t_results_current():
    before = open(os.path.join(ROOT, "tests", "official_results.json")).read()
    subprocess.check_output(["node", os.path.join(ROOT, "tests", "official_results.js")])
    assert open(os.path.join(ROOT, "tests", "official_results.json")).read() == before, "official_results.json was stale (regenerated now)"


check("thresholds.csv == document tables (6 tasks, 48 rules, windows)", t_thresholds)
check("12 official scenarios: sites, coordinates, dates, +5 d manager / +1 d technician, API data present", t_scenarios)
check("working hours 08–17 UTC: series, rule in every task, no window outside", t_working_hours)
check("Python engine == JS engine on the 12 official packs", t_parity_official)
check("tests/official_results.json matches the packs", t_results_current)
ok = sum(results)
print(f"official setup {ok}/{len(results)}")
sys.exit(0 if ok == len(results) else 1)

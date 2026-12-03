"""Every official scenario (app/packs/index.json) can be picked in Settings and maps to a valid site + now.
python3 tests/test_scenarios.py"""
import json, os
from datetime import datetime, timedelta
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
idx = json.load(open(P("app", "packs", "index.json"), encoding="utf-8"))
sites = {k.lower() for k in json.load(open(P("config", "scenarios.json"), encoding="utf-8"))["sites"]}
jobs = {f[:-5] for f in os.listdir(P("config", "jobs")) if f.endswith(".json") and not f.startswith("_")}
iso = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
scs, ids = idx["scenarios"], set()
assert len(scs) == 12, len(scs)
for x in scs:
    assert x["id"] not in ids, x["id"]; ids.add(x["id"])
    pk = json.load(open(P("app", "packs", x["id"] + ".json"), encoding="utf-8"))
    assert x["site"].lower() in sites and pk["site"]["name"].lower() == x["site"].lower(), (x["id"], x["site"])
    assert x["task"] in jobs and x["task"] in pk["tasks"] and x["role"] in ("technician", "manager"), x
    t0, n, step = iso(pk["t0"]), pk["n"], timedelta(minutes=pk["step_min"])
    now = iso(pk["now"])
    assert t0 <= now < t0 + n * step, (x["id"], "now outside the pack's data")
    assert iso(x["date_ini"]) < iso(x["date_end"]) <= t0 + n * step + timedelta(days=1), (x["id"], "period outside the data")
    assert all(len(v) == n for v in pk["series"].values()), x["id"]
    for lang in ("en", "es", "de"):
        assert pk["tasks"][x["task"]]["name"][lang], (x["id"], lang)   # the name Settings shows
tech = [x for x in scs if x["role"] == "technician"]
assert tech and idx.get("default") in ids
print(f"scenarios: {len(scs)} selectable ({len(tech)} for technicians), each pack = valid site + now inside its data, names in EN/ES/DE")

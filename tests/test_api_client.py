"""app/api.js (the phone's stored-row verdict) == core/checker.verdict on the 12 official packs, 24 h and 120 h,
plus the client's online/offline behaviour (tests/test_api_client.js, fake fetch, no network).
Run: python3 tests/test_api_client.py"""
import glob, json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np
from core import checker, consumer, engine, logic_engine as le

PACKS = sorted(glob.glob(os.path.join(ROOT, "app", "packs", "*_[12].json")))


def cases(stride=7):
    """The exact ROW the server sends (Checker.row) and the server's verdict (checker.verdict) at every stride-th column."""
    out = []
    for path in PACKS:
        pack = json.load(open(path))
        solver = engine.LogicSolver(consumer.Consumer(consumer.pack_source(pack)), 0, 0, le.jobs_from_pack(pack),
                                    start=pack["t0"], steps=pack["n"], align_day=False)
        chk = checker.Checker(solver)
        for H in (24, 120):
            for job in chk.jobs:
                row = chk.row(job)
                srow = np.array([c == "1" for c in row["starts"]])
                vs = [checker.verdict(srow, c, row["need_steps"], H * 6, solver.n_data) for c in range(0, row["n"], stride)]
                out.append({**row, "H": H, "stride": stride, "want": [v[0] for v in vs], "next": [v[1] for v in vs],
                            "id": f"{os.path.basename(path)}:{job}:{H}", "pack": path})
    return out


def main():
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(cases(), f)
    r = subprocess.run(["node", os.path.join(ROOT, "tests", "test_api_client.js"), f.name], capture_output=True, text=True)
    os.unlink(f.name)
    sys.stdout.write(r.stdout); sys.stderr.write(r.stderr)
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()

"""app/api.js (the phone's stored-row verdict) == core/checker.decide on the 12 official packs, 24 h and 120 h,
plus the client's online/offline behaviour (tests/test_api_client.js, fake fetch, no network).
Run: python3 tests/test_api_client.py"""
import glob, json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import checker, consumer, engine, logic_engine as le

PACKS = sorted(glob.glob(os.path.join(ROOT, "app", "packs", "*_[12].json")))


def cases(stride=7):
    out = []
    for path in PACKS:
        pack = json.load(open(path))
        eng = engine.Engine(consumer.Consumer(consumer.pack_source(pack)), le.jobs_from_pack(pack))
        a = le.step_index(pack["t0"])
        m = eng.run(0, 0, pack["t0"], le.step_time(a + pack["n"]))
        S, nd = m.starts(), m.n_data if m.n_data is not None else m.ok.shape[1]
        for H in (24, 120):
            d = checker.decide(m, horizon_h=H)
            for j, job in enumerate(m.jobs):
                row = "".join("1" if S[j, c] else "0" for c in range(S.shape[1]))
                want = ["GO" if d.go[j, c] else "DELAY" if d.delay[j, c] else "NO_GO" if d.no_go[j, c] else "NO_DATA"
                        for c in range(0, S.shape[1], stride)]
                nxt = [int(d.next_start[j, c]) for c in range(0, S.shape[1], stride)]
                out.append({"t0": le.step_time(m.k0).isoformat(), "step_min": 10, "starts": row, "need_steps": job.need,
                            "min_hours": job.min_hours, "data_until": le.step_time(m.k0 + nd).isoformat(), "H": H, "stride": stride, "want": want, "next": nxt, "id": f"{os.path.basename(path)}:{job.id}:{H}",
                            "pack": path, "job": job.id})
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

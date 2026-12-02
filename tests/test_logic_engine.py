"""consumer -> engine -> checker  ==  old_engine (assess) on the 12 official packs, plus the consumer cache.
Run: python3 tests/test_logic_engine.py"""
import glob, json, os, random, sys, time
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import checker, consumer, engine, logic_engine as le, old_engine

PACKS = sorted(glob.glob(os.path.join(ROOT, "app", "packs", "*_[12].json")))


def frame(pack):
    idx = pd.date_range(pack["t0"], periods=pack["n"], freq=f"{pack['step_min']}min")
    return pd.DataFrame({k: pd.to_numeric(pd.Series(v, dtype="float")).values for k, v in pack["series"].items()}, index=idx)


def setup(pack):
    eng = engine.Engine(consumer.Consumer(consumer.pack_source(pack)), le.jobs_from_pack(pack))
    a = le.step_index(pack["t0"])
    return eng, a, le.step_time(a + pack["n"])


def test_matrices_and_work_hours():
    """OK and S equal old_engine.step_ok / feasible_starts; the consumer's work_hours equals the pack's."""
    cells = 0
    for path in PACKS:
        pack = json.load(open(path))
        df = frame(pack)
        eng, a, b = setup(pack)
        blk = eng.consumer.get(0, 0, pack["t0"], b)
        assert (blk.series["work_hours"] == np.array(pack["series"]["work_hours"], float)).all(), path
        m = engine.matrix(eng.jobs, blk)
        S = m.starts()
        for j, job in enumerate(eng.jobs):
            t = old_engine.Task(job.id, job.min_hours, [old_engine.Rule(l.variable, l.op, l.limit) for l in job.literals])
            ok = old_engine.step_ok(old_engine.margins(df, t))
            assert (m.ok[j] == ok).all() and (S[j] == old_engine.feasible_starts(ok, job.need)).all(), (path, job.id)
            cells += ok.size
    return cells


def test_checker_vs_assess(stride=23):
    """GO / DELAY / NO-GO / NO_DATA per cell = old_engine.assess(...).status, technician 24 h and manager 120 h."""
    n = 0
    for path in PACKS:
        pack = json.load(open(path))
        df = frame(pack)
        eng, a, b = setup(pack)
        m = eng.run(0, 0, pack["t0"], b)
        for H in (24, 120):
            d = checker.decide(m, horizon_h=H)
            assert not (d.go & d.delay).any() and not (d.go & d.no_go).any() and not (d.delay & d.no_go).any()
            for j, job in enumerate(eng.jobs):
                t = old_engine.Task(job.id, job.min_hours, [old_engine.Rule(l.variable, l.op, l.limit) for l in job.literals])
                for c in range(0, m.ok.shape[1], stride):
                    st = old_engine.assess(df, t, le.step_time(a + c), horizon_h=H)["status"]
                    got = "GO" if d.go[j, c] else "DELAY" if d.delay[j, c] else "NO_GO" if d.no_go[j, c] else "NO_DATA"
                    assert got == st, (path, job.id, H, c, got, st)
                    n += 1
    return n


def test_consumer_cache():
    """Overlapping requests fetch only the missing steps and return exactly what a fresh fetch returns."""
    pack = json.load(open(os.path.join(ROOT, "app", "packs", "major_corrective_1.json")))
    src = consumer.pack_source(pack)
    a0 = le.step_index(pack["t0"])
    T = lambda k: le.step_time(a0 + k)
    c = consumer.Consumer(src)
    c.get(1, 2, T(100), T(300)); assert c.fetched_steps == 200
    c.get(1, 2, T(150), T(250)); assert c.fetched_steps == 200      # inside: no fetch
    c.get(1, 2, T(250), T(400)); assert c.fetched_steps == 300      # right +100
    c.get(1, 2, T(50), T(120));  assert c.fetched_steps == 350      # left +50
    rnd = random.Random(7)
    for _ in range(200):
        x = rnd.randrange(0, 700); y = rnd.randrange(x + 1, 721)
        got, ref = c.get(1, 2, T(x), T(y)), consumer.Consumer(src).get(1, 2, T(x), T(y))
        assert got.k0 == ref.k0 and set(got.series) == set(ref.series)
        for v in ref.series:
            assert np.array_equal(got.series[v], ref.series[v], equal_nan=True), v
    assert c.evict(T(719)) == [] and c.evict(T(721)) == [(1.0, 2.0)]


def test_checker_check():
    """Checker.check(job) = old_engine.assess (status, earliest start) and reuses its matrices for later checks."""
    n = 0
    for path in PACKS[::3]:
        pack = json.load(open(path))
        df = frame(pack)
        eng, a, b = setup(pack)
        c = checker.Checker(eng)
        for job in eng.jobs:
            t = old_engine.Task(job.id, job.min_hours, [old_engine.Rule(l.variable, l.op, l.limit) for l in job.literals])
            for col in range(0, pack["n"] - job.need, 37):
                ref = old_engine.assess(df, t, le.step_time(a + col), horizon_h=24)
                got = c.check(job.id, 0, 0, le.step_time(a + col), horizon_h=24)
                assert got["status"] == ref["status"], (path, job.id, col, got["status"], ref["status"])
                if ref["status"] == "DELAY":
                    assert pd.Timestamp(got["earliest_start"]) == pd.Timestamp(ref["earliest_start"])
                    assert any(pd.Timestamp(w["start"]) <= pd.Timestamp(ref["earliest_start"]) < pd.Timestamp(w["end"])
                               for w in got["windows"])
                n += 1
        before, fetched = c.builds, eng.consumer.fetched_steps
        for job in eng.jobs:                      # inside what is already built: no rebuild, no new data
            c.check(job.id, 0, 0, le.step_time(a + 5), horizon_h=24)
        assert c.builds == before and eng.consumer.fetched_steps == fetched
    return n


def test_timing():
    pack = json.load(open(os.path.join(ROOT, "app", "packs", "major_corrective_1.json")))
    eng, a, b = setup(pack)
    eng.consumer.get(0, 0, pack["t0"], b)
    t = time.perf_counter()
    for _ in range(50):
        checker.decide(eng.run(0, 0, pack["t0"], b), horizon_h=120)
    return (time.perf_counter() - t) / 50 * 1000


if __name__ == "__main__":
    cells = test_matrices_and_work_hours()
    n = test_checker_vs_assess(int(sys.argv[1]) if len(sys.argv) > 1 else 23)   # 5 = dense check (~1 min)
    test_consumer_cache()
    k = test_checker_check()
    ms = test_timing()
    print(f"consumer→engine→checker = old_engine on {len(PACKS)} packs: {cells} matrix cells, {n} verdicts (24 h + 120 h) · "
          f"consumer cache OK (200 random ranges) · checker.check {k} = assess · 5-day GO/DELAY/NO-GO matrices, 6 jobs: {ms:.1f} ms")

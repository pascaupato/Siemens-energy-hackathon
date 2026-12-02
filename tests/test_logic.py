"""Logic engine (core/logic.py) = reference engine (core/engine.py) on the 12 official packs, plus the incremental cache.
Run: python3 tests/test_logic.py"""
import glob, json, os, random, sys, time
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core import engine, logic

PACKS = sorted(glob.glob(os.path.join(ROOT, "app", "packs", "*_[12].json")))


def frame(pack):
    idx = pd.date_range(pack["t0"], periods=pack["n"], freq=f"{pack['step_min']}min")
    return pd.DataFrame({k: pd.to_numeric(pd.Series(v, dtype="float")).values for k, v in pack["series"].items()}, index=idx)


def test_same_as_engine():
    """OK matrix and feasible starts are identical to engine.step_ok / engine.feasible_starts, every job, every step."""
    cells = 0
    for path in PACKS:
        pack = json.load(open(path))
        df, jobs = frame(pack), logic.jobs_from_pack(pack)
        a = logic.step_index(pack["t0"])
        m = logic.MatrixCache(jobs, lambda s: logic.series_from_pack(pack)).get("x", pack["t0"], logic.step_time(a + pack["n"]))
        S = m.starts()
        for j, job in enumerate(jobs):
            t = engine.Task(job.id, job.min_hours, [engine.Rule(l.variable, l.op, l.limit) for l in job.literals])
            ok = engine.step_ok(engine.margins(df, t))
            assert (m.ok[j] == ok).all(), (path, job.id)
            assert (S[j] == engine.feasible_starts(ok, job.need)).all(), (path, job.id)
            cells += ok.size
    return cells


def test_cache():
    """Overlapping requests give exactly the matrix of a fresh computation and evaluate only new columns."""
    pack = json.load(open(os.path.join(ROOT, "app", "packs", "major_corrective_1.json")))
    jobs, src = logic.jobs_from_pack(pack), logic.series_from_pack(pack)
    a0 = logic.step_index(pack["t0"])
    T = lambda k: logic.step_time(a0 + k)
    cache = logic.MatrixCache(jobs, lambda s: src)
    cache.get("sud", T(100), T(300))
    assert cache.evaluated_cols == 200
    cache.get("sud", T(150), T(250))                       # inside: nothing new
    assert cache.evaluated_cols == 200
    cache.get("sud", T(250), T(400))                       # extends right by 100
    assert cache.evaluated_cols == 300
    cache.get("sud", T(50), T(120))                        # extends left by 50
    assert cache.evaluated_cols == 350
    rnd = random.Random(7)
    for _ in range(200):                                   # random overlapping windows = fresh result
        x = rnd.randrange(0, 700); y = rnd.randrange(x + 1, 721)
        got = cache.get("sud", T(x), T(y))
        ref = logic.MatrixCache(jobs, lambda s: src).get("sud", T(x), T(y))
        assert got.k0 == ref.k0 and (got.ok == ref.ok).all() and (got.starts() == ref.starts()).all()
    assert cache.evict(T(719)) == []                       # last column (720) still ahead of now
    assert cache.evict(T(721)) == ["sud"]                  # now past the last column: dropped


def test_timing():
    pack = json.load(open(os.path.join(ROOT, "app", "packs", "major_corrective_1.json")))
    jobs, src = logic.jobs_from_pack(pack), logic.series_from_pack(pack)
    a = logic.step_index(pack["t0"])
    t = time.perf_counter()
    for _ in range(100):
        logic.MatrixCache(jobs, lambda s: src).get("x", logic.step_time(a), logic.step_time(a + 721))
    return (time.perf_counter() - t) / 100 * 1000


if __name__ == "__main__":
    cells = test_same_as_engine()
    test_cache()
    ms = test_timing()
    print(f"logic engine = core/engine.py on {len(PACKS)} packs ({cells} job x step cells) · cache OK (200 random ranges) · "
          f"full 5-day matrix, 6 jobs: {ms:.2f} ms")

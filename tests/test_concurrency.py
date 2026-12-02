"""python3 tests/test_concurrency.py — the shared solver/checker/sites under many threads (no network, no server).

What must hold when every request thread shares one LogicSolver + one Checker per site:
  1. parallel refresh / can_start / row / check give exactly the single-threaded answers
  2. coalescing: N threads asking for the same row at once recompute it once or twice, not N times
  3. rows of different jobs update in parallel (one row's slow update does not block another row)
  4. a window move (new day) during refreshes never leaves a row derived for the wrong window
  5. Sites creates one solver/checker per site even when many threads ask at once
The threaded HTTP server is tested end to end in tests/test_server.py (t_parallel_requests).
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np

from core import checker as C, consumer, engine
from core.sites import Sites

PACK = json.load(open(os.path.join(ROOT, "app", "packs", "crane_1.json")))
LAT, LON = PACK["site"]["lat"], PACK["site"]["lon"]
NOW = "2025-02-22T06:00:00Z"


def slow(src, delay):
    calls = {"n": 0}
    lock = threading.Lock()

    def get(lat, lon, a, b):
        with lock:
            calls["n"] += 1
        time.sleep(delay)
        return src(lat, lon, a, b)
    return get, calls


def make(delay=0.0, days=5):
    src, calls = slow(consumer.pack_source(PACK), delay)
    cons = consumer.Consumer(src)
    solver = engine.LogicSolver(cons, LAT, LON, start=NOW, days=days)
    return C.Checker(solver), cons, calls


def test_parallel_equals_serial():
    ref, _, _ = make()
    ref.refresh()
    times = [f"2025-02-22T{h:02d}:{m:02d}:00Z" for h in range(6, 18) for m in (0, 30)]
    want_cells = {(j, t): ref.can_start(j, t) for j in ref.jobs for t in times}
    want_rows = {j: ref.row(j)["starts"] for j in ref.jobs}
    want_checks = {(j, t): ref.check(j, t)["status"] for j in ref.jobs for t in times[::4]}

    chk, _, _ = make()
    work = []
    for i in range(4):
        for j in chk.jobs:
            work.append(("refresh", j, None))
            work += [("cell", j, t) for t in times]
            work += [("check", j, t) for t in times[::4]]
            work.append(("row", j, None))
    rng = np.random.default_rng(7)
    rng.shuffle(work)

    def run(w):
        op, j, t = w
        if op == "refresh":
            chk.refresh(j)
            return None
        if op == "cell":
            chk.ensure(j)
            return ("cell", j, t, chk.can_start(j, t))
        if op == "check":
            return ("check", j, t, chk.check(j, t)["status"])
        return ("row", j, None, chk.row(j)["starts"])

    with ThreadPoolExecutor(16) as ex:
        out = [r for r in ex.map(run, work) if r]
    for op, j, t, v in out:
        want = want_cells[(j, t)] if op == "cell" else want_checks[(j, t)] if op == "check" else want_rows[j]
        assert v == want, (op, j, t, v, want)
    return len(out)


def test_coalescing():
    chk, _, calls = make(delay=0.15)
    chk.refresh("inspection")                        # warm the consumer cache: later updates do not fetch
    before = chk.solver.counts["crane"]
    barrier = threading.Barrier(12)

    def ask():
        barrier.wait()
        chk.refresh("crane")
    ts = [threading.Thread(target=ask) for _ in range(12)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    n = chk.solver.counts["crane"] - before
    assert 1 <= n <= 2, f"12 simultaneous refreshes of one row recomputed it {n} times"
    assert chk.solver.counts["inspection"] == 1, "other rows untouched"
    return n


def test_rows_in_parallel():
    """While one thread holds row A's lock (slow), another thread updates and reads row B."""
    chk, _, _ = make()
    chk.refresh()
    a = chk.solver.index("crane")
    done = threading.Event()
    with chk.solver.row_locks[a]:                    # simulate a slow update of the crane row
        t = threading.Thread(target=lambda: (chk.refresh("inspection"), chk.row("inspection"),
                                             chk.can_start("inspection", "2025-02-22T09:00:00Z"), done.set()))
        t.start()
        assert done.wait(5), "row B blocked by row A's lock"
    t.join()


def test_window_move_during_refresh():
    chk, _, _ = make(delay=0.02, days=3)
    chk.refresh()
    days = ["2025-02-22T06:00:00Z", "2025-02-23T06:00:00Z"]
    stop = time.time() + 1.5

    def mover():
        i = 0
        while time.time() < stop:
            chk.solver.advance(days[i % 2])
            i += 1
            time.sleep(0.01)

    def refresher(job):
        while time.time() < stop:
            chk.refresh(job)

    ts = [threading.Thread(target=mover)] + [threading.Thread(target=refresher, args=(j,)) for j in chk.jobs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    chk.refresh()                                     # settle on whatever window the solver ended on
    for j in chk.jobs:
        i = chk.solver.index(j)
        assert chk.row_k0[i] == chk.solver.k0 == chk.k0, j
        want = C.starts_row(chk.solver.row(j), chk.need(j))
        assert np.array_equal(chk._srow(i), want), f"S[{j}] does not match its OK row after window moves"


def test_sites_created_once():
    ss = Sites(source=consumer.pack_source(PACK), sites={"a": {"name": "A", "lat": LAT, "lon": LON},
                                                         "b": {"name": "B", "lat": LAT, "lon": LON}}, days=2)
    barrier = threading.Barrier(20)

    def get(i):
        barrier.wait()
        return ss.checker("a" if i % 2 else "B", NOW)
    with ThreadPoolExecutor(20) as ex:
        got = list(ex.map(get, range(20)))
    assert len({id(c) for c in got}) == 2, "one checker per site"
    assert ss.checker("A") is got[1] and ss.checker("b") is got[0]


def test_sites_basics():
    ss = Sites(source=consumer.pack_source(PACK), sites={"suderdeich": {"name": "Suderdeich", "lat": LAT, "lon": LON}},
               days=2)
    assert ss.key(None) == "suderdeich" and ss.info("SUDERDEICH")["name"] == "Suderdeich"
    for bad in ("madrid",):
        try:
            ss.key(bad)
            raise AssertionError("unknown site accepted")
        except KeyError:
            pass
    assert Sites.now("2025-02-22T08:07:00Z").startswith("2025-02-22T08:00")
    try:
        Sites.now("nope")
        raise AssertionError("bad now accepted")
    except ValueError:
        pass
    c = ss.checker(None, NOW)
    assert c.k0 == engine.day_start(NOW) and c.solver.n == 2 * 144
    c.refresh("crane")
    assert ss.checker(None, "2025-02-23T06:00:00Z").solver.k0 == engine.day_start("2025-02-23T06:00:00Z"), "advance"
    os.environ["FSA_OFFLINE"] = "1"
    try:
        off = Sites(days=1)                                  # real config/scenarios.json + app/packs, no API
        r = off.checker("suderdeich", "2025-02-22T06:00:00Z")
        r.refresh("crane")
        assert r.can_start("crane", "2025-02-22T08:30:00Z") is True
    finally:
        os.environ.pop("FSA_OFFLINE")


if __name__ == "__main__":
    t = time.time()
    n = test_parallel_equals_serial()
    k = test_coalescing()
    test_rows_in_parallel()
    test_window_move_during_refresh()
    test_sites_created_once()
    test_sites_basics()
    print(f"concurrency: {n} parallel reads = serial · 12 simultaneous refreshes -> {k} recompute(s) · rows independent · "
          f"window moves safe · one checker per site · sites OK ({time.time() - t:.1f} s)")

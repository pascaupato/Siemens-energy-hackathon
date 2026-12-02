"""consumer -> LogicSolver (OK matrix) -> Checker (S matrix, verdicts) == old_engine on the 12 official packs.
Run: python3 tests/test_logic_engine.py   Contract: docs/INTERFACES.md §3–§6."""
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
    """A solver over exactly the pack's steps, and its checker."""
    solver = engine.LogicSolver(consumer.Consumer(consumer.pack_source(pack)), 0, 0, le.jobs_from_pack(pack),
                                start=pack["t0"], steps=pack["n"], align_day=False)
    return solver, checker.Checker(solver), le.step_index(pack["t0"])


def old_task(job):
    return old_engine.Task(job.id, job.min_hours, [old_engine.Rule(l.variable, l.op, l.limit) for l in job.literals])


def test_solver_rows_and_work_hours():
    """Solver OK rows and checker S rows equal old_engine.step_ok / feasible_starts; work_hours equals the pack's."""
    cells = 0
    for path in PACKS:
        pack = json.load(open(path))
        df = frame(pack)
        solver, chk, a = setup(pack)
        blk = solver.consumer.get(0, 0, pack["t0"], le.step_time(a + pack["n"]))
        assert (blk.series["work_hours"] == np.array(pack["series"]["work_hours"], float)).all(), path
        chk.refresh()
        for j, job in enumerate(solver.jobs):
            ok = old_engine.step_ok(old_engine.margins(df, old_task(job)))
            assert (solver.ok[j] == ok).all() and (chk.S[j] == old_engine.feasible_starts(ok, job.need)).all(), (path, job.id)
            cells += ok.size
        assert (engine.matrix(solver.jobs, blk).ok == solver.ok).all()          # pure function = solver state
    return cells


def test_verdicts_vs_assess(stride=23):
    """verdict(S row, t) = old_engine.assess(...).status for every job, technician 24 h and manager 120 h."""
    n = 0
    for path in PACKS:
        pack = json.load(open(path))
        df = frame(pack)
        solver, chk, a = setup(pack)
        chk.refresh()
        for H in (24, 120):
            for j, job in enumerate(solver.jobs):
                t = old_task(job)
                for c in range(0, pack["n"], stride):
                    st = old_engine.assess(df, t, le.step_time(a + c), horizon_h=H)["status"]
                    got, _ = checker.verdict(chk.S[j], c, job.need, H * 6, solver.n_data)
                    assert got == st, (path, job.id, H, c, got, st)
                    n += 1
    return n


def test_check_and_cells():
    """Checker.check = assess (status, earliest start, the start inside a window); can_start = the S cell."""
    n = 0
    for path in PACKS[::3]:
        pack = json.load(open(path))
        df = frame(pack)
        solver, chk, a = setup(pack)
        for job in solver.jobs:
            for col in range(0, pack["n"] - job.need, 37):
                ref = old_engine.assess(df, old_task(job), le.step_time(a + col), horizon_h=24)
                got = chk.check(job.id, le.step_time(a + col), horizon_h=24)
                assert got["status"] == ref["status"], (path, job.id, col, got["status"], ref["status"])
                assert chk.can_start(job.id, le.step_time(a + col)) == (ref["status"] == "GO")
                if ref["status"] == "DELAY":
                    assert pd.Timestamp(got["earliest_start"]) == pd.Timestamp(ref["earliest_start"])
                    assert any(pd.Timestamp(w["start"]) <= pd.Timestamp(ref["earliest_start"]) < pd.Timestamp(w["end"])
                               for w in got["windows"])
                n += 1
        assert chk.can_start(solver.ids[0], le.step_time(a - 1)) is None              # outside the window
        assert chk.can_start(solver.ids[0], le.step_time(a + pack["n"] - 1)) is None  # the job doesn't fit before the end
    return n


def test_row_updates_only_touch_their_row():
    """refresh(job) recomputes ONE solver row and ONE S row; reads never recompute; refresh() does all."""
    pack = json.load(open(PACKS[0]))
    solver, chk, a = setup(pack)
    chk.refresh("crane")
    assert solver.row_updates == 1 and solver.updated["crane"] is not None
    assert all(solver.updated[j] is None for j in solver.ids if j != "crane")
    assert not solver.ok[solver.ids.index("inspection")].any()               # untouched row still empty
    before_ok, before_S = solver.ok.copy(), chk.S.copy()
    chk.refresh("inspection")
    changed = [j for j in solver.ids if (solver.ok[solver.index(j)] != before_ok[solver.index(j)]).any()
               or (chk.S[solver.index(j)] != before_S[solver.index(j)]).any()]
    assert changed in ([], ["inspection"]), changed
    for _ in range(5):                                                       # reads use the stored rows
        chk.row("crane"); chk.can_start("crane", pack["t0"]); chk.check("crane", pack["t0"])
    assert solver.row_updates == 2
    chk.refresh()
    assert solver.row_updates == 2 + len(solver.ids)
    r = chk.row("crane")
    assert len(r["starts"]) == r["n"] == pack["n"] and set(r["starts"]) <= {"0", "1"} and r["data_age_s"] is not None
    part = chk.row("crane", le.step_time(a + 100), le.step_time(a + 200))
    assert part["starts"] == r["starts"][100:200] and pd.Timestamp(part["t0"]) == le.step_time(a + 100)
    assert [x["job"] for x in chk.rows(["crane", "inspection"])] == ["crane", "inspection"]
    assert chk.ok_rows(["crane"])[0]["ok"] == checker.bits(solver.row("crane"))


def test_window_moves_with_the_day():
    """advance(now) moves the window to 00:00 UTC of the new day and marks every row stale."""
    pack = json.load(open(PACKS[0]))
    solver = engine.LogicSolver(consumer.Consumer(consumer.pack_source(pack)), 0, 0, le.jobs_from_pack(pack),
                                start="2025-02-22T13:20:00Z", days=2)
    assert solver.k0 == le.step_index("2025-02-22T00:00:00Z") and solver.n == 288
    chk = checker.Checker(solver)
    chk.refresh("crane")
    assert not solver.advance("2025-02-22T23:50:00Z")
    chk.refresh("crane", now="2025-02-23T00:10:00Z")
    assert solver.k0 == le.step_index("2025-02-23T00:00:00Z") and chk.k0 == solver.k0
    assert solver.updated["crane"] is not None and solver.updated["inspection"] is None


def test_verdict_cases():
    """Hand-made rows: every branch of verdict()."""
    S = np.array([0, 0, 1, 1, 0, 0, 0, 1, 0, 0], bool)
    assert checker.verdict(S, 2, 2, 6, 10) == ("GO", 2)
    assert checker.verdict(S, 0, 2, 6, 10) == ("DELAY", 2)
    assert checker.verdict(S, 4, 2, 6, 10) == ("DELAY", 7)          # t' = 7 <= 4 + 6 - 2
    assert checker.verdict(S, 4, 2, 4, 10) == ("NO_GO", -1)         # horizon too short: 7 > 4 + 4 - 2
    assert checker.verdict(S, 8, 3, 6, 10) == ("NO_DATA", -1)       # 8 + 3 > 10
    assert checker.verdict(S, -1, 2, 6, 10) == ("NO_DATA", -1)
    assert checker.verdict(S, 2, 2, 6, 3) == ("NO_DATA", -1)        # data ends at column 3
    assert list(checker.starts_row([1, 1, 1, 0, 1, 1], 2)) == [True, True, False, False, True, False]


def test_job_configs():
    """config/jobs/ (one file per job type) == config/thresholds.csv + tasks.json; working hours = the consumer's."""
    specs = le.job_specs(engine.JOBS_DIR)
    a, b = le.jobs_from_dir(engine.JOBS_DIR), le.jobs_from_config(os.path.join(ROOT, "config", "thresholds.csv"))
    assert [j.id for j in a] == [j.id for j in b]
    for x, y in zip(a, b):
        assert x.min_hours == y.min_hours and x.literals == y.literals, x.id
    tasks = json.load(open(os.path.join(ROOT, "config", "tasks.json")))
    for jid, s in specs.items():
        assert s["name"] == tasks[jid]["name"] and s["role"] == tasks[jid]["role"] and s.get("source"), jid
        assert tuple(s["working_hours_utc"]) == consumer.WORKDAY_UTC, jid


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


def test_fail_codes():
    """fail code "." exactly where OK; otherwise the named literal really fails there and every earlier one holds."""
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    checked = 0
    for path in PACKS:
        pack = json.load(open(path))
        solver, chk, _ = setup(pack)
        chk.refresh()
        blk = solver._block()
        r = solver.reasons(solver.ids, 0, solver.n, ["wind_speed"])
        for job in solver.jobs:
            f, ok = r["fail"][job.id], solver.row(job.id)
            assert len(f) == solver.n and all((c == ".") == bool(o) for c, o in zip(f, ok)), job.id
            for t in range(0, solver.n, 7):
                c = f[t]
                if c == ".":
                    continue
                i = next(k for k, lit in enumerate(job.literals) if not lit.eval(np.asarray(blk.series.get(lit.variable, np.full(blk.n, np.nan)), dtype=float)[t:t + 1])[0])
                lit = job.literals[i]
                x = blk.series.get(lit.variable)
                want = "?" if x is None or np.isnan(x[t]) else ("w" if lit.variable == "work_hours" else digits[i])
                assert c == want, (job.id, t, c, want)
                checked += 1
            vb = r["vars"][job.id]
            assert list(vb) == list(dict.fromkeys(l.variable for l in job.literals)), (job.id, list(vb))
            assert all(len(b) == solver.n and set(b) <= set("01?") for b in vb.values()), job.id
            # AND over the per-variable rows == OK row; "." <=> every variable "1"
            assert all((f[t] == ".") == all(b[t] == "1" for b in vb.values()) for t in range(solver.n)), job.id
            for t in range(0, solver.n, 7):            # the variable named by the fail code is "0" or "?" there
                c = f[t]
                if c not in ".w":
                    v = job.literals[digits.index(c)].variable if c != "?" else None
                    if v:
                        assert vb[v][t] == "0", (job.id, t, v, vb[v][t])
                if c == "w":
                    assert vb["work_hours"][t] == "0"
        w = r["weather"]["wind_speed"]
        assert len(w) == solver.n and all(v is None or isinstance(v, float) for v in w)
    sub = solver.reasons(["crane"], 10, 40)
    assert len(sub["fail"]["crane"]) == 30 and sub["fail"]["crane"] == r["fail"]["crane"][10:40]
    assert all(sub["vars"]["crane"][v] == r["vars"]["crane"][v][10:40] for v in r["vars"]["crane"])
    return checked


def test_timing():
    pack = json.load(open(os.path.join(ROOT, "app", "packs", "major_corrective_1.json")))
    solver, chk, a = setup(pack)
    chk.refresh()
    t = time.perf_counter()
    for _ in range(50):
        chk.refresh("crane")
    row_ms = (time.perf_counter() - t) / 50 * 1000
    t = time.perf_counter()
    for _ in range(20):
        chk.refresh()
    return row_ms, (time.perf_counter() - t) / 20 * 1000


if __name__ == "__main__":
    cells = test_solver_rows_and_work_hours()
    n = test_verdicts_vs_assess(int(sys.argv[1]) if len(sys.argv) > 1 else 23)   # 5 = dense check (~1 min)
    k = test_check_and_cells()
    test_row_updates_only_touch_their_row()
    test_window_moves_with_the_day()
    test_verdict_cases()
    test_job_configs()
    test_consumer_cache()
    nf = test_fail_codes()
    row_ms, all_ms = test_timing()
    print(f"solver→checker = old_engine on {len(PACKS)} packs: {cells} OK/S cells, {n} verdicts (24 h + 120 h) · "
          f"check + can_start {k} = assess · row refresh touches 1 row · window moves by day · config/jobs = thresholds.csv · "
          f"cache OK · {nf} fail codes = first failing literal, per-variable rows AND = OK · refresh 1 row {row_ms:.2f} ms, all 6 rows {all_ms:.2f} ms")

#!/usr/bin/env python3
"""
Visualizer for the logic solver (OK matrix), the checker (S matrix and the verdicts it gives) and the official
scenarios (matplotlib). Read-only: it uses only engine.LogicSolver and checker.Checker (docs/INTERFACES.md).

  python3 code_visualizer/visualizer.py logic   -from 22-02-2025 -to 26-02-2025 [-site suderdeich]
  python3 code_visualizer/visualizer.py checker -from 22-02-2025 -to 26-02-2025 [-job crane] [-horizon 24] [-site ...]
  python3 code_visualizer/visualizer.py checker -list                       # list the jobs
  python3 code_visualizer/visualizer.py job -job crane -at "22-02-2025 08:00" [-horizon 24] [-site ...]
                                         # one job: GO now? the DELAY options, and why each step fails
  python3 code_visualizer/visualizer.py scenario [-n crane_1]               # one scenario, or all of them
  python3 code_visualizer/visualizer.py scenario -list                      # list the scenarios

Dates: DD-MM-YYYY (UTC). "-to" is inclusive: the whole last day is drawn. Dates can also go without flags:
  visualizer.py logic 22-02-2025 26-02-2025
Data: the local packs (app/packs) when they cover the range, otherwise the organisers' API.
Images go to code_visualizer/out/ (path printed). Add -show to open a window.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from core import checker as chk, consumer, engine, logic_engine as le  # noqa: E402

OUT = os.path.join(HERE, "out")
COL = {"GO": "#2e9e5b", "DELAY": "#e0a526", "NO_GO": "#d64541", "NONE": "#d9d9d9", "OK": "#2e9e5b", "FAIL": "#d64541"}
DATE_HELP = ("Dates must be DD-MM-YYYY, for example 22-02-2025 (22 February 2025, UTC).\n"
             "Use: -from 22-02-2025 -to 26-02-2025   ('-to' includes that whole day).\n"
             "The organisers' data covers the year 2025.")


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(2)


def parse_date(s: str, what: str) -> datetime:
    try:
        return datetime.strptime(s.strip(), "%d-%m-%Y").replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        die(f"Bad {what} date: {s!r}.\n{DATE_HELP}")


def date_range(args) -> tuple[datetime, datetime]:
    a = args.date_from or (args.dates[0] if len(args.dates) > 0 else None)
    b = args.date_to or (args.dates[1] if len(args.dates) > 1 else None)
    if not a or not b:
        die(f"Missing dates.\n{DATE_HELP}")
    start, end = parse_date(a, "-from"), parse_date(b, "-to") + timedelta(days=1)
    if end <= start:
        die(f"'-to' ({b}) is before '-from' ({a}).\n{DATE_HELP}")
    if end - start > timedelta(days=31):
        die("The range is longer than 31 days; pick a shorter one so the image stays readable.")
    return start, end


def sites() -> dict:
    return json.load(open(os.path.join(ROOT, "config", "scenarios.json")))["sites"]


def site_of(name: str) -> dict:
    s = sites()
    key = name.lower()
    if key not in s:
        die(f"Unknown site {name!r}. Sites: {', '.join(s)}")
    return s[key]


def task_names() -> dict:
    return {k: v["name"]["en"] for k, v in json.load(open(os.path.join(ROOT, "config", "tasks.json"))).items()}


CONSUMER = None


def make_checker(site: dict, start, end, horizon_h: float = 0) -> chk.Checker:
    """A solver + checker over [start, end + horizon) for one site, every row refreshed. Data: packs, then the API."""
    global CONSUMER
    if CONSUMER is None:
        CONSUMER = consumer.Consumer(consumer.local_packs_source(os.path.join(ROOT, "app", "packs")))
    a, b = le.step_index(start), le.step_index(end) + int(round(horizon_h * chk.STEPS_PER_H))
    solver = engine.LogicSolver(CONSUMER, site["lat"], site["lon"], start=start, steps=b - a, align_day=False)
    c = chk.Checker(solver, horizon_h or 24)
    c.refresh()
    return c


def save(fig, name: str, show: bool):
    import matplotlib.pyplot as plt
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".png")
    fig.savefig(path, dpi=130, bbox_inches="tight")
    print(path)
    if show:
        plt.show()
    plt.close(fig)


def time_axis(ax, k0: int, n: int):
    """Ticks at each day (date) and every 6 h; columns are 10-min steps."""
    ticks, labels = [], []
    for c in range(n):
        t = le.step_time(k0 + c)
        if t.minute == 0 and t.hour % 6 == 0:
            ticks.append(c)
            labels.append(t.strftime("%d %b") if t.hour == 0 else f"{t.hour:02d}h")
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels, fontsize=7)
    for c, lab in zip(ticks, labels):
        if not lab.endswith("h"):
            ax.axvline(c - 0.5, color="#555", lw=0.6)


def strip(ax, rows: list[np.ndarray], colors: list[str], labels: list[str], k0: int):
    """Draw boolean rows as coloured cells (True = colour, False = light grey)."""
    from matplotlib.colors import ListedColormap
    n = len(rows[0])
    for i, (r, c) in enumerate(zip(rows, colors)):
        ax.imshow(r[None, :].astype(int), aspect="auto", cmap=ListedColormap(["#eeeeee", c]), vmin=0, vmax=1,
                  extent=(-0.5, n - 0.5, i + 0.5, i - 0.5), interpolation="nearest")
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels(labels, fontsize=8)
    time_axis(ax, k0, n)


# ---------------------------------------------------------------- logic
def cmd_logic(args):
    import matplotlib.pyplot as plt
    start, end = date_range(args)
    s = site_of(args.site)
    c = make_checker(s, start, end)
    sv = c.solver
    names = task_names()
    fig, axes = plt.subplots(2, 1, figsize=(14, 6.5), sharex=True)
    strip(axes[0], list(sv.ok), [COL["OK"]] * len(sv.ids), [names.get(j, j) for j in sv.ids], sv.k0)
    axes[0].set_title("Logic solver · OK[job, t]: every condition holds at this 10-min step (working hours 08–17 UTC included)",
                      fontsize=10, loc="left")
    strip(axes[1], list(c.S), ["#1f6f8b"] * len(sv.ids), [f"{names.get(j.id, j.id)} ({j.min_hours:g} h)" for j in sv.jobs], sv.k0)
    axes[1].set_title("Checker · S[job, t]: the job can start here and run its minimum window without a break",
                      fontsize=10, loc="left")
    fig.suptitle(f"Solver + checker · {s['name']} · {start:%d-%m-%Y} → {(end - timedelta(days=1)):%d-%m-%Y} (UTC)",
                 fontsize=12, x=0.01, ha="left")
    fig.tight_layout()
    save(fig, f"logic_{args.site}_{start:%Y%m%d}_{end:%Y%m%d}", args.show)


# ---------------------------------------------------------------- checker
def cmd_checker(args):
    import matplotlib.pyplot as plt
    names = task_names()
    if args.list:
        for j, n in names.items():
            print(f"{j:20s} {n}")
        return
    if args.job and args.job not in names:
        die(f"Unknown job {args.job!r}. Jobs:\n  " + "\n  ".join(f"{j:20s} {n}" for j, n in names.items()))
    start, end = date_range(args)
    s = site_of(args.site)
    c = make_checker(s, start, end, args.horizon)
    sv = c.solver
    hi = le.step_index(end) - sv.k0
    st = chk.statuses(c.S, [j.need for j in sv.jobs], int(args.horizon * chk.STEPS_PER_H), sv.n_data)[:, :hi]
    jobs = [args.job] if args.job else sv.ids
    fig, axes = plt.subplots(len(jobs), 1, figsize=(14, 1.3 + 1.35 * len(jobs)), sharex=True, squeeze=False)
    for ax, job in zip(axes[:, 0], jobs):
        j = sv.index(job)
        strip(ax, [c.S[j, :hi], st[j] == "GO", st[j] == "DELAY", st[j] == "NO_GO"],
              ["#1f6f8b", COL["GO"], COL["DELAY"], COL["NO_GO"]], ["S (can start)", "→ GO", "→ DELAY", "→ NO-GO"], sv.k0)
        ax.set_title(f"{names.get(job, job)}  (min {sv.jobs[j].min_hours:g} h)", fontsize=9, loc="left")
    fig.suptitle(f"Checker · {s['name']} · S row and the verdict it gives for each planned start · {start:%d-%m-%Y} → "
                 f"{(end - timedelta(days=1)):%d-%m-%Y} · horizon {args.horizon:g} h  (grey in the last three = no data)",
                 fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    save(fig, f"checker_{args.job or 'all'}_{args.site}_{start:%Y%m%d}_{end:%Y%m%d}", args.show)


# ---------------------------------------------------------------- one job: what the phone gets
def cmd_job(args):
    """The phone's view of one job: the OK row with the reason for every failing step, the S row ("can start"),
    the verdict for the planned start, and the DELAY options = every later start inside the horizon."""
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch
    names = task_names()
    if args.job not in names:
        die(f"Unknown job {args.job!r}. Jobs:\n  " + "\n  ".join(f"{j:20s} {n}" for j, n in names.items()))
    try:
        at = datetime.strptime(args.at, "%d-%m-%Y %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        die('-at must be "DD-MM-YYYY HH:MM" (UTC), for example "22-02-2025 08:00"')
    s = site_of(args.site)
    c = make_checker(s, at, at + timedelta(hours=args.horizon), args.horizon)
    sv = c.solver
    j = sv.index(args.job)
    job = sv.jobs[j]
    hi = int(args.horizon * chk.STEPS_PER_H)
    res = c.check(args.job, at, args.horizon)
    srow, ok = c.S[j, :hi], sv.ok[j, :hi]
    fail = sv.reasons([args.job], 0, hi)["fail"][args.job]
    spec = le.job_specs(os.path.join(ROOT, "config", "jobs"))[args.job]
    conds = spec["conditions"]
    # reason row: 0 = holds, 1..k = condition i fails, k+1 = outside working hours, k+2 = no data
    k = len(conds)
    code = np.array([0 if f == "." else k + 1 if f == "w" else k + 2 if f == "?" else int(f, 36) + 1 for f in fail])
    base = ["#d64541", "#8e44ad", "#e67e22", "#2980b9", "#c0392b", "#16a085", "#f1c40f", "#00cec9", "#34495e", "#e84393"]
    palette = ["#2e9e5b"] + [base[i % len(base)] for i in range(k)]
    cmap = ListedColormap(palette + ["#bdbdbd", "#ffffff"])
    fig, axes = plt.subplots(3, 1, figsize=(14, 5.2), sharex=True, gridspec_kw={"height_ratios": [1, 1, 1]})
    axes[0].imshow(code[None, :], aspect="auto", cmap=cmap, vmin=0, vmax=k + 2, interpolation="nearest",
                   extent=(-0.5, hi - 0.5, 0.5, -0.5))
    axes[0].set_yticks([0]); axes[0].set_yticklabels(["OK / why not"], fontsize=8); time_axis(axes[0], sv.k0, hi)
    axes[0].legend(handles=[Patch(color=palette[0], label="all conditions hold")] +
                   [Patch(color=palette[i + 1], label=f"{cd['variable']} {cd['op']} {cd['limit']:g} fails")
                    for i, cd in enumerate(conds)] +
                   [Patch(color="#bdbdbd", label="outside 08–17 UTC"), Patch(color="#ffffff", ec="#999", label="no data")],
                   fontsize=7, ncol=4, loc="upper left", bbox_to_anchor=(0, -0.35), frameon=False)
    strip(axes[1], [srow], ["#1f6f8b"], [f"S: can start ({job.min_hours:g} h)"], sv.k0)
    opts = [(a, b) for a, b in chk.runs(srow, 1, max(1, hi - job.need + 1))]
    verdict_row = np.zeros(hi, dtype=bool)
    if res["status"] == "GO":
        verdict_row[0] = True
    strip(axes[2], [verdict_row, np.isin(np.arange(hi), [t for a, b in opts for t in range(a, b)])],
          [COL["GO"], COL["DELAY"]], ["GO now", "DELAY options"], sv.k0)
    for ax in axes:                                        # the planned start (column 0)
        ax.axvline(-0.5, color="black", lw=1)
    if res["status"] == "GO":
        axes[2].plot([0], [0], marker=">", ms=12, color=COL["GO"], mec="black")
        axes[2].annotate("GO", (0, 0), xytext=(14, 0), textcoords="offset points", va="center", fontsize=9, weight="bold")
    for a, b in opts:                                      # one-step windows are too thin to see: mark them
        if b - a <= 3:
            axes[2].plot([a], [1], marker="v", ms=9, color=COL["DELAY"], mec="black")
    t = lambda col: le.step_time(sv.k0 + col).strftime("%d %b %H:%M")
    opt_txt = ", ".join(f"{t(a)}–{t(b - 1)}" for a, b in opts[:4]) or "none"
    extra = f" · earliest {res['earliest_start'][11:16]} UTC" if res["status"] == "DELAY" else ""
    fig.suptitle(f"{names.get(args.job, args.job)} · {s['name']} · planned {at:%d-%m-%Y %H:%M} UTC → "
                 f"{res['status'].replace('NO_GO', 'NO-GO')}{extra} · horizon {args.horizon:g} h\n"
                 f"DELAY options (start any step inside): {opt_txt}", fontsize=10, x=0.01, ha="left")
    fig.tight_layout()
    save(fig, f"job_{args.job}_{args.site}_{at:%Y%m%d_%H%M}", args.show)


# ---------------------------------------------------------------- scenario
def scenarios() -> list[dict]:
    return json.load(open(os.path.join(ROOT, "app", "packs", "index.json")))["scenarios"]


def scenario_text(sc: dict, pack: dict, res: dict) -> str:
    names = task_names()
    t = pack["tasks"][sc["task"]]
    lits = [f"{r['variable']} {r['op']} {r['limit']:g}" for r in t["rules"] if r["variable"] != "work_hours"]
    lines = [f"[{sc['id']}] {names.get(sc['task'], sc['task'])} · {sc['site']} · {sc['role']}",
             f"  period {sc['date_ini'][:16]} → {sc['date_end'][:16]} UTC · planned start {sc['now'][:16]}",
             f"  needs {t['min_hours']:g} h in a row, 08–17 UTC, with: " + " ∧ ".join(lits),
             f"  verdict: {res['status']}" + (f" · earliest start {res['earliest_start'][:16]}" if res.get("earliest_start") else "")]
    for w in res["windows"][:6]:
        lines.append(f"    window {w['start'][:16]} → {w['end'][:16]} ({w['hours']:.1f} h) · latest start {w['latest_start'][:16]}")
    if not res["windows"]:
        lines.append("    no window long enough in the horizon")
    return "\n".join(lines)


def check_scenario(sc: dict) -> tuple[dict, dict]:
    pack = json.load(open(os.path.join(ROOT, "app", "packs", sc["id"] + ".json")))
    horizon = (le.step_index(sc["date_end"]) - le.step_index(sc["now"])) / chk.STEPS_PER_H
    c = make_checker(pack["site"], sc["now"], sc["now"], horizon)
    return pack, c.check(sc["task"], sc["now"], horizon_h=horizon)


def draw_scenario(fig, gs, sc, pack, res):
    """Top: the job's OK strip with the windows. Below: each variable against its limit, failing steps in red."""
    t = pack["tasks"][sc["task"]]
    k0, n = le.step_index(pack["t0"]), pack["n"]
    rules = [r for r in t["rules"] if r["variable"] != "work_hours"]
    variables = list(dict.fromkeys(r["variable"] for r in rules))
    sub = gs.subgridspec(1 + len(variables), 1, height_ratios=[0.6] + [1] * len(variables), hspace=0.15)
    job = le.Job(sc["task"], t["min_hours"], [le.Literal(r["variable"], r["op"], float(r["limit"])) for r in t["rules"]])
    series = {v: np.array([np.nan if x is None else x for x in xs], float) for v, xs in pack["series"].items()}
    ok = le.ok_matrix([job], series, n)[0]
    ax0 = fig.add_subplot(sub[0])
    strip(ax0, [ok], [COL["OK"]], ["all OK"], k0)
    for w in res["windows"]:
        a, b = le.step_index(w["start"]) - k0, le.step_index(w["end"]) - k0
        ax0.add_patch(__import__("matplotlib").patches.Rectangle((a - 0.5, -0.5), b - a, 1, fill=False, ec="#1f6f8b", lw=1.5))
    p = le.step_index(sc["now"]) - k0
    ax0.axvline(p, color="black", lw=1.2, ls="--")
    ax0.set_title(f"{sc['id']} · {res['status']} at {sc['now'][11:16]} UTC (dashed) · blue boxes = windows ≥ {t['min_hours']:g} h",
                  fontsize=9, loc="left", color=COL.get(res["status"], "black"))
    ax0.set_xticklabels([])
    for i, v in enumerate(variables):
        ax = fig.add_subplot(sub[1 + i], sharex=ax0)
        x = series.get(v, np.full(n, np.nan))
        ax.plot(np.arange(n), x, lw=0.9, color="#333")
        bad = np.ones(n, bool)
        for r in rules:
            if r["variable"] == v:
                ax.axhline(r["limit"], color=COL["NO_GO"], lw=0.8, ls=":")
                bad &= le.Literal(v, r["op"], float(r["limit"])).eval(x)
        ax.fill_between(np.arange(n), np.nanmin(x) if np.isfinite(x).any() else 0, np.nanmax(x) if np.isfinite(x).any() else 1,
                        where=~bad, color=COL["NO_GO"], alpha=0.15, step="mid", lw=0)
        ax.set_ylabel(f"{v}\n[{pack['units'].get(v, '')}]", fontsize=7, rotation=0, ha="right", va="center")
        ax.tick_params(labelsize=7)
        time_axis(ax, k0, n)
        if i < len(variables) - 1:
            ax.tick_params(labelbottom=False)


def cmd_scenario(args):
    import matplotlib.pyplot as plt
    scs = scenarios()
    if args.list:
        for sc in scs:
            print(f"{sc['id']:22s} {sc['task']:20s} {sc['site']:11s} {sc['role']:10s} {sc['date_ini'][:10]}")
        return
    if args.n:
        scs = [sc for sc in scs if sc["id"] == args.n]
        if not scs:
            die(f"Unknown scenario {args.n!r}. Use 'scenario -list' to see them.")
    checked = [(sc, *check_scenario(sc)) for sc in scs]
    for sc, pack, res in checked:
        print(scenario_text(sc, pack, res) + "\n")
    if len(checked) == 1:
        sc, pack, res = checked[0]
        nvar = len({r["variable"] for r in pack["tasks"][sc["task"]]["rules"]}) - 1
        fig = plt.figure(figsize=(14, 1.6 + 0.9 * nvar))
        draw_scenario(fig, fig.add_gridspec(1, 1)[0], sc, pack, res)
        save(fig, f"scenario_{sc['id']}", args.show)
        return
    # all scenarios: one compact strip each (OK steps, windows, planned start, verdict)
    fig, axes = plt.subplots(len(checked), 1, figsize=(14, 0.75 * len(checked) + 1), squeeze=False)
    for ax, (sc, pack, res) in zip(axes[:, 0], checked):
        t = pack["tasks"][sc["task"]]
        k0, n = le.step_index(pack["t0"]), pack["n"]
        job = le.Job(sc["task"], t["min_hours"], [le.Literal(r["variable"], r["op"], float(r["limit"])) for r in t["rules"]])
        ok = le.ok_matrix([job], {v: np.array([np.nan if x is None else x for x in xs], float)
                                  for v, xs in pack["series"].items()}, n)[0]
        strip(ax, [ok], [COL["OK"]], [f"{sc['id']}  {res['status']}"], k0)
        ax.get_yticklabels()[0].set_color(COL.get(res["status"], "black"))
        ax.axvline(le.step_index(sc["now"]) - k0, color="black", lw=1, ls="--")
        for w in res["windows"]:
            a, b = le.step_index(w["start"]) - k0, le.step_index(w["end"]) - k0
            ax.add_patch(__import__("matplotlib").patches.Rectangle((a - 0.5, -0.5), b - a, 1, fill=False, ec="#1f6f8b", lw=1.3))
    fig.suptitle("Official scenarios · green = all conditions OK · blue box = window long enough · dashed = planned start",
                 fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    save(fig, "scenario_all", args.show)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    for name in ("logic", "checker"):
        q = sp.add_parser(name)
        q.add_argument("dates", nargs="*", help="DD-MM-YYYY DD-MM-YYYY (same as -from/-to)")
        q.add_argument("-from", dest="date_from", help="first day, DD-MM-YYYY")
        q.add_argument("-to", dest="date_to", help="last day (inclusive), DD-MM-YYYY")
        q.add_argument("-site", default="suderdeich", help="suderdeich | schonwohld | natenstedt | leiferde")
        q.add_argument("-show", action="store_true")
    q = sp.choices["checker"]
    q.add_argument("-job", help="one job; omit for all (see -list)")
    q.add_argument("-list", action="store_true", help="list the jobs and exit")
    q.add_argument("-horizon", type=float, default=24, help="hours to look ahead for DELAY (24 technician, 120 manager)")
    q = sp.add_parser("job")
    q.add_argument("-job", required=True, help="job id (see: checker -list)")
    q.add_argument("-at", required=True, help='planned start, "DD-MM-YYYY HH:MM" UTC')
    q.add_argument("-horizon", type=float, default=24, help="24 technician, 120 site manager")
    q.add_argument("-site", default="suderdeich")
    q.add_argument("-show", action="store_true")
    q = sp.add_parser("scenario")
    q.add_argument("-n", help="scenario id, e.g. crane_1; omit for all (see -list)")
    q.add_argument("-list", action="store_true")
    q.add_argument("-show", action="store_true")
    args = p.parse_args(argv)
    if not args.__dict__.get("show"):
        import matplotlib
        matplotlib.use("Agg")
    {"logic": cmd_logic, "checker": cmd_checker, "job": cmd_job, "scenario": cmd_scenario}[args.cmd](args)


if __name__ == "__main__":
    main()

# AGENTS.md: how coding agents work on this repository

This repository is developed mainly by coding agents (Claude Code and others), supervised by the team. These rules are the contract every agent follows. When they conflict with a person's explicit instruction in the session, the person wins. Say so in the PR.

## 1. Before you change anything

1. Read `README.md`, `docs/ARCHITECTURE.md` and **`docs/INTERFACES.md`** (module contracts).
2. `git switch master && git pull`, then create a branch **`agent/<area>-<what>`** (e.g. `agent/checker-week-view`). Work for a person goes in `<name>/<what>`.
3. Run `./run_tests.sh`. If master is red before you start, stop and report it. Don't "fix" unrelated failures inside your change.

## 2. Where things go

| You are adding… | Put it in | Contract |
|---|---|---|
| A new data source (API, file, cache backend) | `core/consumer.py` (a `DataSource` function) | INTERFACES §2–3 |
| A change to the safety rule (literals, windows) | `core/logic_engine.py` (keep `app/engine.js` in sync while the parity test exists; the phone no longer uses it) | §4, parity test |
| The conditions-met matrix OK (LogicSolver, row locks) | `core/engine.py` | §5 |
| The can-start matrix S and verdicts (Checker) | `core/checker.py` | §6 |
| A server endpoint | `server.py`, as a thin wrapper over §3–§6 | `docs/SERVER_API.md` |
| A tool for the server agent | `ai/tools.py` (`TOOLS`), read-only, over §3–§6 | INTERFACES §10 |
| A model provider (new API key / model) | `ai/providers.py` (`REGISTRY`), key from env only | §10 |
| A safety phrase (emergency, "I'm down") | `app/rules.js` only; `ai/safety.py` reads it from there | §10 |
| Plots or debugging views | `code_visualizer/` | §8 |
| Thresholds, jobs, variables, sites | `config/*.csv|json`, one file per job in `config/jobs/` (must match `thresholds.csv`) | INTERFACES §1 |
| Working hours | `config/logic.json` → `working_hours` {start, end, tz (UTC), days}: the ONE source. `core/workhours.py` turns it into the `work_hours` series; the solver adds `work_hours > 0.5` to every job, so a window lies entirely inside working hours. Packs (`settings.workday`, `settings.working_hours`) and `/api/reasons` (`working_hours`) carry it to the phone; JS reads `Engine.workday(pack)`, never a constant. Working hours are never shown or said as a *cause*: say the next safe window instead | `tests/test_working_hours.py`, `tests/test_no_hours_cause.py` |
| Docs | `docs/` | — |

**Never:** read weather data outside `consumer.py`. Hard-code thresholds or working hours in code. Let a model (LLM) produce a safety verdict or a number shown to the user (the guards in `ai/agent.py` stay on). Call a real model API in tests (use the fake provider in `tests/test_server_agent.py`). Add features to `core/old_engine.py` (frozen).

## 3. Contracts

- A change to a signature, shape, unit or invariant needs **in the same commit**: `docs/INTERFACES.md`, `core/interfaces.py` (`CONTRACT_VERSION`: major if it breaks callers, minor if it adds) and the test that enforces it.
- A new public function gets: type hints, a docstring with inputs/outputs/units, and a test.
- Pure functions stay pure (`logic_engine`, `engine.matrix`, `checker.verdict`): no I/O, no global state.
- Shared state (`LogicSolver`, `Checker`, `Sites`) is thread-safe. Lock order is always row locks, then `data_lock`.

## 4. Tests (required before every commit)

| Always | When you touch the engine or the rule |
|---|---|
| `./run_tests.sh` exit 0 | `python3 tests/test_parity.py` (Python = JS, 408 plans) |
| `python3 tests/test_server_agent.py` when you touch `ai/` or `server.py` | |
| `python3 tests/test_interfaces.py` | `python3 tests/test_logic_engine.py` (= `old_engine` on the 12 official packs) |
| | `python3 tests/test_official.py` (official thresholds and scenarios) |

- Every bug fix comes with a test that fails before the fix.
- **Never** skip, delete or loosen a test to make it pass. If a test is wrong, explain why in the PR and get a person's OK.
- No network in tests. Use `consumer.pack_source` / the packs in `app/packs/`.

## 5. Commits and PRs

- Commits in English or Spanish, one line in the present tense: what changes and why (`Add week view to checker`). One logical change per commit.
- End agent commits with the trailer the session provides (e.g. `Co-Authored-By: …`).
- Open a PR into `master`. Description: what, why, which contracts change, the output of the tests you ran.
- Keep PRs small (< ~400 lines changed outside tests/docs). If it's bigger, split it.
- Only a person (Alberto or Adrián) merges into `master`.

## 6. Never

- `git push` to `master`, `git push --force` to any shared branch, or history rewrites of someone else's branch.
- Commit `keys.local.json`, API keys (`GROQ_API_KEY`…), `cache/`, the organisers' PDFs/CSVs, or files > 50 MB.
- Change `config/thresholds.csv` without a source (the organisers' document or the mentors' answer) cited in the commit.
- Skip the **freeze**: from 22:00 on 2 Dec only demo fixes. On 3 Dec, only unit fixes (`tp`, `lpi`) after the mentoring, then tag `submission`.

## 7. Report back

At the end of a task, say: branch and commits, files touched, contracts changed (or "none"), tests run with their result line, and anything left pending.

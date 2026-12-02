# Changelog: master 4ec4110 → contract 2.0 (2 Dec 2026)

Merge of `alberto/cliente-servidor` (backend) and `agent/frontend-server` (phone, up to 1fa97f0), plus `adrian-trabajo` (PR #1, Adri) in part, see below.

## Architecture now

```
organisers' API ─► consumer (cache) ─► LogicSolver: matrix OK[job][t] ─► Checker: matrix S[job][t] ─► server.py (threads)
                                         per-row locks                       GO / DELAY / NO_GO / NO_DATA
                                                                                       │
            phone (app/) ◄── /api/checker · /api/solver · /api/reasons · /api/chat ◄────┘
            stores rows + reasons, works offline, rules first, AI only for what rules can't classify
```

- **OK_j(t)**: all the job's conditions hold at step t (10 min). NaN counts as false.
- **S_j(t)**: OK holds from t for the job's `min_hours`.
- **Verdict**: GO if S at now. DELAY if S holds at some start inside the horizon (24 h technician, 120 h manager); those starts are the options. Otherwise NO_GO. NO_DATA if the forecast doesn't cover the job.
- Thresholds come from `config/thresholds.csv`, one file per job in `config/jobs/`. A test checks they match.

## Backend
- `core/engine.py` **LogicSolver**: the OK matrix is updated row by row under a per-row lock. Simultaneous requests for one row collapse into 1–2 recomputes. Lock order is row locks, then `data_lock`.
- `core/checker.py` **Checker**: builds the S matrix and gives `verdict()` / `can_start()`. It refuses to write a row computed for an old window into the new one.
- `core/sites.py`: one checker per site. With `FSA_OFFLINE=1` it reads the packs only.
- `server.py` is a `ThreadingHTTPServer` with a **listen backlog of 128**. With the stdlib default of 5, 100 simultaneous connections gave 208 req/s and a p99 of 2.7 s. With 128 it gives about 1,700 req/s and a p99 under 85 ms. New endpoints:
  - `/api/checker`: rows of S plus GO now.
  - `/api/solver`: rows of OK.
  - `/api/reasons`: per job and 10-min step, the first failing condition, plus the raw forecast. It acts as a cache: the phone fetches 48 h (technician) or 144 h (manager) and stores it.
  - `/api/reasons` also returns **one boolean matrix per variable** for each job: `vars: {variable: "0101…"}` and `var_order`. A cell is `1` if the variable meets all of the job's conditions at that step, `0` if it fails one, and `?` if there is no forecast. The AND of the variables is the OK row (tested).
  - `/api/chat`: now takes `site` and `now`.
- **Server agent** (`ai/`):
  - The 5 tools are read-only and talk only to the checker: `can_start`, `checker_rows`, `logic_rows`, `check_job`, `job_limits`.
  - Default model is Groq `llama-3.1-8b-instant`, set with `GROQ_MODEL`. If Groq rejects it (retired, or enterprise-only), the server falls back to `GROQ_FALLBACK_MODELS` (default `openai/gpt-oss-20b`). Anthropic and OpenAI work if their keys are set. About 2.3k input and 0.1k output tokens per question.
  - Guards: numbers and verdicts must come from tools. Emergencies and "I'm down" never reach a model.
- `code_visualizer/visualizer.py job`: per-job view with three rows: why not (the failing condition), S, and GO now plus the DELAY options.

## Phone (app/)
- `app/api.js` is the server client. It stores checker rows and reasons and computes the verdict locally from the stored row (`Api.verdict`, tested equal to `core/checker.verdict`).
- `app/rowengine.js` works from the stored rows. Its NO_DATA lists the variables without forecast (`missing: [{variable, from, to, minutes}]`), taken from the `?` cells of `/api/reasons` `vars`.
- **Task selection by role:** the technician sees only their three tasks. The manager sees all six but can pick only one; choosing another deselects the previous one.
- **Simplified technician screen.**
- **"Why" grid:** time runs down the rows and the variables go across as columns, so it is clear which variable blocks a job. It scrolls, which suits a phone.
- **Status bubble** with the current verdict; the site and the From/To dates are chosen inside the checker.
- `app/agent.js` runs `rules.js` first. Only what rules can't classify goes to `/api/chat`. Without signal, or with a 503 (no model key), it falls back to rules.
- First boot needs signal and downloads the data. After that the phone works offline and refreshes whenever it has coverage.
- The on-device model (WebLLM) stays as an optional offline fallback.
- `app/engine.js` is no longer used by the phone. It is kept for the parity test, and can later be removed or replaced by an autoregressive model.

## From PR #1 (`adrian-trabajo`, Adri)
Taken:
- `app/`: UTC labels on shown times, km/h values read anywhere in the sentence, NO_DATA texts per variable and language (never "null"), CSV export in the UI language, work-order fixes.
- `app/engine.js`: NO_DATA when a variable has no value inside the plan (says which and when); a hazard step counts if it overlaps the plan.
- `server.py`: `/api/pack` accepts only a safe `pack` name and never overwrites `app/pack.json`. `build_pack.py` writes to `app/packs/<name>.json`.
- `demo_docs/` (pitch, demo scripts, audit, `PITCH_AARON.pdf`), `docs/DECISIONES.md`, `requirements.txt`, `.gitignore` (union).
- Tests: `test_rules_utc.js`, `test_nodata_text.js`, and the additions to `test_bugfixes.js` and `test_challenge_needs.js`.

Left out for now:
- Need-steps rounding up (ceil instead of round) and the plan covering an unaligned start step, in both engines. tito decides. That leaves out `tests/test_rounding_parity.py` too.
- His changes to `core/engine.py` (now the contract 2.0 LogicSolver), to the frozen `core/old_engine.py`, and to `tests/test_server.py` / `tests/test_engine_cases.py`.
- As a result, the JS engine says NO_DATA for missing values while the frozen Python reference still says DELAY. The two "pending" cases P01 and P06 in `test_engine_cases.py` show it as FAILED (informative; the suite still exits 0).

## Tests (`./run_tests.sh`, exit 0, no API keys)
| Suite | Result |
|---|---|
| Parity Python = JS | 408 plans OK |
| Official setup / challenge needs | 5/5 · 5/5 |
| solver→checker = old_engine, 12 packs | 32688 OK/S cells, 2952 verdicts, 3810 fail codes |
| Rules km/h + UTC / NO_DATA texts | 6/6 · 23 checks |
| Phone client | 9374 checks (stored-row verdict = checker.verdict) · rowengine = engine.js on 13176 plans |
| Concurrency | 744 parallel reads = serial · 12 refreshes → 1 recompute |
| Server / server agent | 9/9 (incl. 100-connection burst) · 60 checks (incl. Groq model fallback) |
| Orders / roles / dialogue / keywords | 13/13 · 20/20 · 10/10 · 17/17 |
| Stress | tool 96.96 % · full 95.41 % · false "down" 0 · safety 97.98 / 98.63 % · holdout 100 % |
| Blind sets | 99.4 % · 98.0 % · team 100 % |

Smoke test against the real server (`FSA_OFFLINE=1`, test keys):
- health, me, checker, solver, reasons (48 h → 288 steps, 144 h → 864), event and events (403 for a technician sending "call"), and chat without a key (clean 503) all pass.
- Static files pass, including the 31 precached by `sw.js`.
- All 12 official scenario packs return a valid row.

## Known gaps
- The browser walkthrough (manager, week, orders, assistant, real offline, first boot) was done on the frontend branch. This Mac has no Playwright, so `tests/smoke_app.py` did not run on the merged tree. The merge was checked with the full suite and the HTTP smoke test.
- The phone's why grid reads the server's `vars` / `var_order` directly.
- "Team questions, rules only" scores 20/30. It is informative and does not fail the suite. Those questions go to the AI when there is signal.
- Two tasks at once: the manager picks one task at a time, so no combined verdict is computed.
- `/api/catalog`, `/api/week`, server-side role checks on every view, and a rate limit on `/api/chat` are not done.

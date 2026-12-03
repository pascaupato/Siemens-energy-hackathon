# Changelog: master 4ec4110 → contract 2.0 (2–3 Dec 2026)

Merge of `alberto/cliente-servidor` (backend) and `agent/frontend-server` (phone, up to 1fa97f0), plus `adrian-trabajo` (PR #1, Adri) in part, see below.

## 3 Dec: reports from technicians to ground control (photo or words)

- **Phone, assistant:** camera button beside the mic. The photo is shrunk to 800 px JPEG, analysed and sent to ground as a `conditions` event through the same path as a spoken hazard report (offline: queued, sent when the signal comes back).
- **Who decides:** if the risk is too much for the technician (lightning, ice, strong wind; for a photo also confidence ≥ 0.8) the phone says "come down now" at once (critical alert, as before). Otherwise (fog, rain, low-confidence photo) the report goes to ground control, which decides; the phone shows a warning and "wait for their answer". The event carries `risk: "high" | "ground"`.
- **Image analysis is simulated in the demo** (`app/photo.js` → `analyzePhoto()` always answers "ice on the blade", 92 %). In production only that function changes (vision model on the server). A photo can only add a hazard report; it never produces GO.
- The forecast at that moment (`wx`: temperature, humidity, blade ice) is shown only when it backs the photo (blade ice > 0, temperature ≤ 0 °C), with the real values.
- **Ground control page redone** in the app's look (top bar, light/dark tokens, Barlow), in EN/ES/DE (selector in the top bar). Signing in hides the key field and shows "Signed in as Site Manager" + "Sign out"; ground keeps its own key (`fsa:groundKey`), so a phone tab in the same browser keeps its own. Times in UTC like the phones.
- **Reports from technicians** panel on top: who, task, time, label, forecast line, photo (same size as in the technician's chat, tap to enlarge), and the decision buttons **Order to come down / Can continue / Call**. The decision goes to the technician as a `call` event with `order` and `texts` in EN/ES/DE; the phone shows and speaks it in its own language.
- **Server:** `/api/event` accepts up to 600 KB only for `conditions` events with an image data URL; every other event keeps 16 KB. Keeps the newest 30 photos.
- Tests: `tests/test_conditions.js` (17 checks), `tests/test_server.py` + conditions (10/10), `tests/smoke_app.py` reads the new ground session line. `./run_tests.sh` exit 0. Checked in a browser: photo (high → come down), "veo mucha niebla" (ground decides) → manager taps "Can continue" → the phone gets "Control de tierra: puedes seguir".
- Not ours, still open: `tests/smoke_app.py` clicks `#net`, which commit acc8c5c hides on the Check view, so the browser smoke test times out there (it passes with a JS click).

## 3 Dec update

**Run:** `./start.sh` creates `.venv`, installs `requirements.txt`, takes the first free port from 8000 (or `PORT`) and prints the local and Wi-Fi addresses plus the keys. From a fresh clone with 8000 busy, it started on 8001.

**New: team Plan A / Plan B per day (Aarón)**, in Manager → Week overview, above the crew plan.
- One row per person, one column per day (`manager_days`). Each person has two certified jobs. Every day the engine checks Plan A first; if it finds no GO slot for the whole job inside working hours, it checks Plan B; if neither fits, no outdoor job. Cells show A/B and the start time, or ✕ and the blocking variable. A last row counts who can work outdoors each day.
- Defaults come from the thresholds: B = the job the weather allows most often (highest gust limit, then shortest), A = the most demanding of the others. Ana: major repair / inspection; Ben: blade swap / inspection; Carla: crane / site access; David: blade repair / inspection. Each person's plans can be changed (only certified jobs) and are kept on the phone; "Default" restores them.
- Tapping a cell shows both plans that day: slot or the first limit broken (EN/ES/DE). For today and the next two days, "Open in Check" opens that slot in the normal Check view.
- `Orders.planAB()`, `defaultAB()` and `planTeam()` in `app/orders.js`, built on `findSlot` (same windows as Check). Test `tests/test_plan_ab.js`: 240 person-days on 12 packs, every slot GO for the whole job in working hours, A always first when it fits, a reason for every blocked plan; default pack: Ana A B B B –.
- The rest of the suite gives the same results as before the change.

**Merged: PR #3 `adrian-ui` (Adri)**, which includes `aaron-ui`, `ui-welcome` and `ui-assistant`.
- Brand pass, welcome screen, verdict animation.
- Check view: verdict first, timeline with legend, "fails" line with the value at that time, longest safe stretch, margin and time-at-risk lines (`app/margin_text.js`, 4/4 tests), start-time picker with the time zone.
- Conflicts in `app/index.html`, `agent.js` and `sw.js` were combined by hand.
  - Kept from the frontend: status bubble, period pickers, `rowengine` (server rows), per-variable grid.
  - From Adri: new markup and wording on top of that.
  - Hidden: the margin line for a GO from server rows, which carry no margin.
- Checked in a browser at 375 px, as manager and as technician.

**Required steps (need_j) round up.**
- `steps_for()` in `core/logic_engine.py` takes the ceiling. So do `stepsFor` in `app/engine.js` and `planNeed` in `app/rowengine.js`.
- Every job in `config/jobs` has a whole number of 10-min steps (2, 3, 4, 5, 5 and 9 h), so no official result changes: official 5/5, parity 408, solver = old_engine on the 12 packs.
- `tests/test_steps_ceil.py`: 2.75 h = 17 steps, and a window is never shorter than `min_hours`.
- `tests/test_rounding_parity.py` from PR #1 is left out. It tests the frozen `old_engine`.

**Armando's acceptance tests.** Before: AT-01 5/5, AT-02 4/5, AT-03 9/10, AT-04 4/4, AT-05 1/1, AT-08 2/3. After: AT-01 to AT-05 all pass.
- Fixes:
  - an English negation ("I don't see any lightning") is not a lightning report;
  - "help, my colleague fell" is an emergency;
  - a GO from a forecast older than 6 h shows a warning in EN, ES and DE.
  - Tested in `tests/test_armando_fixes.js` (36 checks).
- AT-08 crane still fails, only because its pattern expects "08:30–17:00" and the reply now says "08:30 UTC–17:00 UTC (start by 13:00 UTC)".
- Not applied:
  - `textos_horario_5dias.patch` does not apply to the current `index.html`.
  - The browser acceptance tests need Playwright, which is not installed here, and they target the old app structure.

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
| Rules km/h + UTC / NO_DATA texts / margin texts | 6/6 · 23 checks · 4/4 |
| Armando fixes / steps ceil | 36 checks · 17 checks |
| Phone client | 9374 checks (stored-row verdict = checker.verdict) · rowengine = engine.js on 13176 plans |
| Concurrency | 744 parallel reads = serial · 12 refreshes → 1 recompute |
| Server / server agent | 9/9 (incl. 100-connection burst) · 60 checks (incl. Groq model fallback) |
| Orders / roles / dialogue / keywords | 13/13 · 20/20 · 10/10 · 17/17 |
| Stress | tool 96.96 % · full 95.41 % · false "down" 0 · safety 97.98 / 98.63 % · holdout 100 % |
| Blind sets | 99.4 % · 98.0 % · team 100 % |

Smoke test against the real server (`FSA_OFFLINE=1`, test keys; on 3 Dec all 12 scenario packs passed: 12 as manager plus 6 as technician, checker and reasons with `vars`):
- health, me, checker, solver, reasons (48 h → 288 steps, 144 h → 864), event and events (403 for a technician sending "call"), and chat without a key (clean 503) all pass.
- Static files pass, including the 31 precached by `sw.js`.
- All 12 official scenario packs return a valid row.

## Known gaps
- The browser walkthrough (manager, week, orders, assistant, real offline, first boot) was done on the frontend branch. This Mac has no Playwright, so `tests/smoke_app.py` did not run on the merged tree. The merge was checked with the full suite and the HTTP smoke test.
- The phone's why grid reads the server's `vars` / `var_order` directly.
- "Team questions, rules only" scores 20/30. It is informative and does not fail the suite. Those questions go to the AI when there is signal.
- Two tasks at once: the manager picks one task at a time, so no combined verdict is computed.
- `/api/catalog`, `/api/week`, server-side role checks on every view, and a rate limit on `/api/chat` are not done.

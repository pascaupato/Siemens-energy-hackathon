# Architecture — Field Safety Assistant

How the code is put together, what talks to what, and where to change things.
For running the app and the test numbers, see the [README](../README.md).
For the rule itself, in Spanish, see [MOTOR_CALCULO.md](MOTOR_CALCULO.md).

## 1. The idea in one line

**The model routes, the engine decides.** A deterministic threshold engine computes every
GO / DELAY / NO-GO and every number shown to the user. Language understanding (keyword rules or an
LLM) only decides *which* question is being asked, and fixed templates turn the engine's result into words.

## 2. Components

```
                    ┌──────────────── build time (laptop, needs internet) ────────────────┐
 organisers' API ──►│ core/weather.py ──► build_pack.py ──► app/pack.json, app/packs/*.json │
 (POST from/to/     │  fetch, tidy,        thresholds CSV +  (forecast in 10-min steps      │
  coords/variables) │  rename vars         work hours rule    + task rules, one per site)    │
                    └──────────────────────────────────────────────────────────────────────┘
                                                    │ served as static files, cached by sw.js
                                                    ▼
 ┌────────────────────────── phone (PWA, works offline) ───────────────────────────────────┐
 │ index.html  UI: Check · Assistant · Plan (manager) · Settings                           │
 │   ├─ rules.js    keyword understanding EN/ES/DE (normalise → parse → intent)            │
 │   ├─ agent.js    tools, LLM routing (WebLLM on-device → /api/intent cloud → rules),     │
 │   │              answer templates, job watch + tiered alerts + "I'm down" + escalation  │
 │   ├─ engine.js   GO / DELAY / NO-GO, windows, hazards, caution, safest slot, week view  │
 │   ├─ orders.js   work-order CSV import, best slot, crew scheduling, ERP CSV export      │
 │   └─ sw.js       offline cache of app + packs (network first, cache when no signal)     │
 └───────────────┬─────────────────────────────────────────────────────────────────────────┘
                 │ X-FSA-Key per person; events queued while offline
                 ▼
 ┌────────────── server.py (stdlib only, demo) ─────────────┐      ground.html (control room)
 │ GET /api/me      who is this key                         │◄──── polls /api/events (manager)
 │ POST /api/event  job start, alerts, I'm down, reports    │      sends "call" events to techs
 │ GET /api/events  manager: all · tech: calls addressed    │
 │ POST /api/intent optional cloud LLM (GROQ_API_KEY)       │
 │ GET /api/pack    rebuild a pack via build_pack.build()   │
 └──────────────────────────────────────────────────────────┘
```

| Path | Role | Notes |
|---|---|---|
| `core/engine.py` | **Reference engine** (pandas/numpy) | Source of truth for the rule. `assess()` and `week()`. |
| `app/engine.js` | Phone port of the engine | Must give identical results; `tests/test_parity.py` enforces it. |
| `core/weather.py` | Organisers' API client | POST `{from, to, coordinates, variables}`; caches in `cache/` (git-ignored); maps API names via `config/variables.json`. |
| `build_pack.py` | Builds offline packs | One API call per site/period. Adds the 08–17 UTC `work_hours` rule to every task. `--scenarios` builds the 12 official ones. |
| `app/rules.js` | Keyword understanding | Typo repair (edit distance), date/time/duration parsing, language detection. Always on, < 0.1 ms. |
| `app/agent.js` | The agent | Tool set (`check_task`, `find_window`, `conditions_now`, `week_overview`, `report_hazard`, `confirm_down`, `acknowledge`, `help` + team tools `worker_plan`, `who_can`, `team_status`), JSON-schema-constrained LLM, templates, job watch. |
| `app/orders.js` | Manager planning | SAP PM / Maximo-style CSV in, verdict + proposed slot, crew assignment, CSV out. |
| `app/index.html` | Single-page app | No build step, no framework. |
| `app/ground.html` | Control room | Live events, escalations, calls to technicians. |
| `app/eval.html` | LLM benchmark | Compares Qwen3.5 0.8B / 2B / 4B and strategies on the device GPU. |
| `server.py` | Demo server | Static files + small JSON API, per-person keys, body/event limits. |
| `config/` | Everything that changes on challenge day | `thresholds.csv`, `variables.json`, `tasks.json` (names, roles, priority), `scenarios.json`. |
| `tests/` | Parity, engine cases, agent, dialogue, roles, server, stress, blind sets, browser smoke | Run all with `./run_tests.sh`. |

## 3. The decision rule (engine)

Input: a pack (`t0`, `step_min = 10`, `series[variable] = [...]`) and a task (rules `variable op limit`, `min_hours`).

1. Cut the evaluated period (24 h for the technician, 5 days for the manager scenarios).
2. For each 10-min step and each rule compute a **margin**: > 0 safe, ≤ 0 broken. Missing data counts as broken.
3. A step is OK only if **all** rules hold at the same time (including working hours 08–17 UTC).
4. Find runs of consecutive OK steps at least `min_hours` long — windows cannot be split.
5. Verdict:
   - **GO**: the planned window is fully OK.
   - **DELAY**: it is not, but a valid window exists later in the period.
   - **NO-GO**: no valid window in the period.
6. Extras (labelled as ours in the UI): **CAUTION** when a value is within 10 % of a limit, **safest window**
   (largest minimum margin), **latest start**, and the list of hazards (which rule, when, worst value).

Thresholds live in `config/thresholds.csv` (`task,variable,operator,limit,min_window_h`). Changing them needs no code change.

## 4. Understanding a message

```
text ─► safety shortcut? ("I'm down", "I see lightning", emergency words) ─► handled by rules, never by a model
     └► on-device LLM available? ─► one JSON tool call (schema-constrained, validated)
        └► else cloud via /api/intent (only with signal and GROQ_API_KEY on the server)
           └► else / on failure: rules.js
tool call ─► engine ─► template (EN/ES/DE) with the engine's numbers ─► verifyNumbers() guard
```

The assistant knows who is talking (from the access key): a technician only sees their own jobs;
the site manager gets the team tools.

## 5. Field loop (watch)

When a job starts, the agent watches the forecast for that job: **info → warn → critical** alerts as limits
approach, each asking for "Got it". The technician closes the job with "I'm down". If a critical alert is
not acknowledged, or "I'm down" never comes, the event is escalated to ground control. Without signal,
events queue on the phone and are sent later, marked as delayed.

## 6. Offline

- `sw.js` caches the app shell, fonts, icons and all forecast packs on first visit.
- The LLM weights (WebLLM) are cached separately in the browser's Cache Storage via "Download offline AI".
- Keyword rules and the engine need nothing else, so the core answer works in airplane mode.

## 7. Security and data

- One key per person (`X-FSA-Key`), from `FSA_KEYS` or `keys.local.json` (git-ignored, generated on first run).
  The server stamps the sender on every event, so nobody can post as someone else. Only the manager may send `call`.
- Demo gate only (shared secrets over plain HTTP). Production needs HTTPS and the company's SSO.
- `GROQ_API_KEY` stays on the server; the phone never sees it.
- Sample work orders and crew are made up.

## 8. Deployment and scaling concept

- **Cost scales with sites, not people**: one forecast call per site and period builds a pack every phone of that site downloads.
- The server is stateless except for an in-memory event ring (last 500). For production: put packs behind a CDN,
  move events to a queue/database, and replace the CSV hand-off with an ERP connector (SAP PM / Maximo API).
- Phones keep working without the server; the server adds ground visibility, calls and cloud understanding.

## 9. Where to change things

| I want to… | Edit |
|---|---|
| Change a threshold or task duration | `config/thresholds.csv` |
| Map a different API variable | `config/variables.json` |
| Rename a task / change its role | `config/tasks.json` |
| Add a site or period | `config/scenarios.json`, then `python3 build_pack.py --scenarios` |
| Change the decision rule | `core/engine.py` **and** `app/engine.js`, then `python3 tests/test_parity.py` |
| Teach the assistant new phrasing | `app/rules.js`, then `node tests/test_agent.js` and the blind sets |
| Add an assistant tool | `app/agent.js` (`TOOLS`, schema, handler, templates) |

# Architecture · Field Safety Assistant

**Principle: the model routes, the engine decides, the human confirms.** Every safety number the user sees comes from a deterministic engine that is unit-tested in two languages. AI only maps free text to a tool call and never confirms "I'm down" on its own.

---

## 1. Components

```mermaid
flowchart LR
  API[(Organisers' weather API<br/>10-min, UTC)] --> W[core/weather.py<br/>client + variable map]
  W --> BP[build_pack.py<br/>forecast + thresholds + hours]
  CFG[config/<br/>thresholds.csv · variables.json<br/>scenarios.json · tasks.json] --> BP
  BP --> PK[(app/packs/*.json<br/>offline packs)]
  subgraph Phone["Phone · PWA (app/)"]
    UI[index.html<br/>Check · Assistant · Week · Plan · Settings]
    AG[agent.js<br/>tools · dialogue card · templates · job watch]
    RU[rules.js<br/>keyword NLU EN/ES/DE]
    LLM[WebLLM Qwen 3.5<br/>on-device, optional]
    EN[engine.js<br/>GO / DELAY / NO-GO]
    OR[orders.js<br/>work orders · crew plan]
    SW[sw.js<br/>offline cache]
    UI --> AG --> RU
    AG -.unsure.-> LLM
    AG --> EN
    UI --> OR --> EN
  end
  PK --> EN
  subgraph Server["server.py (demo, stdlib)"]
    K[per-person keys]
    EV[/api/event · /api/events/]
    IN[/api/intent → Groq/]
    RP[/api/pack → rebuild from API/]
  end
  AG -.signal, unsure.-> IN
  UI -- events, queued offline --> EV --> G[ground.html<br/>control room]
  RP --> W
  PY[core/engine.py<br/>reference engine] <-. parity tests .-> EN
```

| Layer | Files | Responsibility |
|---|---|---|
| **Data** | `core/weather.py`, `build_pack.py`, `config/*` | Calls the API (one call per site and period), maps API codes to our variables (`ws_100m`→`wind_speed`, …), converts units (`tp` ×6 → mm/h), adds thresholds and working hours, writes a self-contained pack |
| **Decision** | `app/engine.js`, `core/engine.py` | Pure functions over the pack: per-step margins, continuous windows, `assess()` and `week()`. Python is the reference; JS is a line-by-line port that runs on the phone |
| **Understanding** | `app/rules.js`, `app/agent.js` (LLM part) | Text or voice becomes **one tool call** (`check_task`, `find_window`, `conditions_now`, `week_overview`, `report_hazard`, `confirm_down`, `acknowledge`, `help`, plus team tools for managers) |
| **Dialogue & answer** | `app/agent.js` | A "card" stores task, day, time and duration in explicit slots, so a follow-up ("and tomorrow?") changes one slot. The card expires after inactivity. Answers are fixed templates filled with engine numbers (EN/ES/DE) |
| **Watch & alerts** | `app/agent.js`, `index.html` | While a job runs: info → warn ("start coming down") → critical. Then "Got it" or "I'm down". With no confirmation it escalates to ground. Emergency phrases trigger a critical alert and a call-112 prompt |
| **Planning** | `app/orders.js`, Week/Plan views | ERP work orders (CSV) get a verdict at their planned time, the best slot this week inside working hours, assignment to certified technicians without overlaps, and an ERP export |
| **UI** | `app/index.html`, `ground.html` | Mobile-first, large buttons, three languages, offline outbox, control-room view |
| **Transport** | `server.py` | Serves the app. Endpoints: `/api/me`, `/api/event` (phone→ground), `/api/events?since=` (ground polls), `/api/intent` (Groq, key on the server), `/api/pack` (rebuild from API). Keys per technician and manager; the server stamps the sender. 16 KB body limit, keeps the last 500 events |
| **Offline** | `app/sw.js`, packs, WebLLM cache | Network-first and falls back to the cache. After one visit the app, all 12 packs and the model weights work in airplane mode. Messages queue and are marked *delayed* when they arrive |

## 2. The decision rule (`assess`)

Input: the pack, a task (its thresholds and `min_hours`), a planned start, an optional duration, and a horizon (24 h for the technician, 5 days for the manager).

1. **Margins.** For each 10-min step and each rule, compute the normalised distance to the limit. A rule fails if it is negative. Missing data counts as unsafe. Steps outside 08–17 UTC are not workable.
2. **Step OK** = every rule of the task holds at that step (official rule: all variables at the same time).
3. **Feasible start** = a run of `min_hours × 6` consecutive OK steps starting there. Windows are continuous and never split.
4. Verdict:
   - **GO**: the planned window is fully OK. Returns the window and the *latest start*.
   - **DELAY**: the plan fails but a feasible start exists later in the horizon. Returns the *earliest start* and that window.
   - **NO-GO**: no feasible start in the horizon. Returns the main blocking variables.
   - **NO_DATA**: the pack does not cover the requested span.
5. **Our additions** (labelled in the app):
   - The *safest slot* is the feasible start with the largest minimum margin.
   - A *caution* list of rules within 10 % of their limit (configurable; the team agreed to drop it from the demo).
   - The *hazards* list each blocking variable with its value against the limit and how many minutes it fails.

`week()` runs the same logic per local day and task for the manager view: OK or NONE, the windows, and the main hazard.

**Parity:** `tests/test_parity.py` runs 408 plans plus the week matrix through both engines and requires identical output. `tests/test_official.py` checks the thresholds against the official tables and that Python equals JS on all 12 official scenarios.

## 3. Understanding pipeline (and its guard-rails)

```
text ──► rules.js (normalise, repair typos, EN/ES/DE regexes)
          ├─ safety intent (I'm down, emergency, hazard)? → handled by rules only, never by a model
          ├─ confident? → tool call
          └─ unsure → on-device LLM (JSON-schema-constrained, tool list only)  →  (signal) cloud LLM via /api/intent
                     └─ validIntent(): tool ∈ list, task ∈ known tasks, names must appear in the text, model can't emit confirm_down
tool call ──► engine ──► template(lang, numbers from engine)  ──► verifyNumbers() would reject any number not computed by the engine
```

- **Why rules first.** On a laptop GPU the 2B model alone scored 57 % and produced one false "I'm down". With rules in front it reached 98.0 % with zero safety errors (see `eval/EVAL.md`).
- **"I'm down".** It is only accepted from a clear phrase or the button. Doubt ("¿ya estoy abajo?") or a hazard in the same message keeps the watch open.

## 4. Data model (pack)

```jsonc
{ "version": 3, "site": {...}, "scenario": {...}, "now": "...", "t0": "2025-02-22T00:00:00+00:00",
  "step_min": 10, "n": 721,
  "series": { "wind_speed": [..], "wind_gust": [..], "lightning": [..], "precipitation": [..],
              "blade_ice": [..], "temperature": [..], "humidity": [..], "...": [..] },
  "units": {...}, "tasks": { "<task>": { "min_hours": 4, "rules": [{"variable","op","limit"}], ... } },
  "settings": { "workday_utc": [8,17], ... }, "source": "Organisers' weather API ..." }
```

## 5. Deployment concept

| Today (prototype) | Real deployment |
|---|---|
| `build_pack.py` run by hand | Scheduled job per wind farm whenever a new forecast is issued. **One API call per site**, whatever the number of technicians |
| `server.py` on a laptop, shared keys, HTTP | Small container behind HTTPS, company SSO (OIDC), devices enrolled via MDM |
| Work orders as CSV | Connector to SAP PM / IBM Maximo |
| Simulated SMS outbox | SMS gateway (e.g. Twilio or the operator's) for critical escalations only |
| On-device LLM optional (1.3 GB) | Rules work on any phone. The LLM is enabled on capable devices. Cloud LLM is only used with signal, and only weather and task data are sent |

**Cost drivers** (to be quantified with sources in the pitch): one forecast pull per site, a tiny server, free on-device AI, a few cloud LLM calls (cents per site per month), and SMS only for escalations. Scale grows linearly with sites, not with users.

## 6. Tests

| Suite | What it pins |
|---|---|
| `test_parity.py`, `test_engine_cases.py`, `reproduce_examples.py`, `test_official.py` | Engine correctness and official setup |
| `test_agent.js`, `test_dialogue.js`, `test_roles.js`, `test_team_llm.js`, `test_challenge_needs.js` | Understanding, slots, roles, manager/technician needs |
| `test_bugfixes.js`, `test_review2.js`, `review3/run.js` | Every bug reported in team reviews, with a regression test |
| `test_server.py`, `smoke_app.py` | Keys, limits, browser smoke test (Playwright) |
| `eval_rules.js`, `holdout.js`, `score_phrases.js` | 1 M generated sentences, held-out and blind sets |

Run everything with `./run_tests.sh`.

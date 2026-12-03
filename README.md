# Field Safety Assistant · HackSTEM 2026 · Team 2

> **Can I safely perform this task, at this place, at this time?**
> An offline-first mobile assistant for wind-farm field work. It turns the organisers' weather forecast into a **GO / DELAY / NO-GO** decision with the safest window, the latest start and the reason, for both the **site manager** (5-day planning) and the **site technician** (next 24 h).

*Decision support only: final authorisation always stays with a human supervisor.*

---

## Contents
1. [What it does](#what-it-does)
2. [Challenge deliverables](#challenge-deliverables)
3. [Quick start](#quick-start)
4. [Demo script](#demo-script)
5. [Architecture in one picture](#architecture-in-one-picture)
6. [Repository map](#repository-map)
7. [Official challenge setup](#official-challenge-setup)
8. [Tests](#tests)
9. [Known limitations](#known-limitations)
10. [Team, prior work and AI use](#team-prior-work-and-ai-use)
11. [Further documentation](#further-documentation)

---

## What it does

| Role | Question | What the app answers |
|---|---|---|
| **Site technician** (24 h) | "Can I repair the blade tomorrow at 10?" · "Is it safe tomorrow?" · "Main risks?" | GO / DELAY / NO-GO, the blocking variable with value vs. limit, next safe window, latest start |
| **Site manager** (5 days) | "Which days this week work for the crane lift?" · "Who can do it?" | Week view per task, early risk warnings, best day, work orders checked and re-slotted, crew plan with certified technicians |

- **Deterministic engine decides.** All the task's thresholds must hold at the same time across a continuous window (official rules). The AI never decides and never writes a number.
- **Natural language in EN / ES / DE.** Keyword rules always run on the phone. An on-device LLM (Qwen via WebLLM) handles odd phrasing, and with signal the server's local model (Ollama, qwen2.5:7b-instruct) words the answer around fixed cards.
- **Works without signal.** It is a PWA that caches the app and forecast packs, so it runs in airplane mode. Messages queue and send when the signal returns.
- **Watches the job.** Tiered alerts while the technician is up the tower. If "I'm down" never comes, it escalates to the ground (control room view). Emergency phrases ("me he caído", "help") trigger a critical alert and a call-112 prompt.
- **Alerting concept.** In-app banner, vibration and voice, a simulated SMS/data outbox, and a ground escalation channel.

## Challenge deliverables

| Deliverable (brief §9) | Where |
|---|---|
| 1. Prototype | `app/` (phone PWA) + `server.py` (demo server and control room) |
| 2. User journey | Pitch deck · summary in [docs/FIELD_SAFETY_ASSISTANT.md](docs/FIELD_SAFETY_ASSISTANT.md) |
| 3. Technical approach: API/data, alert generation, use of AI | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| 4. Deployment concept: scalability, cost, what it takes to make it real | [docs/ARCHITECTURE.md#deployment-concept](docs/ARCHITECTURE.md#deployment-concept) · business/ (pending: Armando's package) |
| Safety & business impact | business/ (pending: Armando's package): impact workbook, KPI method, acceptance tests (synthetic data, no savings claimed) |

## Quick start

Needs **Python 3.10+** (pandas, numpy) and, for the tests, **Node 18+**.

```bash
./start.sh                        # → http://localhost:8000 (next free port if 8000 is busy) + the Wi-Fi address for a phone
#   first run: creates .venv and installs requirements.txt (pandas, numpy); no system pip needed
#   prints one access key per person (saved to keys.local.json, git-ignored)
#   /             the app      /ground.html   control room      /eval.html   on-device LLM stress test
```

- **On a phone:** open the Wi-Fi address `./start.sh` prints (`http://<laptop-ip>:8000`), enter a key and "Add to home screen". After one visit it works in airplane mode.
- **Pick an official scenario:** go to Settings → *Official scenario*. Technicians only see technician scenarios.
- **Server AI (local, the demo default):** start Ollama first: `OLLAMA_NUM_PARALLEL=4 OLLAMA_KEEP_ALIVE=30m ollama serve` (first time: `ollama pull qwen2.5:7b-instruct`). `./start.sh` finds it and prints `AI: ollama/qwen2.5:7b-instruct`; if Ollama is not running it prints a warning and the phone answers with its rules. Check with `curl localhost:8000/api/health` → `"agent_providers": ["ollama"]`. No cloud key is needed.
- **Fixed demo keys:** `FSA_KEYS="ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss" ./start.sh`
- **Without the script:** `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python server.py` (`PORT=8001` for another port).

Rebuild the forecast packs from the organisers' API (needs internet):
```bash
python3 build_pack.py --scenarios          # the 12 official periods → app/packs/*.json
```

## Demo script
About 60 s, inside the 3-minute pitch. The details are agreed in the team call.
1. **Technician, official scenario:** ask *"Can I do the blade repair at 10?"* → verdict, blocking variable (value vs. limit), next safe window.
2. Change the task or the time ("what if at 14?") → the engine recomputes. The AI only routes the question.
3. **Start job** → tiered alerts → take the signal away → *"I'm down"* queues → it reaches the ground view marked *delayed*.
4. **Manager:** week view → early warnings, best day, work orders re-slotted to safe, certified slots.

A backup video is kept only in case the connection fails.

## Architecture in one picture

```
 Organisers' API ──► core/weather.py ──► build_pack.py ──► app/packs/*.json  (forecast 10-min + thresholds, offline)
                                                                  │
 technician / manager (text·voice, EN·ES·DE)                       ▼
        │                                         ┌──────────── app/ (PWA, runs on the phone) ────────────┐
        ▼                                         │ rules.js  ─┐                                          │
   UNDERSTAND ── keyword rules (always) ──────────┤ LLM on-device (WebLLM) / cloud (server /api/intent)   │
        │                                         │ agent.js: one tool call → engine → template answer    │
   DECIDE ───── engine.js (= core/engine.py) ─────┤ engine.js: GO / DELAY / NO-GO, window, latest start   │
   ANSWER ───── fixed templates, engine numbers ──┤ orders.js: work orders, best slot, crew plan          │
   WATCH ────── alerts → "I'm down" → escalate ───┤ index.html: Check · Assistant · Week · Plan · Settings│
        │                                         └────────────────────────┬──────────────────────────────┘
        ▼                                                                  │ events (queued offline)
   server.py (demo): /api/event · /api/events · /api/pack · /api/intent · per-person keys ──► ground.html
```
The full write-up is in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Repository map

```
app/                 the phone app (PWA, no build step)
  index.html           UI: Check, Assistant, Week, Plan (manager), Settings; alerts; offline outbox
  engine.js            deterministic engine (port of core/engine.py)
  rules.js             keyword understanding EN/ES/DE (always on)
  agent.js             tools, dialogue "card", LLM routing, templates, job watch
  orders.js            work orders (CSV from SAP PM / Maximo), best slot, crew plan
  ground.html          control-room view (events from phones)
  eval.html            on-device LLM benchmark
  sw.js                service worker (offline cache)
  packs/               12 official scenario packs + index
  vendor/web-llm.js    WebLLM runtime (Apache-2.0)
core/
  engine.py            reference engine (Python): margins, windows, assess, week
  weather.py           organisers' API client + variable mapping
build_pack.py        API → offline pack (one call per site and period)
server.py            demo server, stdlib only: static files, keys, events, Groq proxy, pack rebuild
config/
  thresholds.csv       official thresholds (6 tasks) · thresholds_prechallenge.csv = old provisional ones
  variables.json       API code → our variable (ws_100m, wg_100m, lpi, tp, ia_bld1, t_2m, r_100m)
  scenarios.json       official sites × tasks × attempts · tasks.json names (EN/ES/DE)
tests/               parity, edge cases, agent, dialogue, roles, official setup, server, stress, blind sets
docs/                ARCHITECTURE · FIELD_SAFETY_ASSISTANT (full product doc) · MOTOR_CALCULO · RESULTADOS_OFICIALES · TEAM_WORKFLOW
eval/                LLM and rules evaluation rounds + screenshots
ejemplos/            reference GO / DELAY / NO-GO examples, sample work orders and crew
business/            business impact, acceptance tests, pitch slide and jury Q&A
propuestas/          proposed patches not yet applied
```

## Official challenge setup
These come from the HackSTEM challenge details of 2 Dec 2026, checked by `tests/test_official.py`:
- **Variables:** `ws_100m`, `wg_100m` (≤), `lpi`, `tp`, `ia_bld1`, `t_2m`, `r_100m` (<). `tp` is scaled ×6 to mm/h (conservative). *Still to confirm with the mentors: the `tp` step and the `lpi` unit.*
- **Thresholds:** the document's tables for the 6 tasks → `config/thresholds.csv`.
- **Scenarios:** 6 tasks × 2 attempts at Suderdeich, Schonwohld, Natenstedt and Leiferde. Manager tasks run +5 days, technician tasks +1 day.
- **Working hours:** 08–17 UTC, Monday–Sunday. Any step outside them counts as not workable.
- **Results per scenario:** [docs/RESULTADOS_OFICIALES.md](docs/RESULTADOS_OFICIALES.md).

## Tests

```bash
./run_tests.sh      # everything; ~1 min (includes a 1,000,000-sentence stress test)
```
Last full run (2 Dec 2026): **all green**.

| Area | Result |
|---|---|
| Python engine = JS engine | 408/408 plans + week matrix |
| Hand-checked edge cases · reference examples | 20/20 · 3/3 |
| Dialogue · roles · work orders · official setup · challenge needs | 10/10 · 20/20 · 13/13 · 5/5 · 5/5 |
| Team's hard phrases (emergencies, "¿ya estoy abajo?", negations, bad dates) | 55/55 |
| Server (keys, limits) | 4/4 |
| 1 M generated sentences | 95.4 % full match · **0 false "I'm down"** |
| Held-out hand-written · blind sets | 100 % · 99.4 % / 98.0 % |

## Known limitations
- The demo server uses shared keys over plain HTTP. A real deployment needs HTTPS and company SSO.
- The Manager tab is hidden in the UI for technicians. The real access control is on the server.
- Pack age is not checked: the forecast is a fixed 2025 dataset, per the organisers' Q&A.
- The "Caution" margin (near-limit warning) is our addition and is configurable in Settings. The official states are GO, DELAY and NO-GO.
- Impact numbers in `business/` come from synthetic work orders. They show the method and are not proven savings.

## Team, prior work and AI use
**Team 2:** Adrián Fernández López, Aaron Rico Fernández, Alberto Pascau Sáez, Luis Miñano Cerdá, Armando Yahya.

| Who | Main contribution |
|---|---|
| Luis | Prototype, engine, agent, app, server, tests (bulk of the code) |
| Adrián | Questions to the organisers, proposals and team guide, API ↔ pack verification, three QA review rounds |
| Aaron | First prototype idea, engine edge cases, `docs/MOTOR_CALCULO.md`, reference examples |
| Armando | Business impact analysis, acceptance tests, pitch impact slide and jury Q&A |
| Alberto | Repository, integration, coordination, documentation |

- **Prior work (declared, per the T&C):** the prototype was built before the event (27 Nov – 2 Dec) on example thresholds and adapted to the official data on 2 Dec. Its full history is in this repository.
- **AI used for development:** Claude (Claude Code) for writing and reviewing code and documents. **AI used at runtime:** Qwen 3.5 (0.8B/2B/4B) on-device via WebLLM, and Qwen 2.5 7B Instruct on the server via Ollama (local). Neither one makes safety decisions.

## Further documentation
- [docs/GUIA_GIT.md](docs/GUIA_GIT.md): how to clone, commit, add files and open a PR (Spanish, for the team)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): components, data flow, the decision rule, AI guard-rails, deployment and cost concept
- [docs/FIELD_SAFETY_ASSISTANT.md](docs/FIELD_SAFETY_ASSISTANT.md): the full product document (Luis's original README)
- [docs/MOTOR_CALCULO.md](docs/MOTOR_CALCULO.md): how the engine decides (Spanish)
- [docs/RESULTADOS_OFICIALES.md](docs/RESULTADOS_OFICIALES.md): engine answer for each official scenario
- [docs/TEAM_WORKFLOW.md](docs/TEAM_WORKFLOW.md): branches, PRs and the freeze for the final day
- [docs/INTERFACES.md](docs/INTERFACES.md): module contracts (inputs, outputs, units, invariants)
- [AGENTS.md](AGENTS.md): rules for coding agents (branches, contracts, required tests, PRs)
- [code_visualizer/](code_visualizer/): debugging plots, `python3 code_visualizer/visualizer.py logic|checker|scenario`
- [eval/EVAL.md](eval/EVAL.md): language-understanding evaluation rounds
- business/README.md (pending: Armando's package): business impact and acceptance tests

## Branches
- `master`: the team's code and this documentation.
- `archive/pre-luis`: the repository's first scaffold commit, before the team code was imported.
- `archive/local-wip`: the early single-file prototype (`safewindow.py`, `index.html`, `config.json`) and the challenge brief PDF (`doc/`).
- `archive/docs-v1`: an earlier version of this README and `docs/ARCHITECTURE.md`.

# Field Safety Assistant — HackSTEM 2026 (Team 2)

**An offline mobile safety agent for wind-farm field work.** You say what you want to do, in your own words and language. The phone answers **GO / DELAY / NO-GO**, gives the safe window and the latest start, and explains why. It works **without signal**. While you are up the tower, it keeps watching. It warns you in steps and waits for your **"I'm down"**. If that confirmation never comes, it tells the ground.

```
 technician (voice/text, EN·ES·DE)
        │
   UNDERSTAND   on-device LLM (Qwen3.5 via WebLLM, JSON-schema constrained) ── or ── keyword rules (always on, <0.1 ms)
        │        safety words ("I'm down", "I see lightning") skip the model entirely
        ▼
   ACT          deterministic engine: thresholds CSV × 10-min forecast → all limits at once, continuous window
        │        → GO / DELAY / NO-GO  (+ our labelled extras: caution margin, safest slot, latest start)
        ▼
   ANSWER       fixed templates fill in the engine's numbers. The model never writes a number.
        │
   WATCH        job running → info / warn / critical alerts → "Got it" / "I'm down" → no answer ⇒ escalate to ground
                no signal ⇒ messages queue and send when signal returns (ground sees them marked "delayed")
```

**Why this design.** It follows how deployed on-device AI works in the field. Crane AI's EaseHealth is an offline Android assistant for 268 health workers: the model never produces the critical output, and doses are excluded. Kakao Mobility puts Gemini Nano on the phone and uses the cloud only as a backup. Apple's Foundation Models use tool calling to ground answers in app logic. Rule: **the model routes, the engine decides.**

## Documentation

| Document | What is in it |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, decision rule, offline, security, scaling, where to change things |
| [docs/MOTOR_CALCULO.md](docs/MOTOR_CALCULO.md) | The GO / DELAY / NO-GO rule step by step, with checked examples (ES) |
| [docs/RESULTADOS_OFICIALES.md](docs/RESULTADOS_OFICIALES.md) | Engine answers for the 12 official scenarios and assumptions to confirm |
| [eval/EVAL.md](eval/EVAL.md) | How the understanding layer was measured: stress test, blind tests, on-device LLM |
| [ejemplos/REFERENCIA_EJEMPLOS.md](ejemplos/REFERENCIA_EJEMPLOS.md) | The real GO / DELAY / NO-GO example outputs and their fields (ES) |
| [doc/HackSTEM_Proposal_Organized.docx.pdf](https://github.com/pascaupato/Siemens-energy-hackathon/blob/archive/local-wip/doc/HackSTEM_Proposal_Organized.docx.pdf) | The challenge brief (kept on branch `archive/local-wip`) |

## Requirements

- **Python 3.10+** with `pandas` and `numpy` (engine, pack builder, Python tests). `server.py` alone needs only the standard library.
- **Node 18+** for the JS tests.
- Optional: `playwright` + Chromium for the browser smoke test; a WebGPU browser (Chrome) for the on-device LLM.

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install pandas numpy
```

## For the site manager: work orders in, status out (Plan tab)
Import maintenance work orders as a CSV export (SAP PM / IBM Maximo shape: order id, turbine, task, duration, planned start, technician).
Every order gets the engine's GO / DELAY / NO-GO at its planned time. If it does not fit, the app proposes the best slot this week
inside working hours (re-checked GO for the full duration). The manager can move it with one tap and send it to the technician's phone
("My work orders" in Check). The technician's job start, alerts and "I'm down" come back to the order, and **Export for ERP** writes
a CSV with verdict, reason, proposed slot and field status. Sample orders: `ejemplos/work_orders_sample.csv` (made up for the demo).
Today the hand-off to the ERP is a file; with the customer's API it is a connector.

## Run it

```bash
python3 server.py                  # http://localhost:8000  app · /ground.html control room · /eval.html agent stress test
GROQ_API_KEY=... python3 server.py # optional cloud understanding when the phone has signal (key stays on the server)
python3 build_pack.py --lat 52.27 --lon 8.444 --now "2025-06-04 06:00"   # rebuild the offline forecast pack from the organisers' API
./run_tests.sh                     # everything below
```

Open the app on a phone on the same Wi-Fi (`http://<laptop-ip>:8000`) and add it to the home screen. After one visit it works in airplane mode. **Download offline AI** stores the model on the phone: Qwen3.5 2B, ~1.3 GB download, phones with 8 GB RAM. 0.8B is for weaker phones and 4B for laptops.

## Official challenge setup (2 Dec)
Built from the HackSTEM challenge details: official thresholds (`config/thresholds.csv`, 6 tasks), 100 m wind and `r_100m` (`config/variables.json`), the 12 official scenarios (`config/scenarios.json`: 6 tasks × 2 attempts at Suderdeich, Schonwohld, Natenstedt, Leiferde), working hours 08–17 UTC, 5 days ahead for the site manager and 24 h for the technician.

```bash
python3 build_pack.py --scenarios      # downloads the 12 periods from the organisers' API → app/packs/*.json
node tests/official_results.js         # the answer for each scenario → docs/RESULTADOS_OFICIALES.md
python3 tests/test_official.py         # thresholds = document, scenarios, 08–17 UTC, Python = JS on all 12
```
In the app: Settings → **Official scenario** (a technician only sees the technician ones). Header shows site, period and UTC. Results and assumptions to confirm (tp → mm/h, lpi in %): `docs/RESULTADOS_OFICIALES.md`. Logic tests keep using the frozen demo pack (`tests/fixtures/demo_pack.json`) so they do not change with the data.

### Access keys: who is this phone?
Each person has their own key (header `X-FSA-Key`). On first start `server.py` generates random keys, saves them in `keys.local.json` (git-ignored, never commit it) and prints them. Or set them yourself: `FSA_KEYS="ana=...,ben=...,carla=...,david=...,manager=..." python3 server.py`.

| Key | In the app (Settings → Access key) | On the server |
|---|---|---|
| Technician (Ana, Ben, Carla, David) | Check + Assistant; only *their* work orders; no Manager tab | sends own events (the server stamps the sender, so nobody can post as someone else); receives only calls addressed to them |
| Site manager | everything, incl. Manager tab and ground control | reads every event; only one who can call technicians |
| No key | login screen; "Demo without server" only if the server is unreachable | 401 on every `/api/*` |

The app asks for the key on first open; after that it is remembered and works without signal. "Demo without server" only appears when the server cannot be reached.

**The assistant knows who it talks to.** Technician: greets by name, warns when they ask about a task they are not certified for, answers "What do I have today?" with their own jobs, and does not reveal colleagues' plans. Site manager: team questions — "Who can do the crane lift tomorrow?" (certified people, free or busy, plus the weather verdict), "What is Ben doing today?", "How is the crew?" — and everything a technician can ask. Tested in `tests/test_roles.js`.

Limits: bodies over 16 KB → 413, broken JSON → 400, the server keeps the last 500 events (`since`/`next` offsets stay correct). This is a demo gate (shared secrets over plain HTTP), not real authentication: production needs HTTPS and a proper login (e.g. the company's SSO).

## On 3 December
1. Put the official thresholds file in `config/thresholds.csv`. If its columns differ, adapt `engine.read_rows` (one function).
2. Confirm which API variables are the heat index and 2 m humidity, and edit `config/variables.json`.
3. Set the official site and period, then run `build_pack.py`.
4. Run `./run_tests.sh`.

## Tests and numbers (for the pitch)
| What | Result |
|---|---|
| Engine: Python reference vs phone (JS) port | identical on 408 plans + 7-day matrix |
| Keyword understanding, **1,000,000 generated sentences** (EN/ES/DE, typos, no accents, speech-to-text slips, fillers, code-switching) | **95.6 %** full match (tool + task + day + time + duration), 97.2 % right tool |
| Safety phrases (I'm down / hazard reports) | 98.0 % understood · 98.6 % understood or asked back with one-tap buttons |
| **Blind tests** by independent testers (330 real-style phrases, dialect/slang) | 80.6 % and 84.7 % before tuning → 99.4 % / 98.0 % after; false "I'm down" 4 → 0 |
| **False "I'm down"** (the app would stop watching someone still up the tower) | **0** in 1,000,000 |
| Hand-written held-out set (never used for tuning) | 100 % (93 sentences) |
| Bug regressions (long input, keys per person, body limits, "a las 3" = 15:00, "¿y a las 14?" after "¿cuándo?", conversation expires after 15 min) | 8/8 (`tests/test_bugfixes.js`, `tests/test_server.py`) |
| On-device LLM | run `eval.html` on a laptop GPU: compares 0.8B / 2B / 4B and 4 strategies |

How it improved: 45 % → 81 % → 86 % → 92 % → 95 % → 96 % on generated sentences, then two blind rounds. The honest number is ~85 % on brand-new human phrasing. That gap is the LLM's job, and `eval.html` measures it. See `eval/EVAL.md`.

## Files
`app/` is the phone app (PWA, no build step):
- `engine.js`: GO/DELAY/NO-GO
- `rules.js`: keyword understanding
- `agent.js`: tools, LLM, alerts
- `index.html`: the app
- `ground.html`: the control room
- `eval.html`: the LLM stress test

`core/` holds the Python reference engine and the API client. `build_pack.py` builds the offline pack. `server.py` is the demo server, standard library only. `tests/` holds the parity, agent, stress, held-out, blind and browser tests.

Also:
- `config/`: what changes on challenge day. `thresholds.csv` (rules per task), `variables.json` (API names → engine names, units, scaling), `tasks.json` (names EN/ES/DE, role, priority), `scenarios.json` (official sites and periods).
- `app/packs/`: offline forecast packs for the 12 official scenarios. `app/pack.json` is the default pack.
- `docs/`: architecture and engine documentation (see the table above).
- `ejemplos/`: reference outputs and sample work orders / crew.
- `eval/`: stress-test reports.
- `propuestas/`: proposed patches not yet applied (e.g. missing data reported as a hazard in the Python engine).

## Repository history
`master` holds the team's code. Earlier content of this repository is kept on two branches: `archive/pre-luis` (the first scaffold commit) and `archive/local-wip` (the early single-file prototype `safewindow.py` + `index.html`, and the challenge brief PDF).

*Prototype. Decision support only: final authorisation stays with a human, as the challenge requires.*

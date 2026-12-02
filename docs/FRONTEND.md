# Frontend (app/) on the server checker

The phone no longer decides from its own copy of the rule. The server holds the solver and the checker (contract 2.0); the phone keeps their rows and answers from them.

## Data

| What | Where it comes from | When |
|---|---|---|
| Can-start rows, one per job (`GET /api/checker`) | server checker | every `refreshMin` minutes with signal (Settings, default 15) |
| One job's row (`GET /api/checker?job=…&refresh=1`) | server checker, recomputed | right before a verdict about that job, with signal |
| Reasons and weather (`GET /api/reasons`) | server reason cache: the asked step plus the next hours | with the rows; used only for wording ("why", "what's the weather"), never for a verdict |
| Conversation (`POST /api/chat`) | server agent | only for messages that `rules.js` cannot classify, with signal |

Without signal every answer comes from the stored rows and says how old they are. The first start needs signal: a first-start screen downloads the rows before the app opens. Rows are stored per site, scenario time (`now`) and role, so another scenario never reuses them.

`hours` is 48 for a technician and 144 for the site manager, so a row always covers the start plus the horizon (24 h / 120 h).

## Files

| File | Job |
|---|---|
| `app/api.js` | the client: fetch, store, refresh, row on demand, `verdict()` (= `core/checker.verdict`), chat |
| `app/rowengine.js` | the same functions the app used from `engine.js` (`assess`, `week`, time-zone helpers), computed from the server rows |
| `app/rules.js` | understands every message first, online and offline; safety phrases (emergency, "I'm down", hazards) never reach a model |
| `app/agent.js` | dialogue and wording. Unclassified messages go to `/api/chat` with the whole conversation when there is signal |

## Rules first, then the server agent

1. Every message goes through `rules.js`, with or without signal.
2. Safety phrases are handled on the phone (alerts, ground, 112). No model is ever asked. `/api/chat` repeats the same check as a second guard.
3. When the rules are sure (task and intent are clear), the phone answers from the job's row, refreshed first when there is signal.
4. When they are not sure: with signal, `/api/chat`. Without signal, the on-device model if someone downloaded it (WebLLM, optional, off by default, Assistant tab), otherwise "I didn't get that" with buttons. A model never confirms "I'm down" and never gives a verdict: it only picks the tool.

## engine.js: not used by the app

`app/engine.js` is no longer loaded by `index.html`. It stays only because the parity tests (`tests/test_parity.py`, the agent tests in node) still run on it. `tests/test_api_client.js` checks that `rowengine.js` on the server rows gives the same status, window, latest start and earliest start as `engine.js` on the pack.

It can be removed later, or replaced by an autoregressive model of the weather variables that fills the rows when there is no signal for a long time.

## Tests

`python3 tests/test_api_client.py` (in `run_tests.sh`): the stored-row verdict equals `core/checker.verdict` on the 12 official packs (24 h and 120 h); `rowengine.js` equals `engine.js`; the client refreshes after X minutes, asks for a job's row when online, answers from the stored row with its age when offline, and sends the whole conversation to `/api/chat`.

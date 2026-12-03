# Server API (contract 2.1)

`server.py` is a `ThreadingHTTPServer` with a listen backlog of 128 (the stdlib default of 5 stalls about 100 simultaneous phones): every request runs in its own thread over one shared, thread-safe `Sites` object (one Checker + LogicSolver per site, see `docs/INTERFACES.md` §5–§6b). Every request carries `X-FSA-Key` except `/api/health` and static files. The server resolves the person and their **role** (`technician` | `manager`); the client never sends its own role. Bodies are JSON, 16 KB limit (128 KB for `/api/chat`). Times are ISO-8601 UTC; `now` is optional everywhere (default: the server clock, or `FSA_NOW` in tests).

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/health` | (no key) | `{ok, contract, uptime_s, agent_providers}` |
| `GET /api/me` | | `{id, name, role}` |
| `GET /api/checker` | `job=a,b&site=&now=&from=&to=` or `hours=` (0–240) `&refresh=1` | rows of the Checker's can-start matrix **S** for each job, plus `go` = `can_start(job, now)` (GO / DELAY with options / NO_GO / NO_DATA) |
| `GET /api/solver` | same parameters | rows of the LogicSolver's conditions-met matrix **OK** |
| `GET /api/reasons` | `job=a,b&site=&now=&from=` (default now) `&hours=` (default 24, 0–240) | per job a fail-code string (one char per 10-min step) + the raw forecast. See below |
| `POST /api/chat` | `{messages: [{role, content}], provider?, now?, site?}` | `ChatReply`: `{message, guard, tool_calls, provider, model, steps, contract}`. 400 bad input · 503 no model key · 502 model API error |
| `POST /api/explain` | `{site, now, job, start, lang}` (`lang` en/es/de) | `{text, guard, lang, tool_calls, provider, model, steps, site, now, job, start, cached}`: 2–4 sentences on why `job` at `start` gets its verdict, from the server agent with a fixed prompt and only `check_job`, `job_limits`, `can_start`, `checker_rows`. Same number/verdict guards as `/api/chat`, and no answer without a `check_job` result (`guard: "no_check"`). Cached per (site, now, job, start, lang, role). A technician may ask only about technician jobs (403). 400 bad input · 503 no model key (the phone shows its rules text) · 502 model API error |
| `POST /api/intent` | `{text, system, schema}` | one tool call as JSON (cloud LLM; only when the phone has signal) |
| `POST /api/event` · `GET /api/events?since=N` | | job start, alerts, "I'm down", escalations, **`report` / `conditions`** (hazard seen on site: `hazard`, `risk` = `high` (phone already said come down) or `ground` (ground decides), `confidence`, `wx` {temperature, humidity, blade_ice}, optional `photo` = one image data URL, JPEG/PNG/WebP, up to 600 KB; only this type may carry a photo or exceed 16 KB; the newest 30 photos are kept, older events keep their text with `photo_dropped`); ground's decision is a `call` with `order` (`down` | `continue` | `call`) and `texts` {en, es, de}; ground view polls `events` |
| `GET /api/pack` | `lat=&lon=&now=` | rebuilds the forecast pack from the organisers' API (needs internet) |

`refresh=1` forces a recompute of that row (`Checker.refresh`); otherwise the server calls `Checker.ensure`, which only recomputes when the window moved. Concurrent requests for the same row are coalesced (1–2 recomputes for many callers).

## `GET /api/demo-users`: demo user switch

`FSA_DEMO_LOGIN=1` (start.sh's default) turns it on; otherwise 404 and the app keeps the key screen. Only the **site manager's** key gets the list (`{users: [{id, name, role, key}]}`); a technician gets 403, no key 401. The app asks for it after the manager signs in, stores it on the device, and from then on the sign-in screen and Settings switch user with one tap. Every other request is still authenticated with the picked user's own key, and the role checks are unchanged.

**Risk:** whoever holds the manager key, and any device where the manager signed in once, can act as every user. Fine for a demo; set `FSA_DEMO_LOGIN=0` for real use.

## `/api/reasons`: why a job can't start (a cache for the phone)

```json
{"site": "suderdeich", "now": "...", "contract": "2.0",
 "t0": "2025-02-22T06:00:00Z", "step_min": 10, "n": 144, "data_until": "...",
 "codes": {".": "all conditions hold", "0-9a-z": "index of the first failing condition",
           "w": "only working hours fail", "?": "first failing condition has no data"},
 "working_hours": {"start": "08:00", "end": "17:00", "tz": "UTC", "days": ["Mon", "...", "Sun"]},
 "var_codes": {"1": "meets all its conditions", "0": "fails one", "?": "no forecast"},
 "jobs": {"crane": {"fail": "0000www....", "min_hours": 4,
                    "var_order": ["wind_speed", "wind_gust", "...", "work_hours"],
                    "vars": {"wind_speed": "1111111....", "wind_gust": "0000111....", "work_hours": "0000001...."},
                    "conditions": [{"i": 0, "variable": "wind_speed_100m", "op": "<", "limit": 10, "unit": "m/s"}]}},
 "weather": {"wind_speed_100m": {"unit": "m/s", "values": [7.1, 7.4, null]}}}
```

- `t0` and `data_until` are ISO UTC; `data_until` is the **exclusive** end of the data.
- `working_hours` is `config/logic.json` as the solver uses it (the one source; the default is the challenge's 08–17 UTC, every day). A job window must lie entirely inside it. Packs carry the same as `settings.workday` ([start, end] in hours) and `settings.working_hours`. Change it there, never in code: `tests/test_working_hours.py` checks that a 09–16 config changes Python and JS identically.
- Working hours are never given as a *cause*: when only they stop a start, cards and texts say the next safe window ("Next safe window: Sat 08:00–17:00 UTC (start by 12:00 UTC)"); the verdict card then has `reason: null` and the window card has no failing work-hours row.
- A `.` at step k is exactly the OK bit of `/api/solver` at that step (tested).
- `vars`: one boolean matrix row per variable the job uses (several conditions on one variable are ANDed). The AND of all rows is the OK row (tested). The phone shows it as a scrolling table: time as rows, variables as columns, so the reason a job can't start is visible per variable.
- **Cache use:** the phone asks for the value it needs and gets that step plus the next `hours` (24 h by default). It stores the answer and serves the "why not?" view from it while offline. Technicians should fetch `hours=48`, managers `hours=144`, to cover their full horizon.

## Message flow on the phone: rules first

```
message ─► app/rules.js ──classified──► answer locally (cached checker rows + reasons)
                │
                └─unclassified + signal──► POST /api/chat (server agent)
                └─unclassified, no signal─► fixed "can't answer offline" text
```

- With or without signal, **every message goes through `rules.js` first**. Only what rules can't classify reaches the AI.
- Emergency phrases and "I'm down" never reach a model (also enforced on the server by `ai/safety.py`).
- **First boot needs signal**: the first-boot page downloads checker rows and reasons. After that the phone works from what it stored and refreshes whenever it has coverage.
- `app/engine.js` is **no longer used** by the phone (the stored checker rows replace it). It is kept for the parity test only. It can be removed later, or replaced by an autoregressive model for the time-series variables.

## `/api/chat`: the agent loop

This follows the pattern of "How to build an agent" (ampcode.com/notes/how-to-build-an-agent): one loop, an LLM, and a list of tools.

```
loop:
  reply = LLM(system, messages, tools)
  if reply asks for tools:
      for each call: validate → run → append {tool_result}
      continue
  return reply text
```

Implemented in `ai/` (contract: `docs/INTERFACES.md` §10).

- **Tools (read-only):** see [Tools](#tools-read-only) below.
- **Model:** the demo runs on **Ollama, local** (`qwen2.5:7b-instruct`, see [Models](#models)). Cloud providers (Groq, Anthropic, OpenAI) stay in the code, are optional, and are used only when their key is set.
- **Cost:** no API cost with the local model; the loop sends about 1.4k prompt tokens per round (two rounds).
- **Guard-rails:**
  1. Tool names and arguments are checked; errors go back to the model.
  2. Emergency phrases and anything about being down are answered with fixed text before any model runs (patterns from `app/rules.js`). The model can never confirm "I'm down".
  3. Every number in the answer must come from a tool result or the user, and every verdict word from a tool. Otherwise the server answers with a fixed template.
- **Limits:** at most 6 model rounds per request, 40 messages in (20 sent to the model), 4000 characters each.

## Structured answers: `{text, cards}` (contract 2.1)

`/api/chat`, `/api/explain` and their `/stream` versions answer with **cards** plus a short **text**.

- **Cards** are built by the server from the tool results (`ai/cards.py`), never from the model's text. The same input gives byte-identical cards. The phone builds the same cards from its own data when there is no model or no signal (`app/cards.js`; `tests/test_cards_parity.py` checks this on the 12 packs). One renderer (`Cards.html`) uses the Details table markup.
- **Text** is 1–2 short, plain sentences for a field technician. The model only words the answer: it never decides. A sentence with a number the cards do not show is removed (`agent.card_guard`). A verdict word the cards do not show replaces the text with a fixed lead ("Here is the check." in EN/ES/DE).
- **Formats on the phone:** times "HH:MM UTC", dates "Thu 16 Mar", units from `config/variables.json`, fixed decimals per variable, labels in EN/ES/DE.

| Card | Fields | When |
|---|---|---|
| `verdict` | `job, name{en,es,de}, status, start, end, latest_start, earliest_start, reason{at, variable, op, limit, value, unit}, better, blocking` | any job check (`check_job`, `window_report`) |
| `window` | `job, start, end, rows[{variable, rules[{op, limit}], unit, min, max, worst, ok, hours_utc?}]` | with every verdict inside the data (same logic as `app/details.js`) |
| `options` | `job, options[{start, end, until}]` | DELAY: the other windows (= `delay_options`) |
| `weather` | `site, step_min, variables[{variable, unit}], rows[{time, values[]}]` | `weather` tool |
| `limits` | `job, name, min_hours, working_hours_utc, conditions[{variable, op, limit, unit}]` | `job_limits` for one job that has no verdict card |
| `no_data` | `job\|null, from, to, available_from, available_to` | the request is outside the forecast (now → end of data). It replaces the window or weather table: no guess |

Times in cards are `YYYY-MM-DDTHH:MMZ` (UTC).

**Paths** (`path` in the answer):

- `fast`: the server maps the question with keywords (`ai/fast.py`: job and day/time in EN/ES/DE, or weather and the variable). It calls the tools itself and makes **one** short model call with no tool schemas (cards as compact JSON, at most 80 tokens). `/api/explain` always takes this path. Answers are cached per (site, now, role, intent, lang, model).
- `agent`: questions the keywords cannot map go through the tool loop below. The cards come from the same tool results, so a question gets the same cards on both paths.
- `safety`: emergency / "I'm down" phrases get fixed text and no model call.

`FSA_FAST=0` turns the fast path off.

### `POST /api/refine/stream`: rules → AI (server-sent events)

Body `{question, rules_text, card, cards, now, site, lang}`. `card` is the phone's card request: `{kind: "job", task, start}` or `{kind: "weather", from, hours?, variables?, task?}` (`task` = the job whose limits apply to a weather answer); `cards` are the cards the phone already shows. The server rebuilds the cards with its own checker; if they differ from the phone's, **the server's win** (event `cards` carries `{cards, mismatch: true}`) and the difference is logged. Then the model writes 2–4 short sentences to the worker's actual concern (`delta` events), with the same guards as chat plus the limit-claim guard ("over / within the limit" and "wait" / "you can work" must match the data, clause by clause). `done` = `{text, guard, mismatch, path: "rules+ai", provider, model}`. No model → 503 JSON, and the phone keeps its rules answer; the phone gives up after 20 s.

### `POST /api/chat/stream`, `POST /api/explain/stream` (server-sent events)

Same bodies as `/api/chat` and `/api/explain`. The answer is `text/event-stream`:

```
event: cards   data: [ ...cards... ]                       at once, before the model runs
event: delta   data: "DELAY: wait until 08:30 UTC."         one guarded sentence each
event: done    data: {"text", "guard", "path", "cached"}    the cleaned text
```

The guard runs per sentence: the model's tokens are buffered until `. ! ?` or a newline, and a sentence that breaks the guard is dropped. Errors before the first event are plain JSON (400 / 401 / 403 / 503 / 502). A failure in the middle sends `event: error`. The phone reads the stream with `fetch` + `ReadableStream` (`app/api.js: chatStream / explainStream`). It shows the cards at once, then a typing indicator, then types the sentences in. If the stream fails it uses `/api/chat` (or `/api/explain`), and if that fails too it uses its rules.

## Tools (read-only)

No tool writes anything, posts an event or creates an order (`tests/test_ai_structured.py` checks this: no file is opened for writing, no network call, no action names). The AI never acts.

| Tool | Arguments | Output | Card |
|---|---|---|---|
| `check_job` | `job, start?, horizon_h? ∈ {24, 120}` | `Checker.check`: GO / DELAY / NO_GO / NO_DATA, earliest start, windows | verdict + window (+ options), or no_data |
| `can_start` | `job, time` | one cell of S: true / false / null | — |
| `checker_rows` | `jobs?, from?, to?` | when each job can start (intervals) | — |
| `logic_rows` | `jobs?, from?, to?` | when all conditions of each job hold | — |
| `job_limits` | `job?` | conditions, units, minimum hours, working hours | limits |
| `weather` | `site?, from?, to?, step = "1h" \| "10m", variables?` | forecast rows with units. Hourly by default (≤ 144 h); 10-minute rows only when the user asks (≤ 24 h). Outside the data: `status: NO_DATA` | weather or no_data |
| `delay_options` | `job, start?` | the other windows in the horizon where the whole job fits | options |
| `window_report` | `job, start?` | per condition: limit, worst value, min–max, ok | verdict + window |
| `best_window` | `job, start?` | the start with the largest minimum margin, if clearly better | (in verdict.better) |
| `first_failure` | `job, time?` | the first step in the job window that is not safe, and why | (in verdict.reason) |
| `list_jobs` | `role?` | job ids, names EN/ES/DE, min hours, role | — |
| `list_scenarios` | — | the 12 official scenarios | — |
| `site_info` | — | site name, coordinates, data range, now | — |
| `forecast_age` | — | minutes since the rows were refreshed, data end | — |

## Models

`ai/providers.py`. **Demo default: Ollama on this computer** (no cloud key). Order when several are configured: `GROQ_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, then **Ollama** (`OLLAMA_MODEL`, `OLLAMA_BASE_URL` default `http://localhost:11434/v1`, optional `OLLAMA_API_KEY`). `AI_PROVIDER` (or `FSA_AGENT_PROVIDER`) overrides the order. Every provider runs at temperature 0. `start.sh` turns Ollama on when it answers on 11434 and no cloud key is set, and prints `AI: ollama/<model>`. `GET /api/health` lists `agent_providers` and `agent_models`.

## Possible next steps

1. Roles enforced on the server (403 for technicians on manager-only views).
2. Version prefix `/api/v1/…`.
3. Rate limit on `/api/chat`, the only endpoint that costs money.

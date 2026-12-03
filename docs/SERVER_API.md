# Server API (contract 2.0)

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

## `/api/reasons`: why a job can't start (a cache for the phone)

```json
{"site": "suderdeich", "now": "...", "contract": "2.0",
 "t0": "2025-02-22T06:00:00Z", "step_min": 10, "n": 144, "data_until": "...",
 "codes": {".": "all conditions hold", "0-9a-z": "index of the first failing condition",
           "w": "only working hours fail", "?": "first failing condition has no data"},
 "var_codes": {"1": "meets all its conditions", "0": "fails one", "?": "no forecast"},
 "jobs": {"crane": {"fail": "0000www....", "min_hours": 4,
                    "var_order": ["wind_speed", "wind_gust", "...", "work_hours"],
                    "vars": {"wind_speed": "1111111....", "wind_gust": "0000111....", "work_hours": "0000001...."},
                    "conditions": [{"i": 0, "variable": "wind_speed_100m", "op": "<", "limit": 10, "unit": "m/s"}]}},
 "weather": {"wind_speed_100m": {"unit": "m/s", "values": [7.1, 7.4, null]}}}
```

- `t0` and `data_until` are ISO UTC; `data_until` is the **exclusive** end of the data.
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

- **Tools (read-only, talk only to the Checker):** `can_start`, `checker_rows`, `logic_rows`, `check_job`, `job_limits`.
- **Model:** default **Groq `llama-3.1-8b-instant`** (the one the pitch costs assume), set with `GROQ_MODEL`. If Groq rejects the model (retired or not on the plan), the server switches to `GROQ_FALLBACK_MODELS` (default `openai/gpt-oss-20b`). Order if several keys exist: `GROQ_API_KEY`, then `ANTHROPIC_API_KEY`, then `OPENAI_API_KEY`. `FSA_AGENT_PROVIDER` overrides. Keys live only in the server env.
- **Cost:** about 2.3k input + 0.1k output tokens per question (two model rounds).
- **Guard-rails:**
  1. Tool names and arguments are checked; errors go back to the model.
  2. Emergency phrases and anything about being down are answered with fixed text before any model runs (patterns from `app/rules.js`). The model can never confirm "I'm down".
  3. Every number in the answer must come from a tool result or the user, and every verdict word from a tool. Otherwise the server answers with a fixed template.
- **Limits:** at most 6 model rounds per request, 40 messages in (20 sent to the model), 4000 characters each.

## Possible next steps

1. Roles enforced on the server (403 for technicians on manager-only views).
2. Version prefix `/api/v1/…`.
3. Rate limit on `/api/chat`, the only endpoint that costs money.

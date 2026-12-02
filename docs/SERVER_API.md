# Server API (v1, draft)

Every request carries `X-FSA-Key`. The server resolves the person and their **role** (`technician` | `manager`), so the client never sends its own role. Bodies are JSON with a 16 KB limit. Every data response includes `meta: {source, fetched_at, data_age_min, grid_point}`.

| Endpoint | Role | Request | Response |
|---|---|---|---|
| `GET /api/health` | any (no key) | | **exists:** `{ok, contract, uptime_s, agent_providers}` |
| `GET /api/me` | any | | `{id, name, role}` (exists) |
| `GET /api/catalog` | any | | sites, jobs visible to the role (names EN/ES/DE, `min_hours`), variables and units |
| `POST /api/forecast` | any | same body as the organisers' API: `{from, to, coordinates[], variables[]}` | same shape as the organisers' API. Served from the cache when it covers the range, otherwise fetched **once for every coordinate** (the API accepts several points per call) and cached |
| `POST /api/check` | any | `{site \| lat,lon, task, start, hours?, horizon_h?}` | `assess()`: `status` GO / DELAY / NO_GO / NO_DATA, `window`, `latest_start` / `earliest_start`, `hazards_in_plan`, `safest`, plus the `S` row of the matrix for the horizon |
| `POST /api/matrix` | manager | `{site, from, to, tasks?}` | the GO / DELAY / NO-GO matrices from `core/checker.py` (data cached per site by `core/consumer.py`) |
| `GET /api/week?site=&tasks=` | manager | | `week()`: per day and job, OK/NONE, windows, main hazard |
| `POST /api/chat` | any | **exists:** `{messages: [{role, content}], provider?, now?}` (128 KB limit) | `ChatReply`: `{message, guard, tool_calls, provider, model, steps, contract}`. 400 bad input · 503 no model key · 502 model API error |
| `POST /api/event` · `GET /api/events?since=` | any / filtered by role | | exist: job watch, "I'm down", escalation to ground |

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

- **Tools:** `logic_matrix` (engine intervals), `check_job` (checker verdict + windows), `job_limits` (thresholds per job).
- **Model:** whichever key the server has (`ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`); `FSA_AGENT_PROVIDER` picks one.
- **Guard-rails:**
  1. Tool names and arguments are checked; errors go back to the model.
  2. Emergency phrases and anything about being down are answered with fixed text before any model runs (patterns from `app/rules.js`). The model can never confirm "I'm down".
  3. Every number in the answer must come from a tool result or the user, and every verdict word from `check_job`. Otherwise the server answers with a fixed template.
- **Limits:** at most 6 model rounds per request, 40 messages in (20 sent to the model), 4000 characters each.
- **Offline:** the phone never depends on `/api/chat`. Without signal, `rules.js` + `engine.js` answer locally with the cached pack.

## Suggestions beyond the four requested endpoints

1. `/api/catalog`: so the client doesn't hard-code jobs, sites or units.
2. `/api/matrix` and `/api/week`: the manager view comes straight from the cached matrix.
3. **Data age in every response** (`meta.data_age_min`): the Q&A accepts cached forecasts "with clear warnings".
4. **Roles enforced on the server:** a 403 for a technician on manager-only endpoints.
5. **Version prefix** `/api/v1/…`, so the client and server can change separately.
6. **Rate limit on `/api/chat`**: it is the only endpoint that costs money (Groq).

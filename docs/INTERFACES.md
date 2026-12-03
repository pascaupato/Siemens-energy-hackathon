# Interface contracts (v2.1)

Every module has one job and a fixed input/output shape, so any implementation can be swapped as long as it keeps the contract. The machine-readable version is `core/interfaces.py` (`CONTRACT_VERSION`). The tests listed in each section enforce the contract.

**Change rule:** a change to a signature, a shape, a unit or an invariant must update this file, `core/interfaces.py` (bumping `CONTRACT_VERSION`: major if callers break, minor if it only adds something) and the enforcing test, all in the **same commit**. If the tests don't change but behaviour does, the change is wrong.

```
DataSource ─► consumer.Consumer ─► engine.LogicSolver ─► checker.Checker ─► /api/checker · /api/solver · /api/reasons
 raw data       Block (cached)       OK matrix (J × T)      S matrix (J × T)      phone (stores S rows, answers offline)
                                     update_row(job)        refresh(job), check, can_start, rows
                                                                  ▲
               core/sites.Sites: one solver + one checker per site, kept in server memory, shared by every request thread
                                                                  │
                         ai/tools.py (talks ONLY to the checker) ◄── ai/agent.py (loop) ◄── ai/providers.py ◄── /api/chat
```

## 1. Shared conventions

| Item | Definition |
|---|---|
| Time | UTC everywhere. One **step** = 10 min. `step_index(ts)` = `floor(unix_ns / 600e9)`, `step_time(k)` is its inverse (`core/logic_engine.py`) |
| Ranges | Always half-open `[start, end)`, in steps or timestamps. The organisers' API's `to` is inclusive: only `api_source` handles that |
| Missing data | `NaN`. A literal over NaN is **false** (unsafe) |
| Variables and units | `wind_speed`, `wind_gust` m/s · `lightning` % (0–100, steps of 10) · `precipitation` mm/h (API `tp` per 10 min × 6) · `blade_ice` kg/m² · `temperature` °C · `humidity` % · `work_hours` 0/1 (08–17 UTC). Mapping: `config/variables.json` |
| Jobs | One file per job type in `config/jobs/<id>.json`: `{id, name{en,es,de}, short, role, priority, min_hours, working_hours_utc, conditions:[{variable, op, limit}], source}`. Row order: `config/jobs/_order.json`. Ids: `site_access`, `major_corrective`, `crane`, `blade_replacement`, `blade_delamination`, `inspection`. The conditions must equal `config/thresholds.csv` (test) |
| Matrix layout | Rows = jobs (in `Matrix.jobs` order), columns = steps from `k0` |

## 2. `DataSource` (callable)

`source(lat, lon, a, b) -> dict[str, np.ndarray]`

- **Output:** each array has `len == b − a` and dtype float, in the units of §1. Variables it doesn't have may be left out. It must **not** add `work_hours`.
- **Implementations:** `consumer.api_source` (organisers' API), `consumer.pack_source(pack)` (one pack), `consumer.local_packs_source(dir)` (packs first, API if they don't cover the range, packs-only with NaN if the API fails).
- **Enforced by:** `test_interfaces.py`, `test_logic_engine.py::test_consumer_cache`.

## 3. `consumer.Consumer` (`DataProvider`)

`get(lat, lon, start, end, variables=None, now=None) -> Block(k0, series)`

- **Output:** `Block.k0 == step_index(start)`, `Block.n == step_index(end) − k0`. `series` has every variable from the source, plus `work_hours`.
- **Cache invariants:**
  1. Two requests that overlap the cached range only fetch the missing steps (`fetched_steps` counts them).
  2. A result from the cache is identical to a fresh fetch.
  3. `evict(now)` drops every entry whose last step `< step_index(now)`.
- **The only module that talks to the data.** Nothing else calls `weather.py` or reads packs for weather.
- **Enforced by:** `test_logic_engine.py::test_consumer_cache`, `test_interfaces.py`.

## 4. `logic_engine` (pure functions)

| Function | Input → output |
|---|---|
| `Literal(variable, op, limit).eval(x)` | float array → bool array. `op ∈ {<, <=, >, >=}`. NaN → False |
| `ok_matrix(jobs, series, n)` | → bool `J × n`. `OK[j,t] = ⋀ literals of job j at t` |
| `run_lengths(ok)` | → int32 `J × n`. `R[j,t]` = consecutive OK steps from `t` |
| `Matrix.starts()` | → bool `J × n`. `S = R ≥ need_j`, with `need_j = round(min_hours · 6)` |

- **Invariants:** `S ⇒ OK`. No state, no I/O.
- **Enforced by:** `test_logic_engine.py::test_matrices_and_work_hours` (identical to `old_engine.step_ok` / `feasible_starts` on the 12 official packs), `test_parity.py` (Python = `app/engine.js`).

## 5. `engine.LogicSolver` (`Solver`): the one OK matrix

`LogicSolver(consumer, lat, lon, jobs=None, start=None, days=10, steps=None, align_day=True)`, one per site, kept in server memory.

- **State:** `ok` bool `J × n` (rows = jobs in `ids` order, columns = steps from `k0`). The window starts at 00:00 UTC of `start`'s day and lasts `days` days (or `steps` columns). `n_data` = first column without data. `updated[job]` = wall time of that row's last update.
- `update_row(job, since=None) -> row` recomputes **only that row** from the consumer (cached data). `update_all()` = `update_row` for every job. `update_row_at` also returns the `k0` the row belongs to.
- `advance(now) -> bool` moves the window to `now`'s day; every row is then stale.
- `row(job)`, `snapshot()`, `matrix()` are copies, read under the row's lock.
- `reasons(jobs, a, b, variables)` → `{fail: {job: str}, weather: {variable: [float|None]}}` for columns `[a, b)`. `fail` uses `logic_engine.fail_codes`: `.` all hold, `0-9a-z` index of the first failing condition (literal order = `conditions` order), `w` only working hours fail, `?` the first failing condition has no data.
- **Threads:** one lock per row, plus a data lock for the consumer. Lock order everywhere: row locks (by index), then the data lock. Coalescing: `update_row(job, since)` reuses a row another thread finished after `since`, so N simultaneous refreshes recompute it once or twice.
- `engine.matrix(jobs, block)` and the stateless `engine.Engine` stay as pure helpers.
- **Enforced by:** `test_logic_engine.py` (= `old_engine` on the 12 official packs, row updates touch one row, window moves, fail codes), `test_concurrency.py`, `test_interfaces.py`.

## 6. `checker.Checker` (`StartChecker`): the one S matrix

`S[j, t] = OK[j, t] ∧ … ∧ OK[j, t + need_j − 1]`, with `need_j = min_hours · 6`. Every verdict comes from one S row and a column (`checker.verdict`, a pure function; the phone runs the same one):

```
NO_DATA  c < 0 or c + need > n_data
GO       S[j, c]                                                   can start now and finish its window
DELAY    ¬S[j, c] and S[j, t'] for some c < t' ≤ c + H − need     the first such t' is earliest_start; all of them are the options
NO_GO    otherwise                                                 H = 24 h technician, 120 h site manager
```

| Method | Contract |
|---|---|
| `refresh(job=None, now=None)` | `solver.update_row(job)` then derive only that S row (all rows if `job` is None). `now` moves the window |
| `ensure(job, now=None)` | refresh only if the row was never derived for the current window |
| `can_start(job, t) -> bool \| None` | one cell of S. None = outside the window or no data |
| `row(job, start=None, end=None) -> StartRow` | `{job, kind:"can_start", t0, step_min, n, starts:"0101…", need_steps, min_hours, data_until, updated, data_age_s}` |
| `rows(jobs, start, end)` · `ok_rows(jobs, start, end)` | 1..n rows of S · of the solver's OK (`kind:"conditions_ok"`, `ok` bits) |
| `check(job, start, horizon_h) -> CheckResult` | below |

```jsonc
{ "job": "crane", "start": "2025-02-22T08:00:00+00:00", "horizon_h": 24, "status": "DELAY", "min_hours": 4.0,
  "earliest_start": "2025-02-22T08:30:00+00:00",          // only for DELAY
  "windows": [ { "start": "...", "end": "...", "latest_start": "...", "hours": 8.5 } ] }   // every stretch ≥ min_hours in the horizon
```

- **Invariants:** `S ⇒ OK`. Verdicts equal `old_engine.assess(...)["status"]`. `data_until` is the exclusive end of data (ISO UTC).
- **Threads:** one lock per S row; a window move takes every row lock; a row derived for an old window is never written into the new one.
- **Enforced by:** `test_logic_engine.py::test_verdicts_vs_assess`, `::test_check_and_cells`, `::test_verdict_cases`, `test_concurrency.py`, `test_interfaces.py`.

### 6b. `core/sites.Sites`

`Sites(source=None, sites=None, days=10)`: sites from `config/scenarios.json`, one shared consumer (local packs, then the API; `FSA_OFFLINE=1` = packs only). `checker(site, now)` creates that site's solver + checker once (under a lock) and moves its window to `now`'s day. `Sites.now(value)` = value, `FSA_NOW` or the clock, as the ISO time of its 10-min step.

### 6c. The phone

It stores S rows (`/api/checker`) and reason rows (`/api/reasons`). With signal it refreshes every row every ~15 min, and before answering about one job it asks for that row with `refresh=1`. Without signal it answers from the stored row with `verdict()` and says when the row was updated. Messages go through `rules.js` first; only what rules can't classify goes to `/api/chat`.

## 7. `old_engine` (frozen)

`assess()`, `week()`, `margins()`, `hazards()` are the previous engine, still used by `build_pack.py` and the phone's parity tests. It takes its rule from `logic_engine` (`Literal`, `run_lengths`). Don't add features here. New logic goes in `checker` / `engine`.

## 8. `code_visualizer/visualizer.py` (CLI)

| Command | Output |
|---|---|
| `logic -from DD-MM-YYYY -to DD-MM-YYYY [-site S]` | PNG: `OK` and `S` matrices for every job |
| `checker -from … -to … [-job J] [-horizon H] [-site S]` · `checker -list` | PNG: the S row and the GO / DELAY / NO-GO it gives per job · job list |
| `job -job J -at "DD-MM-YYYY HH:MM" [-horizon H] [-site S]` | PNG: one job as the phone sees it: why each step fails, the S row, GO now, the DELAY options |
| `scenario [-n ID]` · `scenario -list` | Text for each scenario on stdout + PNG (one scenario in detail, or all of them) |

- It prints the PNG path (`code_visualizer/out/…`) on stdout, and errors go to stderr with exit code 2. Dates are `DD-MM-YYYY` UTC, `-to` inclusive, at most 31 days.
- **Read-only:** it uses only the public API of §3–§6.

## 9. Server endpoints

See `docs/SERVER_API.md`. `server.py` is a `ThreadingHTTPServer` (one thread per request) over one shared `Sites`. `/api/checker` → `Checker.rows` + `go`, `/api/solver` → `Checker.ok_rows`, `/api/reasons` → `LogicSolver.reasons`, `/api/chat` → `ai.agent.reply` (§10). Responses carry `contract` = `CONTRACT_VERSION`. `/api/health` (no key) returns `{ok, contract, uptime_s, agent_providers, agent_models}`. `/api/chat/stream` and `/api/explain/stream` send the same answer as server-sent events (`cards`, `delta`, `done`).

## 10. Server agent (`ai/`)

The agent follows "How to build an agent" (ampcode.com/notes/how-to-build-an-agent): one loop, one model, a fixed list of tools. **The model routes and words; the engine decides.**

`agent.reply(messages, ctx, provider=None, max_steps=6) -> ChatReply`

| Part | Contract |
|---|---|
| Input `messages` | `[{role: "user"\|"assistant", content: str}]`, 1–40 items, ≤ 4000 chars each, last one from the user. The client keeps the conversation and sends all of it every time (stateless server). Only the newest 20 go to the model. Bad input → `ValueError` (HTTP 400) |
| `ctx` (`tools.Context`) | `sites` (the server's `Sites`), `site` (id), `now` (ISO UTC), `role` (`tech` → horizon 24 h, `manager` → 120 h). Each row a tool reads is refreshed once per request |
| Output `ChatReply` | `{message: {role: "assistant", content}, guard, tool_calls: [{name, input, output \| error}], provider, model, steps, text, cards, path}`. `text` = `message.content` (1–2 sentences). `cards` are built by the server from the tool results (`ai/cards.py`, shapes in `docs/SERVER_API.md`), deterministic, never from the model's text. `path` ∈ `fast` \| `agent` \| `safety`. The client appends only `message` |
| Order | 1. `safety.route(last user message)`: emergency or anything about being down → fixed text, `guard` = `emergency` / `down`, **no model call**, `provider` = null. 2. Loop ≤ `max_steps`: `provider.step` → run every call with `tools.run_tool` → `provider.add_results`. 3. `guard()` on the final text |
| Guards | Every number in the answer must appear in a tool output, a user message or `now` (`numbers`). Every verdict word GO / DELAY / NO-GO / NO_DATA must be a `status` that `check_job` returned (`verdict`). Empty answer (`no_answer`), refusal (`refusal`), still calling tools after `max_steps` (`max_steps`). On any of these the text is replaced by a fixed template built from the last `check_job` result |

**Tools** (`ai/tools.py`, `TOOLS: name → Tool(name, description, schema, fn)`). `fn(args, ctx) -> dict` is read-only and talks **only to the checker** (§6) and `config/jobs`. Bad arguments raise `ToolError`, which goes back to the model as an error result (never to the user as a verdict). Unknown tools and unknown arguments are rejected.

| Tool | Arguments | Output |
|---|---|---|
| `checker_rows` | `jobs?`, `from?`, `to?` (ISO UTC, default now → +24 h, ≤ 5 days) | per job: `can_start` intervals `{from, until, steps}`, count, `min_hours`; `data_until` |
| `logic_rows` | same | per job: `conditions_ok` intervals (no duration) |
| `can_start` | `job`, `time` | one cell of S: true / false / null |
| `check_job` | `job`, `start?`, `horizon_h?` ∈ {24, 120} | `Checker.check` (§6) + `job_name`, `windows_count`, `site` |
| `job_limits` | `job?` | per job: `name`, `min_hours`, `conditions [{variable, op, limit, unit}]`, `working_hours_utc`, from `config/jobs/` |

**Providers** (`ai/providers.py`). The demo uses `ollama` (`OLLAMA_MODEL`, local, no key; `start.sh` enables it). Otherwise chosen by the API key the server has, in this order: `GROQ_API_KEY` (`GROQ_AGENT_MODEL`, default `llama-3.1-8b-instant`, the demo default: ~2.3k input + ~0.1k output tokens for a two-round question), `ANTHROPIC_API_KEY` (official SDK, `ANTHROPIC_MODEL`, default `claude-opus-5-5`), `OPENAI_API_KEY` (`OPENAI_MODEL`, `OPENAI_BASE_URL`). `FSA_AGENT_PROVIDER` picks the default; a request may name another configured one. Keys live only in the server's environment. Missing key → `NoProvider` (HTTP 503). A provider implements `start / step / add_results` (`core/interfaces.py: ChatProvider`) and keeps the conversation in its own format between rounds.

**Safety phrases** (`ai/safety.py`) are read from `app/rules.js` (`RX.emergency`, `helpCry`, `helpNot`, `emNeg`, `down`, `notDown`, `stillUp`), so the phone and the server recognise the same phrases. Change them in `rules.js` only.

- **Cards:** same tool results → byte-identical cards; server cards = phone cards (`app/cards.js`) on the 12 packs; outside the data always a `no_data` card. With cards, a sentence whose numbers the cards do not show is removed (`card_guard`).
- **Invariants:** the model never produces a verdict or a number the tools did not return; it cannot confirm "I'm down" or raise an emergency; tools never write; no model is called for a safety phrase.
- **Enforced by:** `tests/test_ai_structured.py` (Ollama provider, order, temperature 0, cards, number guard, fast path = loop cards, read-only tools), `tests/test_cards_parity.py`, `tests/test_stream.py`, `tests/test_server_agent.py` (fake model: loop, tools, every guard, safety bypass, providers and their message formats, no network), `tests/test_server.py::t_agent_endpoints` (HTTP: health, 401, 400, 503, bypass).

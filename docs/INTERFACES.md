# Interface contracts (v1.0)

Every module has one job and a fixed input/output shape, so any implementation can be swapped as long as it keeps the contract. The machine-readable version is `core/interfaces.py` (`CONTRACT_VERSION`). The tests listed in each section enforce the contract.

**Change rule:** a change to a signature, a shape, a unit or an invariant must update this file, `core/interfaces.py` (bumping `CONTRACT_VERSION`: major if callers break, minor if it only adds something) and the enforcing test, all in the **same commit**. If the tests don't change but behaviour does, the change is wrong.

```
DataSource ─► consumer.Consumer ─► engine.Engine ─► checker.decide / checker.Checker ─► server endpoints · visualizer
 raw data       Block (cached)       Matrix OK, S        Decisions GO/DELAY/NO_GO · CheckResult
```

## 1. Shared conventions

| Item | Definition |
|---|---|
| Time | UTC everywhere. One **step** = 10 min. `step_index(ts)` = `floor(unix_ns / 600e9)`, `step_time(k)` is its inverse (`core/logic_engine.py`) |
| Ranges | Always half-open `[start, end)`, in steps or timestamps. The organisers' API's `to` is inclusive: only `api_source` handles that |
| Missing data | `NaN`. A literal over NaN is **false** (unsafe) |
| Variables and units | `wind_speed`, `wind_gust` m/s · `lightning` % (0–100, steps of 10) · `precipitation` mm/h (API `tp` per 10 min × 6) · `blade_ice` kg/m² · `temperature` °C · `humidity` % · `work_hours` 0/1 (08–17 UTC). Mapping: `config/variables.json` |
| Jobs | Ids from `config/thresholds.csv`: `site_access`, `major_corrective`, `crane`, `blade_replacement`, `blade_delamination`, `inspection`. Names in `config/tasks.json` |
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

## 5. `engine.Engine` (`MatrixEngine`)

`run(lat, lon, start, end, jobs=None) -> Matrix`

- **Output:** `Matrix(jobs, k0, ok, runs, n_data)`, where `n_data` = one past the last column with any weather data. Columns `≥ n_data` mean "no data".
- **Invariants:** it is a pure function of `(consumer data, jobs)`, and `engine.matrix(jobs, block)` gives the same result without a consumer.
- **Enforced by:** `test_logic_engine.py`, `test_interfaces.py`.

## 6. `checker` (`DecisionChecker`)

`decide(matrix, horizon_h) -> Decisions(k0, jobs, go, delay, no_go, next_start)`

For job `j` planned at column `t`, with `H = horizon_h · 6` and `n = need_j`:

```
GO[j,t]    = S[j,t]                                  and t + n ≤ n_data
DELAY[j,t] = ¬S[j,t] ∧ ∃ t' ∈ (t, t + H − n] : S[j,t']   and t + n ≤ n_data
NO_GO[j,t] = ¬S[j,t] ∧ ¬∃ such t'                    and t + n ≤ n_data
```

- **Invariants:** at most one of the three is true per cell, and none means NO_DATA. `next_start[j,t]` is the first `t' ≥ t` with `S`, or −1. Verdicts equal `old_engine.assess(...)["status"]`.
- `Checker.decisions(lat, lon, start, end, horizon_h)` returns `(Matrix, Decisions)` covering planned starts `[start, end)` with the full horizon of data. It reuses the stored matrices when they cover the request (`builds` doesn't grow).
- `Checker.check(job, lat, lon, start, horizon_h) -> CheckResult`:

```jsonc
{ "job": "crane", "start": "2025-02-22T08:00:00+00:00", "horizon_h": 24, "status": "DELAY", "min_hours": 4.0,
  "earliest_start": "2025-02-22T09:10:00+00:00",          // only for DELAY
  "windows": [ { "start": "...", "end": "...", "latest_start": "...", "hours": 5.5 } ] }   // every stretch ≥ min_hours in the horizon
```
- **Enforced by:** `test_logic_engine.py::test_checker_vs_assess`, `::test_checker_check`, `test_interfaces.py`.

## 7. `old_engine` (frozen)

`assess()`, `week()`, `margins()`, `hazards()` are the previous engine, still used by `build_pack.py` and the phone's parity tests. It takes its rule from `logic_engine` (`Literal`, `run_lengths`). Don't add features here. New logic goes in `checker` / `engine`.

## 8. `code_visualizer/visualizer.py` (CLI)

| Command | Output |
|---|---|
| `logic -from DD-MM-YYYY -to DD-MM-YYYY [-site S]` | PNG: `OK` and `S` matrices for every job |
| `checker -from … -to … [-job J] [-horizon H] [-site S]` · `checker -list` | PNG: GO / DELAY / NO-GO rows per job · job list |
| `scenario [-n ID]` · `scenario -list` | Text for each scenario on stdout + PNG (one scenario in detail, or all of them) |

- It prints the PNG path (`code_visualizer/out/…`) on stdout, and errors go to stderr with exit code 2. Dates are `DD-MM-YYYY` UTC, `-to` inclusive, at most 31 days.
- **Read-only:** it uses only the public API of §3–§6.

## 9. Server endpoints

See `docs/SERVER_API.md`. Each endpoint is a thin wrapper: `/api/forecast` → `Consumer.get`, `/api/check` → `Checker.check`, `/api/matrix` → `Checker.decisions`. Responses carry `contract: "1.0"`.

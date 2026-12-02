# Logic engine: formal definition of each job

Code: `core/logic.py` · tests: `tests/test_logic.py` (identical to `core/engine.py` on the 12 official packs, 32,688 job × step cells).

## 1. Variables

Time is discrete: step `t` = 10 minutes, UTC. Every variable is a real-valued series `x_v(t)` from the organisers' API.

| Symbol | Variable | API code | Unit | Notes |
|---|---|---|---|---|
| `ws` | wind_speed | `ws_100m` | m/s | mean wind at 100 m |
| `wg` | wind_gust | `wg_100m` | m/s | gust at 100 m |
| `lpi` | lightning | `lpi` | % | probability, values 0, 10, …, 100 (checked on all of 2025) |
| `tp` | precipitation | `tp` | mm/h | API gives mm per 10 min (0.1 resolution); ×6 → mm/h. Annual sum ≈ 650–700 mm confirms it |
| `ice` | blade_ice | `ia_bld1` | kg/m² | 0 = no icing |
| `T` | temperature | `t_2m` | °C | at 2 m |
| `rh` | humidity | `r_100m` | % | at 100 m |
| `wh` | working hours | (ours) | bool | 1 if 08:00 ≤ t < 17:00 UTC, every day |

## 2. Literals and the per-step condition

A **literal** is `x_v(t) op c` with `op ∈ {<, ≤, >}`. If `x_v(t)` is missing, the literal is **false** (missing data is unsafe).

A job `j` **holds** at step `t` when every literal holds at the same time:

```
OK_j(t) = ⋀_{ℓ ∈ L_j} ℓ(t)
```

| Job | Minimum window `n_j` | `OK_j(t)` |
|---|---|---|
| `site_access` | 9 h = 54 steps | ws ≤ 15 ∧ wg ≤ 20 ∧ lpi < 75 ∧ tp < 2 ∧ ice ≤ 0 ∧ −10 < T < 32 ∧ rh < 99 ∧ wh |
| `major_corrective` | 5 h = 30 steps | ws ≤ 12 ∧ wg ≤ 15 ∧ lpi < 25 ∧ tp < 1 ∧ ice ≤ 0 ∧ −5 < T < 32 ∧ rh < 95 ∧ wh |
| `crane` | 4 h = 24 steps | ws ≤ 11 ∧ wg ≤ 12 ∧ lpi < 25 ∧ tp < 0.5 ∧ ice ≤ 0 ∧ −5 < T < 32 ∧ rh < 95 ∧ wh |
| `blade_replacement` | 5 h = 30 steps | ws ≤ 11 ∧ wg ≤ 12 ∧ lpi < 25 ∧ tp < 0.5 ∧ ice ≤ 0 ∧ −5 < T < 30 ∧ rh < 92 ∧ wh |
| `blade_delamination` | 3 h = 18 steps | ws ≤ 11 ∧ wg ≤ 12 ∧ lpi < 25 ∧ tp < 0.5 ∧ ice ≤ 0 ∧ −7 < T < 30 ∧ rh < 92 ∧ wh |
| `inspection` | 2 h = 12 steps | ws ≤ 15 ∧ wg ≤ 20 ∧ lpi < 75 ∧ tp < 2 ∧ ice ≤ 0 ∧ −10 < T < 32 ∧ rh < 95 ∧ wh |

Source: `config/thresholds.csv` (official tables of 2 Dec). Because of the data's resolution, `lpi < 25` means lpi ≤ 20 in practice, and `tp < 0.5` means "no rain at all".

## 3. Continuous window

A job can **start** at `t` if it holds for its whole minimum window without a break:

```
S_j(t) = ⋀_{k=0}^{n_j−1} OK_j(t+k)
```

The engine outputs two boolean matrices, jobs × time: `OK` (holds at this step) and `S` (can start here). The verdicts follow from `S`:

- **GO**: the plan `[p, p+h)` is all `OK`.
- **DELAY**: the plan fails, but some `S_j(t) = 1` with `p < t` inside the horizon.
- **NO-GO**: no `S_j(t) = 1` in the horizon.

## 4. Why direct evaluation and not DPLL

DPLL decides whether a CNF formula **has** a satisfying assignment by searching over the values of its free variables. Here there are no free variables. Every literal compares a known number with a constant, so it is already true or false before any search starts.

- In CNF, `OK_j(t)` is a set of **unit clauses**. DPLL's first step, unit propagation, assigns all of them and finishes without branching. That is exactly the direct evaluation, plus the cost of the solver's own bookkeeping.
- `S_j(t)` is also a conjunction, over a sliding window. A single backward pass that counts runs answers it for every `t` at once.

**Cost of the direct approach** (T steps, J jobs, L literals in total, about 9 per job):

| | Time | Memory |
|---|---|---|
| `OK` matrix | O(T·L) comparisons, vectorised | O(T·J) bits |
| `S` matrix (run lengths) | O(T·J) | O(T·J) small ints |
| Cache, request of Δ new steps | O(Δ·L) literal evaluations + O(T·J) for the run lengths | one matrix per site |

This cost is optimal: every literal has to be read at least once, so no method can go below Ω(T·L). For the 5-day manager horizon (T = 721, J = 6, L = 54) that is about 39,000 comparisons, measured at **≈ 3 ms** for the full matrix. DPLL would give the same matrix with more overhead. In the worst case it is exponential in the number of free variables, which here is zero.

**Where SAT/DPLL would add value:** in decisions that really have free variables, for example **assigning crews and resources**:

- `x_{w,o,t}` = "technician w does order o starting at t";
- constraints: `S_o(t)` from the matrix (weather), certification `cert(w, o)`, no overlap per technician, one crane per site, every order assigned exactly once;
- that is a real CSP/SAT problem (NP-hard in general). Today `app/orders.js` solves it greedily. A DPLL/CP-SAT solver could optimise it, using the weather matrix as an input.

## 5. Cache

- One matrix per site, with absolute columns (10-min step number since 1970).
- A request `[a, b)` that overlaps the cached range evaluates literals only for the missing columns, to the left or the right. Columns already evaluated are reused.
- Run lengths are recomputed over the requested range, so `S` gives the same result as a fresh calculation (tested with 200 random ranges).
- A matrix is dropped when its last column is no longer ahead of `now` (`evict(now)`).

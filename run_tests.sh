#!/usr/bin/env bash
# All checks. Needs python3 (pandas, numpy) and node 18+.  Browser smoke test needs: pip install playwright && playwright install chromium
set -e
cd "$(dirname "$0")"
echo "== engine: Python reference vs JS port (408 plans + week matrix)"; python3 tests/test_parity.py
echo "== engine: 20 hand-checked edge cases, both engines (Aarón)"; python3 tests/test_engine_cases.py | tail -1
echo "== engine: the 3 reference examples (Adrián/Aarón)"; python3 tests/reproduce_examples.py | tail -1
echo "== agent: understanding EN/ES/DE, tools, alerts"; node tests/test_agent.js | head -1
echo "== dialogue: follow-ups, corrections, slot filling, cancel"; node tests/test_dialogue.js
echo "== manager plan: work orders"; node tests/test_orders.js
echo "== manager plan: team Plan A / Plan B per day"; node tests/test_plan_ab.js
echo "== roles: assistant for technician vs site manager"; node tests/test_roles.js
echo "== roles: team tools handed to the on-device model (fake model, guards)"; node tests/test_team_llm.js | tail -1
echo -n "== "; node tests/score_team.js | tail -1
echo "== bug fixes: agent (#1 long input, #4 'a las 3', #5 hour after 'cuándo', #6 card expires)"; out=$(node tests/test_bugfixes.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== review 2 (emergencies, '¿abajo?', negations, bad hours/dates, 'ahora', bare hazards)"; out=$(node tests/test_review2.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo -n "== team's hard phrases (tests/review3): "; out=$(cd tests/review3 && node run.js) || { echo "$out"; exit 1; }; echo "$out" | head -1
echo "== rules: km/h values read anywhere in the sentence + UTC on shown times"; out=$(node tests/test_rules_utc.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== NO_DATA texts: variable + time per language, never null"; out=$(node tests/test_nodata_text.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== margin + time-at-risk texts (check view)"; out=$(node tests/test_margin_text.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== details view: job window only, better window (largest minimum margin), DELAY options, NO-GO blocker"; out=$(node tests/test_details.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== Armando acceptance fixes: negated hazards EN, colleague fell, stale GO warning"; out=$(node tests/test_armando_fixes.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== steps rounding: need_j = ceil, window never shorter than min_hours"; out=$(python3 tests/test_steps_ceil.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== scenarios: the 12 official packs selectable in Settings (site + now valid)"; out=$(python3 tests/test_scenarios.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== official challenge setup (thresholds, 12 scenarios, 08-17 UTC, engines agree)"; out=$(python3 tests/test_official.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== logic engine: solver → checker (GO/DELAY/NO-GO matrices) = old_engine"; python3 tests/test_logic_engine.py
echo "== working hours: config/logic.json is the one source; 09-16 fixture changes Python and JS identically"; out=$(python3 tests/test_working_hours.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== working hours are never a cause: cards, template, guard, cards HTML, verdict text EN/ES/DE"; out=$(python3 tests/test_no_hours_cause.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== phone client: stored checker row = core/checker.verdict, rowengine = engine.js, online/offline refresh"; python3 tests/test_api_client.py
echo "== interfaces: module contracts (docs/INTERFACES.md)"; python3 tests/test_interfaces.py
echo "== concurrency: shared solver/checker under threads, coalescing, window moves"; out=$(python3 tests/test_concurrency.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== challenge needs: manager week warnings + best day, technician 'safe tomorrow?' + main risks"; out=$(node tests/test_challenge_needs.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== conditions update: technician photo / hazard report → ground (simulated image analysis)"; out=$(node tests/test_conditions.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== bug fixes: server (#2 keys per technician/manager, #3 limits)"; out=$(python3 tests/test_server.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== demo user switch: /api/demo-users (manager key once, flag off = 404, roles unchanged)"; out=$(python3 tests/test_demo_users.py 2>/dev/null) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== server agent: loop, 5 checker tools, guards, safety bypass, providers (fake model)"; out=$(python3 tests/test_server_agent.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== /api/explain: agent on one verdict, 4 read-only tools, guards, auth, cache (fake model)"; out=$(python3 tests/test_explain.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== structured AI: Ollama provider, cards, number guard, fast path, read-only tools (fake model)"; out=$(python3 tests/test_ai_structured.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== cards: server (ai/cards.py) == phone (app/cards.js) on the 12 packs, byte-identical repeats"; out=$(python3 tests/test_cards_parity.py) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== rules -> AI: /api/refine/stream (server cards win, limit-claim guard) + phone refine.js (mocked server, offline)"; out=$(python3 tests/test_refine.py 2>/dev/null) || { echo "$out"; exit 1; }; echo "$out" | tail -1; out=$(node tests/test_refine.js) || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== tower panel: countdown wording EN/ES/DE, amber last 15 min, red over"; node tests/test_tower.js || exit 1
echo "== job box on the bar: 10-min snap, clamped to the day / now / job length, pointer and keys"; node tests/test_slider.js || exit 1
echo "== streaming: /api/chat/stream + /api/explain/stream (SSE cards, guarded sentences, done, fallbacks)"; out=$(python3 tests/test_stream.py 2>/dev/null) || { python3 tests/test_stream.py; exit 1; }; echo "$out" | tail -1
echo "== stress test: 1,000,000 generated sentences + hand-written held-out set"; node tests/eval_rules.js 1000000 11 0 | grep -E "cases|accuracy|SAFETY|HOLDOUT"
for f in blind1 blind2 team; do echo -n "== blind set $f: "; node tests/score_phrases.js tests/${f}_phrases.txt | tail -1; done
if python3 -c "import playwright" 2>/dev/null; then
  FSA_KEYS="ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss" python3 server.py 8765 >/dev/null 2>&1 & S=$!; sleep 1
  echo "== browser smoke test"; python3 tests/smoke_app.py http://localhost:8765 | tail -1; kill $S
fi

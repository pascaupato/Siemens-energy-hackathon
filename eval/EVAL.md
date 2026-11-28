# Agent stress test — how the understanding layer was trained without retraining a model

Loop: generate → test → read the most frequent failures → fix (rule, vocabulary, spelling repair, LLM prompt example) → re-test.
No reinforcement learning or fine-tuning was needed: the right answer is checkable exactly (right tool + slots), and a fine-tuned
model would have to be recompiled for the phone's browser runtime 5 days before the demo.

| Round | Change | Cases | Full match | Right tool | False "I'm down" | Held-out |
|---|---|---|---|---|---|---|
| 0 | first regex rules | 200k | 45.4 % | 59.1 % | 1,073 | – |
| 1 | new rule set, accent/case normalisation, spelling repair (edit distance) | 200k | 81.5 % | 92.1 % | 1,176 | 95.7 % |
| 2 | spoken fillers/tails stripped, "voy bajando"/"going down" = NOT down, crane/izar fix | 200k | 86.0 % | 94.5 % | 26 | – |
| 3 | generator bug fixed (gold day), more vocabulary, safety tie-break in spelling repair | 300k | 92.2 % | 94.5 % | 35 | 100 % |
| 4 | real words protected from "repair" (site≠siete, para≠pala), hazard statements lean to REPORT | 300k | 95.3 % | 96.7 % | **0** | 100 % |
| 5 | more protected words (mejor≠major), safety net: unclear "down"/hazard → ask back with buttons | **1M** | **96.0 %** | **97.4 %** | **0** | 100 % |

| 6–7 | fixes from the two blind tests below (negation veto on "down", dialect, site words, no fuzzy-repair into hazard words) | **1M** | 95.6 % | 97.2 % | **0** | 100 % |

## Blind tests (the honest number)
Two independent testers (separate AI agents that never saw the rules or the generator) wrote realistic phrases: radio style, slang, dialect
(Mexico/Argentina, Austria/Bavaria, Scotland), typos, code-switching.

| Set | Before tuning on it | False "I'm down" before | After fixing |
|---|---|---|---|
| blind 1 (180 phrases) | **80.6 %** | **4** (negations: "no hemos bajado aún", "noch nicht am Boden"; slang "I'm down to help") | 99.4 % · 0 |
| blind 2 (150 phrases, written after the blind-1 fixes) | **84.7 %** | **0** | 98.0 % · 0 |

Lesson: on synthetic sentences the rules score 96 %, on genuinely new human phrasing ~85 %. "After fixing" numbers are no longer blind.
That ~15 % gap — open-ended human language — is exactly the job of the on-device LLM, and `app/eval.html` measures whether it closes it
(the eval set now includes the 330 blind phrases as "human-written"). The biggest safety fix came from blind 1: any negation or
future tense now vetoes "I'm down", and unclear cases are asked back with buttons instead of guessed.

Safety phrases in round 5: 98.2 % understood, 98.8 % understood or asked back. Speed: 1M sentences in ~15 s (≈ 0.015 ms each).

Honest caveats: the generated sentences come from our own templates, and the held-out set was written by the same team before tuning.
That is why `tests/blind_phrases.txt` (written by an independent tester who never saw the rules) and `tests/team_phrases.txt`
(teammates, blind) exist — scored with `node tests/score_phrases.js <file>`.
The on-device LLM is measured separately in `app/eval.html` (needs a WebGPU laptop): rules-only vs LLM-only vs LLM→rules vs rules→LLM-when-unsure.

## On-device LLM, measured on Luis's MacBook Pro M3 Pro (WebLLM, Chrome)
| Model | Alone: right tool / full | False "I'm down" alone | Latency (median) | Rules + model as the app does it |
|---|---|---|---|---|
| Qwen3.5 0.8B (60 cases) | 67 % / 45 % | 3 | ~2.0 s | – |
| Qwen3.5 2B (300 cases, 101 human-written) | 70 % / 57 % | 1 | ~1.9 s | **98.0 %** vs 97.7 % rules alone, 0 false "down" |

What we changed because of it:
1. **Rules first, model only when the rules are unsure** (LLM-first lost 25 points and let false "I'm down" through).
2. **The model can never confirm "I'm down"**: its "down" becomes a one-tap question to the technician.
3. **A model answer is kept only if it adds something actionable** (a task, a hazard report, weather, the week): its "ok"/"help"
   answers had only replaced correct replies to greetings (11 cases hurt, 2 helped → after the filter: 0 hurt).
Conclusion for the pitch: small on-device models are not reliable enough to decide anything safety-related; used as a guarded
fallback behind deterministic rules they add coverage for odd phrasings at no safety cost.

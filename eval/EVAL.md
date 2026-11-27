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

Safety phrases in round 5: 98.2 % understood, 98.8 % understood or asked back. Speed: 1M sentences in ~15 s (≈ 0.015 ms each).

Honest caveats: the generated sentences come from our own templates, and the held-out set was written by the same team before tuning.
That is why `tests/blind_phrases.txt` (written by an independent tester who never saw the rules) and `tests/team_phrases.txt`
(teammates, blind) exist — scored with `node tests/score_phrases.js <file>`.
The on-device LLM is measured separately in `app/eval.html` (needs a WebGPU laptop): rules-only vs LLM-only vs LLM→rules vs rules→LLM-when-unsure.

# Demo in English: official scenario #2.1 (site manager view)

Checked on 2 Dec 2026 against the real app (`server.py` on a free port, browser driven with Playwright). No existing file was modified.

## Can the UI be switched to English?

**Yes.** Settings → **Language** → English / Español / Deutsch. The whole interface switches, including tabs, verdict, reason and buttons. The choice is saved in `localStorage` (`fsa:lang`) and survives reloads.

- The app opens in **Spanish** when the browser language is Spanish. The default is the browser language (`navigator.language`), with English as fallback.
- Where the language is controlled:
  - `app/index.html:280`: initial value `lang: ls.get("lang", (navigator.language || "en").slice(0, 2))`
  - `app/index.html:284`: falls back to `"en"` if it is not en/es/de
  - `app/index.html:744`: the `#sLang` selector in Settings
  - `app/index.html:755`: `onchange` saves the language and re-renders (`S.agent.setLang`)
  - `app/index.html:299-325`: UI strings for EN, ES and DE
- **Tip for the demo:** open Settings → Language → English **before** the pitch, or set the browser to English. Otherwise it starts in Spanish on a Spanish-language browser.

## Steps followed

1. Open the app without a key (demo mode, all views visible). It started in Spanish (browser language).
2. Settings → Language → **English**.
3. Settings → Official scenario → **#2.1 Crane · Suderdeich · 2025-02-22**. Selecting a scenario reloads the page. The language stays English.
4. Check tab, task **Crane**, duration **4 h**, start time **08:00**.
   - The time field defaults to 08:10 (the clock steps to the next 10 min after load). I set it to **08:00** by hand.

Header shown: `#2.1 · Suderdeich (54.2°N, 8.9°E) · 2025-02-22 → 2025-02-27 · UTC`, Saturday.

## Exact on-screen text (English, start 08:00)

| Item | Text on screen |
|---|---|
| **Verdict** | `DELAY` |
| **Reason (full sentence)** | `Not at 08:00: gusts 12.4 m/s (limit <= 12) from 08:00. Next safe window today 08:30–17:00 (start by 13:00). Safest slot: today 11:00–15:00 (furthest from the limits).` |
| **Blocking variable line** | `gusts 12.4 m/s (limit <= 12) from 08:00` |
| **Window** (label `Safe window`) | `08:30–17:00` |
| **Latest start** | `13:00` |
| **Safest slot** (label `Safest slot` + tag `our addition`) | `11:00–15:00` |
| Footer | `Decision support. Final authorisation stays with the supervisor.` |

The chart legend shows the Crane limits: `wind <= 11`, `gusts <= 12`, `lightning risk < 25`, `rain < 0.5`, `blade ice <= 0`, `temperature < 32`, `temperature > -5`, `humidity < 95`, `work_hours > 0.5`, then `ALL`, `OK`, `<10% close to limit`.

## Notes for the demo

- At 08:00 the answer is **DELAY**, not GO. Gusts are 12.4 m/s against a limit of 12. The engine gives the next safe window instead of just saying no.
- Same scenario at the default 08:10 gives `Not at 08:10: gusts 12.3 m/s (limit <= 12) from 08:10.` with the same window, latest start and safest slot. So start the demo at 08:00 on purpose.
- The Manager tab (English name `Manager`; Spanish `Jefe de parque`) lists the 13 sample work orders, not this Crane check. The 08:00 verdict above is on the **Check** tab with task Crane. In demo mode (no key) every view is visible. With the manager key the Check tab is shown with the manager's tasks.
- Everything seen in English was fully translated. No Spanish text remained on the Check and Manager screens after the switch.
- Not verified: German, voice output and the Assistant chat answers.

## Cleanup

The test server and the browser were closed after this run.

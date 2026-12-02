# Respuestas al jurado · versión final

Versión de la tabla «Respuestas preparadas para el jurado» de `PITCH_AARON.pdf`, corregida con `AUDITORIA.md`. Cada respuesta dura unos 15 s. Se dicen en inglés. Pitch: `PITCH_FINAL.md`.

Regla de oro: **si no está comprobado, se dice «not yet tested» en vez de afirmarlo.** El jurado puede abrir el código.

## Respuestas de Aarón, corregidas

| # | If they ask… | Answer (English) |
|---|---|---|
| 1 | How is this different from a weather app? | *(sin cambios)* A weather app shows numbers. We check every limit of this task, for the whole job, every ten minutes, and give a verdict, the reason and the safest window. |
| 2 | Why not let the AI decide? | Because thresholds are safety rules. A language model can invent a number; our rule engine cannot. The engine is deterministic and tested. The AI only routes the question to it, and it can never confirm "I'm down". |
| 3 | At 08:30 the gusts are exactly 12.0. Is that safe? | Yes. The challenge table says gusts at most 12, so 12.0 passes and 12.4 does not. We apply each operator as written; if the organisers say otherwise, it is one line in the thresholds file and we rebuild the packs. |
| 4 | Why is a sunny day NO-GO? (5.2) | At 100 metres the gusts reach 12.1 at 11:40 and go up to 13.3 after 13:10. The longest safe stretch is 3 h 40 min, and a blade swap needs 5 hours that cannot be split. |
| 5 | What if the forecast changes? | In the challenge the forecast is a fixed 2025 dataset. In production the pack would be rebuilt automatically whenever a new forecast is issued, and every verdict recalculated; today rebuilding is a command we run by hand. During a job the app keeps checking and warns in steps. |
| 6 | How does it work without signal? | The engine and the keyword understanding run on the phone, so a verdict needs no signal once the app is loaded. Alerts are designed to sound and vibrate on the phone, but we have not tested that on a real phone yet; messages to the ground queue and arrive marked as delayed. Full offline install needs HTTPS, which is a deployment step, and we have not tested airplane mode on a real phone yet. |
| 7 | How good is the language understanding? | 95.4 % on a million sentences from our own generator. On new phrasing written by independent AI testers it was 81 % and 85 % before we tuned. When the rules are unsure they ask back with buttons, and the model can never confirm "I'm down". |
| 8 | Which phone does it need? | The rule engine and keyword rules are plain JavaScript, so any modern browser should do; we have not yet tried it on a real phone. The optional offline AI model is about 2.2 GB for the 2B size, chosen by the phone's memory, and there is a smaller one. We measured it on a laptop, not on a phone. |
| 9 | Who is responsible for the decision? | *(sin cambios)* The supervisor. We give decision support: every verdict shows the rule, the value and the limit, so anyone can check it. |
| 10 | What about privacy and security? | The decision is made on the phone. The cloud model is optional: it needs a server key and receives the question text and the list of task names, never forecast data. Each person has their own access key today; production needs HTTPS and the company's single sign-on. |
| 11 | How does it scale? | One forecast call per scenario (12 in total), with all variables and all days; technicians read the downloaded pack, so more users do not mean more calls. The checking happens on the phone. A new site is its coordinates. A new task is its rows in the thresholds file plus its name and keywords in the app. |
| 12 | What did you assume about the data? | Humidity at 100 m, precipitation converted to mm per hour, lightning as a probability in percent. They are all in one config file, and we have listed them to confirm with the mentors. |
| 13 | What is next? | A real SMS gateway and emergency channel, HTTPS and single sign-on, a direct connection to the maintenance system instead of a file, push notifications, and technician feedback to tune the thresholds. |
| 14 | Did you use AI tools to build it? | Yes, Claude and other assistants for writing and reviewing code and documents, and we declare it. We have automated tests on the engine and the language layer. |

## Preguntas nuevas que la auditoría hace probables

| # | If they ask… | Answer (English) |
|---|---|---|
| 15 | What if the technician never says "I'm down"? | After a critical warning, with no confirmation in 15 minutes, the app alerts the ground, once per job. A job that ends with no warning does not escalate. That is the next thing we would add: an alert when the planned end passes unconfirmed. |
| 16 | Does it call the emergency services? | No. On an emergency phrase it sends a critical alert to the ground and shows a "Call 112" button that the technician presses. There is no automatic call. |
| 17 | Are the SMS real? | Not yet. Today the link to the ground is simulated, and the cost figure is a projection for production with our own assumptions: 20 questions and 2 escalations per technician per month. |
| 18 | Were the language tests blind? | The 1,000,000 sentences come from our own generator. Two blind sets were written by independent AI agents; the 98–99 % figures are after we fixed what they found, so they are no longer blind. The honest number is 81–85 %. |
| 19 | Does the AI ever change a verdict? | It can pick the "hazard report" tool, which logs a warning and makes the answer stricter for two hours. It cannot change the engine's numbers, confirm "I'm down" or write a number. A what-if question returns the engine's own verdict for that time or value, labelled as a what-if. |
| 20 | Are these the official thresholds? | They are the tables of the challenge document, typed in by us and checked by a test against our own copy. The check against the PDF is still pending. |
| 21 | Did you test on a real phone? | Not yet. We tested the engine, the language layer and the browser app on a laptop; the on-device model was measured on a MacBook. |

## Cambios respecto a Aarón

| Resp. | Frase de Aarón | Cambio | Motivo (auditoría) |
|---|---|---|---|
| 2 | «the AI only understands **and explains**» | «only routes the question… can never confirm "I'm down"» | **D1.** Las respuestas son plantillas; el modelo solo elige la herramienta. |
| 3 | «The official threshold is "gusts ≤ 12"» | «The challenge table says…» + «if the organisers say otherwise, one line» | **N1.** La tabla la tecleó el equipo y no está cotejada con el PDF; el operador ≤ vs < es una de las dudas abiertas para el día 3. |
| 4 | *(números)* | Igual; añadido «up to 13.3 after 13:10» | Comprobado con el motor: 12,1 a las 11:40, máx. 13,3. |
| 5 | «The app shows how old the forecast is and asks for an update when there is signal» | «In the challenge the forecast is a fixed dataset… in production the pack is rebuilt» | **D7.** La edad se mide contra el reloj de demo, que arranca en la fecha del pack, así que el aviso no salta nunca; no se puede presumir de él. |
| 6 | «The forecast pack (7 to 10 KB…) and the engine live on the phone. Alerts queue…» | Quitado el tamaño; añadido que la instalación offline completa necesita HTTPS y que no se probó en modo avión real | **F1, N4.** Con HTTP por IP no hay service worker. Tamaño real: ≈ 6–9 KB por sitio y día (packs de 11–30 KB para 1,3–5 días), no hace falta decirlo. |
| 7 | «95.6 % … about 85 % on brand-new human phrasing … zero false "I'm down" in a million» | 95.4 %; «independent AI testers», 81 % y 85 % antes de ajustar; quitado el «cero falsos» | **F5, D2, D4.** Cifra actual 95,41 %. Los testers eran agentes de IA, no personas. El «0 en un millón» sale de nuestro generador, afinado contra él. Lo que sí es cierto y se mantiene: el modelo no puede confirmar «abajo». |
| 8 | «about 1.3 GB, for phones with 8 GB of RAM… run in any modern phone browser» | 2.2 GB; «should», «not yet tried on a real phone», medido en portátil | **F4, D9.** La app anuncia 2,2 GB (`agent.js:26`). Nunca se midió en un móvil. |
| 10 | «The decision never leaves the phone: the engine **and the AI** run on the device» | «The decision is made on the phone. The cloud model is optional…» | **F3.** La nube viene activada por defecto en la app (solo actúa si el servidor tiene clave) y recibe el texto de la pregunta, no datos de tiempo. |
| 11 | «a new task is a line in the thresholds CSV» | «its rows… plus its name and keywords in the app» | El vocabulario de tareas está escrito en `rules.js` y los nombres en `config/tasks.json`. |
| 12 | «easy to change if you confirm otherwise» | Añadido «we have listed them to confirm with the mentors» | `RESULTADOS_OFICIALES.md` los lista como supuestos; si `tp ×6` cambia, cambian resultados (N2). |
| 13 | «push notifications, feedback…» | Añadido «real SMS gateway and emergency channel, HTTPS and SSO» | Es lo que hoy está simulado o ausente (F3, D6). |
| 14 | «We tested every part» | «We have automated tests on the engine and the language layer» | **N8.** El test de navegador no se ejecutó, ni hay pruebas en móvil. |
| 11 | «One forecast call per site, shared by everyone» | «One forecast call per scenario (12 in total), with all variables and all days; technicians read the downloaded pack, so more users do not mean more calls» | Comprobado en `build_pack.py`: un POST por pack, 12 en total; no depende del número de técnicos. |
| 15–21 | — | Nuevas | La auditoría marca estos puntos (F2, F3, F5, D2, D4, V13, V14, N1, N4) como los que el jurado puede encontrar leyendo el código. |
| 3 | «it is one line in the thresholds file» | «…and we rebuild the packs» | NO PROBADO: las reglas van incrustadas en los 12 packs; cambiar el CSV no basta, hay que ejecutar `build_pack.py --scenarios` (necesita red; `docs/TEAM_WORKFLOW.md` punto 6). |
| 4 | «At hub height the gusts reach 12.1…» | «At 100 metres the gusts reach 12.1…» | NO PROBADO: el repo solo dice que las variables son a 100 m (`config/variables.json`); nada establece que sea la altura de buje. |
| 5 | «as the organisers' Q&A says» | «a fixed 2025 dataset», sin citar la fuente | NO PROBADO: la respuesta de la organización no consta en el repo (solo la cita `README.md`). Si alguien tiene el mensaje por escrito, se puede volver a citar. |
| 5 | «In production the pack is rebuilt whenever a new forecast is issued» | «would be rebuilt automatically… today rebuilding is a command we run by hand» | PROYECCIÓN: no hay planificador; `build_pack.py` se lanza a mano. |
| 6 | «Alerts sound on the phone» | «Alerts are designed to sound and vibrate… we have not tested that on a real phone yet» | NO PROBADO: sonido y vibración nunca se probaron en móvil (`AUDITORIA` N4). Redacto «no probado» en lugar de «only tested the on-screen alert», porque el test de navegador (`smoke_app.py`) no se ejecutó (N8). |
| 10 | «only receives the text of the question» | «receives the question text and the list of task names, never forecast data» | DUDOSA: `app/agent.js:289-294` envía también `tasks`, `lang`, `system` y `schema`. Sigue siendo cierto que no viajan datos de tiempo. |
| 14 | «…for parts of the code and the documents» | «for writing and reviewing code and documents» | `README.md:172` declara ese uso y el historial tiene 8 commits con autor «Claude» (`AUDITORIA` D12); «parts» lo minimizaba. No pongo «most»: el reparto exacto no consta. |
| 14 | «…and we can open and explain any part» | Quitado | NO PROBADO: es una afirmación sobre el equipo, no sobre el producto, y no se puede comprobar. |
| 19 | «It cannot relax a verdict» | «It cannot change the engine's numbers… A what-if question returns the engine's own verdict for that time or value, labelled as a what-if» | NO PROBADO: el modelo puede enrutar una what-if con otro valor de viento u otra hora (`agent.js:753-769`), y el motor puede dar un veredicto más favorable. |
| 20 | «…typed into one CSV and checked by a test against our own copy of the table. A second person is checking them against the PDF.» | «…typed in by us and checked by a test against our own copy. The check against the PDF is still pending.» | NO PROBADO: el cotejo con el PDF es la tarea pendiente nº 1 de `PITCH_FINAL.md`; no hay constancia de que nadie lo esté haciendo. La nueva redacción dice que lo tecleamos nosotros, que el test compara contra nuestra propia copia (`tests/test_official.py:8-15`) y que el cotejo con el PDF sigue pendiente. |

## Notas antes de usarlas

- La respuesta 20 dice que el cotejo con el PDF «is still pending», y es cierto mientras la tarea pendiente nº 1 de `PITCH_FINAL.md` siga sin hacerse. Si alguien cotejó el CSV con el PDF (48 reglas) y lo anotó, hay que actualizar la respuesta; si no, decirla tal cual y no afirmar más.
- La respuesta 15 describe una limitación real (`agent.js:929-931`). La frase «that is the next thing we would add» es una propuesta, no algo ya construido.
- Las cifras de la respuesta 7 (81 % y 85 %) son 80,6 % y 84,7 % de `eval/EVAL.md`, redondeadas.

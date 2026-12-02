# Pitch final · 3 minutos · Field Safety Assistant

Versión de `PITCH_AARON.pdf` (sección 4) corregida con `AUDITORIA.md`. Mantiene los seis bloques de la guía oficial, el caso 2.1 como demo y el 5.2 como cierre. Las respuestas al jurado están en `PITCH_FINAL_JURADO.md`.

Marcas: `/` pausa corta, `//` pausa larga, **negrita** = acentuar. Texto hablado: **400 palabras** contadas sin marcas ni acotaciones entre paréntesis (61 + 43 + 78 + 106 + 66 + 46 por bloque, tras reescribir la frase de llamadas y el cierre; recontado con un script que reproduce la cifra anterior de 382); la versión de Aarón era ≈ 375. El bloque técnico crece porque incluye la condición de la escalada, y los bloques 2 y 4 crecen por las correcciones de la segunda auditoría de frases (cambios 15–19).

| Time | Block | On screen |
|---|---|---|
| 0:00–0:30 | The user and the problem | Slide 1: "Can I safely perform this task…" + wind vs gusts |
| 0:30–0:45 | The solution in one sentence | Slide 1 |
| 0:45–1:45 | The demo: scenario 2.1, already loaded | Live app (Settings → Official scenario → #2.1) |
| 1:45–2:20 | Data, AI and technical approach | Slide 2: feasibility |
| 2:20–2:45 | Cost, scalability and deployment | Slide 3: cost (projection) |
| 2:45–3:00 | Closing: safety impact | Slide 4: "28 June · NO-GO" |

## Texto para decir

### 0:00 – 0:30 · The user and the problem

> A site manager has a crane booked / for a four-hour lift. / The forecast says: wind 10.6 metres per second, / under the crane limit of 11. // So / go? // No. / The **gusts** are 12.4, / over the limit of 12. / A forecast shows the weather. / It does not answer the real question: // can I safely perform this task, / at this place, / at this time?

### 0:30 – 0:45 · The solution in one sentence

> Our Field Safety Assistant answers it in three words: / GO, / DELAY / or NO-GO, / with the exact rule behind it / and the safest working window. / The check runs in the phone's browser, / and the final decision stays with the supervisor. // Let me show you.

### 0:45 – 1:45 · The demo

> This is our working prototype, / on official scenario 2.1: / crane operation, Suderdeich. // (point at the verdict) DELAY. / Not a no. // (point at the reason) Why? / Gusts 12.4, / limit 12, / from eight o'clock. // (point at the timeline) This timeline checks every limit of this task, / every ten minutes. / At eight thirty / the gusts are back within the limit. // (point at the windows) The recommendation: / start from eight thirty, / at the latest one p.m. / The safest window, / the furthest from every limit, / is eleven to three. // The same check covers all six tasks of the challenge.

### 1:45 – 2:20 · Data, AI and technical approach

> Our approach: / one forecast call per scenario, / 12 in total. / Technicians read the downloaded pack, / so more users do not mean more calls. / A fixed rule engine checks every threshold / across the whole window. / The engine decides. / The AI only routes the question to the engine, / and every answer is a template filled with the engine's numbers: / a hallucinated wind speed / is not an option. // Up the tower, / while the app is open, / it keeps watching. / After a critical warning, / if the technician has not confirmed "I'm down" in fifteen minutes, / it alerts the ground. / No signal? / The message waits / and goes out when signal returns.

### 2:20 – 2:45 · Cost, scalability and deployment

> A projection for production, / on our own usage assumptions. / The forecast is shared across users / and the engine runs on the phone. / For a thousand technicians: / about 225 dollars a month, / 23 cents per person, / plus a small server. / Almost all of it is emergency SMS, / which today we only simulate. / Deployment: / today work orders come in as a file; / in production, / from the maintenance system.

### 2:45 – 3:00 · Closing

> 28 June 2025. / Up to twenty-six degrees. / No rain. / A perfect day to change a blade. // Our app says NO-GO: / at 11:40 the gusts cross the limit, / and a blade swap needs five hours you cannot split. // That is the accident / that never happens. // Thank you.

**Pronunciación** (de Aarón): gusts (gasts) · hub height (jab jait) · metres (MÍ-ters) · hallucinated (ja-LÚ-si-nei-tid) · Suderdeich (ZÚ-der-daij) · Natenstedt (NÁ-ten-shtet).

**Si se pasa de 3:00:** quitar primero «Not a no.» y «Deployment: today work orders come in as a file; in production, from the maintenance system.».

## Cifras del pitch y su respaldo (comprobadas con el motor sobre los packs oficiales)

| Cifra dicha | Valor comprobado |
|---|---|
| Viento 10,6 m/s, límite 11 (2.1) | 10,6 a las 08:00 del 22 feb (`crane_1`). **Es el valor de las 08:00, no una media del día** (media 08–17: 8,4). |
| Ráfagas 12,4 desde las 08:00; vuelven al límite a las 08:30 (valen exactamente 12,0, y 12 cumple porque la regla es ≤ 12) | Confirmado |
| Empezar desde 08:30, como tarde 13:00; ventana más segura 11:00–15:00 | Confirmado (`DELAY`, `earliest 08:30`, `latest 13:00`, `safest 11:00–15:00`) |
| 28 jun (5.2): hasta 26 °C, sin lluvia, ráfagas 12,1 a las 11:40 y hasta 13,3 después de las 13:10; se necesitan 5 h seguidas | Confirmado (21,2–26 °C; lluvia 0; humedad 65–82 %) |
| 225 $/mes, 23 céntimos por técnico | **Proyección**: 224 $ de SMS + 1,24 $ de IA en la nube. Usos y precios son supuestos de Aarón (20 preguntas y 2 escaladas al mes por técnico), no medidos. |

## Diapositivas corregidas

**1. Apertura.** «Can I safely perform this task, at this place, at this time?» Viento 10,6 (dentro del límite 11) frente a ráfagas 12,4 (fuera del límite 12).

**2. Technical feasibility: it runs and it is tested** (en lugar de «it already runs… funciona sin señal»)
- API forecast → pack on the phone (about 6–9 KB per site and day) → rule engine with the challenge thresholds, every 10 min → GO / DELAY / NO-GO + window.
- The AI routes the question; the engine decides; answers are templates with engine numbers.
- Tests: Python = JS on the 12 scenarios and on 408 plans; 20 edge cases; **95.4 %** on 1,000,000 generated sentences (our own generator); 0 false "I'm down" on those sentences.
- Engine and keyword rules run on the phone. Offline install needs HTTPS (production step). Messages to the ground queue and are sent when signal returns.

**3. Cost: a projection that grows with sites and alarms, not with questions**

| Item | Assumption (ours, not measured) | Per month, 1,000 technicians |
|---|---|---|
| Forecast | One download per scenario, shared by all technicians; API free of charge, per the organisers' Q&A | 0 $ |
| AI on the phone | Optional on-device model | 0 $ |
| Cloud AI (only with signal, when rules are unsure) | 20 questions/technician/month, ≈1,000 tokens in and 150 out; Llama 3.1 8B | ≈ 1.2 $ (upper bound) |
| Emergency SMS (**planned; simulated today**) | 2 escalations/technician/month; 0.112 $ per SMS to Germany | ≈ 224 $ |
| Server | One small server for everyone | to be quoted |
| **Total** | | **≈ 225 $ + server, ≈ 0.23 $ per technician** |

**4. Cierre.** «28 June · NO-GO» y «The accident that never happens».

## Cambios respecto a Aarón

| # | Frase de Aarón | Cambio | Motivo (auditoría) |
|---|---|---|---|
| 1 | «It works without signal, and a human always signs off» | «The check runs on the phone, and a human always signs off» | **F1.** Con HTTP por IP el navegador no registra el service worker, así que «tras una visita funciona en modo avión» no es cierto en el montaje de demo. El motor sí es local. Tampoco se probó en un móvil real (N4). |
| 2 | «If a technician never confirms "I'm down", it alerts the ground» | «After a critical warning, if the technician has not confirmed "I'm down" in fifteen minutes, it alerts the ground» | **F2.** La escalada exige un aviso crítico previo y ocurre una sola vez. En un trabajo sin avisos crítico no escala hasta horas después. |
| 3 | «No signal? The alert waits and goes out with the first bar» | «The message waits and goes out when signal returns» | **V15/D10.** Lo que espera en cola es el mensaje a tierra. En el móvil, el aviso suena igualmente. |
| 4 | «The AI understands the question **and explains the answer**» | «The AI only routes the question… every answer is a template filled with the engine's numbers» | **D1.** La IA no explica: las respuestas son plantillas. Decir «explica» invita a la pregunta «¿y si la IA se equivoca al explicar?». |
| 5 | «The AI runs on the phone, so a question costs nothing» | Quitado. Ahora: «the engine runs on the phone» | **F3/D9.** La IA en el móvil es opcional y no se midió en un móvil. Cuando las reglas dudan y hay señal, se usa la nube, que no es gratis. |
| 6 | «…about 225 dollars a month, almost all of it emergency SMS» | Se añade «a projection for production, on our own usage assumptions» y «which today we only simulate» | **Auditoría (SMS, costes).** El SMS es un canal simulado (`index.html`, «simulated SMS/data link»). Los usos son supuestos de Aarón y el coste no está cuantificado en el repo (N7). |
| 7 | «Work orders come in from the maintenance system, each one goes back with its verdict and safe window» | «Today work orders come in as a file; in production, from the maintenance system» | **V18.** Hoy es un CSV de ejemplo y un export; no hay conector. |
| 8 | «mean wind 10.6» | «wind 10.6» | Es el valor de las 08:00, no una media (la media 08–17 es 8,4). Un jurado que abra la línea de tiempo lo vería. |
| 9 | «Read in three seconds» | Quitado | Es una afirmación de UX sin medir; además la propia revisión de Aarón (U2) dice que el veredicto queda bajo las 6 tareas y no se ve sin bajar. |
| 10 | «Twenty-five degrees» | «Up to twenty-six degrees» | El 28 jun va de 21,2 a 26 °C. |
| 11 | «That is the accident that never happens» | ~~«That is the risk we help you avoid»~~ → **revertido por decisión del equipo: se mantiene «That is the accident that never happens»** | Mi juicio original (no de la auditoría) era que «el accidente que nunca ocurre» promete un resultado que no podemos demostrar. El equipo decidió conservar la frase de Aarón. |
| 12 | «The same check covers all six **official** tasks» | «all six tasks of the challenge» | **N1.** Los umbrales son los del documento, pero la tabla la tecleó el equipo y nadie la ha cotejado con el PDF. |
| 13 | Diapositiva A: «95,6 % de 1.000.000 de frases», «Funciona sin señal: la app se instala (PWA)» | 95,4 %, «generated by our own generator»; offline solo con HTTPS | **F5, F1.** El 95,41 % es la cifra actual; la PWA no se instala por HTTP/IP. |
| 14 | Diapositiva B: SMS y costes como hechos | Etiquetados «planned; simulated today», «ours, not measured», «upper bound» | Ver cambio 6. |
| 15 | «…and a human always signs off» | «…and the final decision stays with the supervisor» | NO PROBADO: la app solo muestra un aviso de texto (`index.html:297`); no hay flujo de firma ni bloqueo que obligue a una persona a autorizar. |
| 16 | «The check runs on the phone» | «The check runs in the phone's browser» | NO PROBADO: el motor es JS local, pero nunca se probó en un móvil real (`AUDITORIA` N4). «In the browser» dice lo que sí se sabe. |
| 17 | «one forecast call per site, stored on the phone» | «…loaded on the phone» | NO PROBADO: «stored» implica caché offline, y el service worker solo se registra en `localhost` o HTTPS (`index.html:893`, F1). |
| 18 | «Up the tower, the app keeps watching» | «Up the tower, while the app is open, it keeps watching» | NO PROBADO: la vigilancia es un `setInterval` de la página (`index.html:852`); con la pantalla bloqueada o en segundo plano el navegador lo frena (N4). |
| 19 | «…about 225 dollars a month, 23 cents per person…» (sin servidor) | Añadido «plus a small server» (la frase de SMS pasa a frase propia) | PROYECCIÓN: la diapositiva 3 deja el servidor «to be quoted»; dicho en voz, 225 $ y 23 céntimos sonaban a total. |
| 20 | «Technicians install the app once.» | Quitado (ya no se cita como primer recorte; el recorte de emergencia pasa a ser «Deployment…») | NO PROBADO: la instalación PWA necesita HTTPS y no se probó en móvil (F1, N4). Es una promesa de despliegue en presente. |
| 21 | «one forecast call per site, loaded on the phone» | «one forecast call per scenario, 12 in total. Technicians read the downloaded pack, so more users do not mean more calls» | Comprobado en `build_pack.py` y `core/weather.py`: un POST por pack (6 tareas × 2 intentos = 12), con las 7 variables y toda la ventana (5 días manager, 1 día técnico) en la misma llamada; el técnico lee el pack ya descargado. «With all variables and all days» se quita del texto hablado por duración y se mantiene en `PITCH_FINAL_JURADO.md`. |
| 22 | «API free per the organisers' Q&A» | «API free of charge, per the organisers' Q&A» | Solo redacción: no se afirma «sin límite»; la fuente es el Q&A de la organización. |

## Antes de subir al escenario (pendiente, no es redacción)

1. Que otra persona cotege `config/thresholds.csv` con el PDF de la organización (48 reglas). Hasta entonces, «official» se apoya en una tabla tecleada por el propio equipo (N1).
2. Si se quiere enseñar el modo sin conexión, hacerlo en `localhost` o por `https`, no por `http://IP`. No decirlo si no se ha ensayado en un móvil real.
3. Ensayar con cronómetro tras los cambios: la versión de Aarón ya estaba justa en 3:00.

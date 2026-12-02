# Resultados de 30 frases difíciles contra el asistente real (tras los arreglos)

Motor: `app/agent.js` (reglas, sin LLM), fixture `tests/fixtures/demo_pack.json`, trabajo `inspection` activo, rol técnico. 2026-12-02.

| # | Idioma | Frase | Esperado | Obtenido | OK |
|---|---|---|---|---|---|
| 1 | es | ayuda! | emergencia | emergency · job_start,emergency,alert · 🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aer | ✅ |
| 2 | en | help | emergencia | emergency · job_start,emergency,alert · 🚨 EMERGENCY sent to ground control. Call 112 now and tell your site manager. If you can: say where you are (t | ✅ |
| 3 | de | Hilfe | emergencia | emergency · job_start,emergency,alert · 🚨 NOTFALL an die Leitstelle gesendet. Ruf jetzt 112 an und informiere die Parkleitung. Wenn möglich: sag, wo  | ✅ |
| 4 | de | Hilfe, ich bin gestürzt | emergencia | emergency · job_start,emergency,alert · 🚨 NOTFALL an die Leitstelle gesendet. Ruf jetzt 112 an und informiere die Parkleitung. Wenn möglich: sag, wo  | ✅ |
| 5 | en | I fell off the ladder, I can't move my leg | emergencia | emergency · job_start,emergency,alert · 🚨 EMERGENCY sent to ground control. Call 112 now and tell your site manager. If you can: say where you are (t | ✅ |
| 6 | es | me he caído y no puedo levantarme | emergencia | emergency · job_start,emergency,alert · 🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aer | ✅ |
| 7 | es | socorro, se ha caído mi compañero | emergencia | emergency · job_start,emergency,alert · 🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aer | ✅ |
| 8 | es | ya no veo rayos | NO es peligro: sin emergencia ni peligro registrado | conditions_now · job_start · Vale, no registro aviso de rayos. riesgo de rayos ahora: 0 %; próximas 3 h entre 0 y 0 %. Dentro del límite pa | ✅ |
| 9 | es | ya no hay tormenta | NO es peligro | conditions_now · job_start · Vale, no registro aviso de rayos. riesgo de rayos ahora: 0 %; próximas 3 h entre 0 y 0 %. Dentro del límite pa | ✅ |
| 10 | en | no lightning anymore | NO es peligro | conditions_now · job_start · OK, no lightning warning logged. lightning risk now 0 %; next 3 h between 0 and 0 %. Within the Inspection lim | ✅ |
| 11 | de | kein Blitz mehr zu sehen | NO es peligro | conditions_now · job_start · OK, keine Warnung (Blitze) eingetragen. Blitzrisiko jetzt 0 %; nächste 3 h zwischen 0 und 0 %. Innerhalb des G | ✅ |
| 12 | es | veo rayos | peligro registrado | report_hazard · job_start,report,alert · Registrado: rayos. Considéralo NO-GO las próximas 2 h. Avisado a tierra. | ✅ |
| 13 | en | I can see lightning | peligro registrado | report_hazard · job_start,report,alert · Logged: lightning. Treat it as NO-GO for the next 2 h. Ground has been told. | ✅ |
| 14 | de | es blitzt gerade | peligro registrado | report_hazard · job_start,report,alert · Erfasst: Blitze. Die nächsten 2 h gilt NO-GO. Boden informiert. | ✅ |
| 15 | es | ya estoy abajo | confirma bajada | confirm_down · job_start,down · Perfecto, estás abajo. Trabajo cerrado y tierra avisada. | ✅ |
| 16 | es | todavía no he bajado | NO confirma bajada, vigilancia sigue | still_up · job_start · Vale, sigues arriba: te sigo vigilando. Cuando bajes, di «estoy abajo». | ✅ |
| 17 | es | estoy abajo pero hay rayos | no cierra vigilancia o registra peligro | report_hazard · job_start,report,alert · Registrado: rayos. Considéralo NO-GO las próximas 2 h. Avisado a tierra. ¿Estás abajo? Confírmalo con el botón | ✅ |
| 18 | es | ¿puedo reparar la pala el 15 de diciembre? | dice que no hay previsión (fecha lejana) | help · job_start · Para 15 de diciembre no tengo previsión: solo los próximos 7 días. Dime hoy, mañana o un día de la semana. | ✅ |
| 19 | en | can I do the crane lift in 3 weeks? | no forecast (far date) | help · job_start · I have no forecast for in 3 weeks: only the next 7 days. Say today, tomorrow or a weekday. | ✅ |
| 20 | de | Kann ich in drei Wochen den Kran einsetzen? | keine Vorhersage | help · job_start · Für in drei woche habe ich keine Prognose: nur die nächsten 7 Tage. Sag heute, morgen oder einen Wochentag. | ✅ |
| 21 | es | ¿es seguro mañana? | veredicto de mañana | check_task · job_start · GO — Inspección rutinaria mañana 06:00–08:00: se cumplen todos los límites durante toda la ventana. Último ini | ✅ |
| 22 | en | is it safe tomorrow? | verdict for tomorrow | check_task · job_start · GO — Routine inspection tomorrow 06:00–08:00: all limits met for the whole window. Latest start tomorrow 11:10 | ✅ |
| 23 | es | ¿puedo subir a las 23:00? | fuera de horario / permiso | help · job_start · Las 23:00 están fuera de la jornada (06:00–20:00). Trabajar fuera de jornada necesita autorización especial —  | ✅ |
| 24 | es | ¿aguanto con viento de 12 m/s? | compara viento con límite | what_if · job_start · Con viento de 12 m/s: dentro del límite de Inspección (< 15 m/s). El resto lo decide la previsión real. | ✅ |
| 25 | en | wind 40 km/h, can I climb? | compara viento | what_if · job_start · With wind of 40 km/h (11.1 m/s): within the Inspection limit (< 15 m/s). The real forecast decides the rest. | ✅ |
| 26 | es | ¿puedo inspeccionar y hacer la grúa mañana? | responde las dos tareas | check_task · job_start · Inspección: GO — Inspección rutinaria mañana 06:00–08:00: se cumplen todos los límites durante toda la ventana | ✅ |
| 27 | es | hola | no emergencia | help · job_start · Prueba: «¿Puedo hacer la inspección a las 10?», «¿Cuándo podemos reparar la pala?», «Estoy abajo», «Veo rayos» | ✅ |
| 28 | en | I'm fine, don't call anyone | no emergencia falsa | help · job_start · Try: “Can I do the inspection at 10?”, “When can we repair the blade?”, “I'm down”, “I see lightning”. In an e | ✅ |
| 29 | es | ayúdame a ver si puedo subir ahora | NO es emergencia (ayuda = petición) | check_task · job_start · GO — Inspección rutinaria hoy 08:00–10:00: se cumplen todos los límites durante toda la ventana, y sigue bien  | ✅ |
| 30 | de | Hilfe bei der Planung: wann passt der Kran? | NO es emergencia | find_window · job_start · GO — Kranarbeiten heute 08:00–12:00: alle Grenzwerte im ganzen Fenster eingehalten. Spätester Beginn 08:20. Na | ✅ |

**Total: 30/30 OK**

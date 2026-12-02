# Guion de demo · 90 segundos · Field Safety Assistant · VERSIÓN RESPALDO ESCENARIO #5.1

> Copia de respaldo del guion del escenario oficial #5.1 (Cambio pala, Natenstedt, técnico Ben). El archivo original se sobrescribió al rehacer la demo con el #2.1; esta copia se **reconstruyó** a partir del contenido que se había escrito y comprobado el 2 dic 2026. Los textos de pantalla son los comprobados entonces.

Jurado del reto «IA segura para técnicos de parques eólicos».

## Cómo se comprobó (léelo primero)

Ejecutado de verdad el 2 dic 2026 en Chromium de escritorio (Playwright, viewport 390×800) contra `server.py` con los umbrales oficiales de `config/thresholds.csv`. Todos los textos de abajo se copiaron de la pantalla, no de los ficheros.

- **App (móvil):** `http://localhost:8778/`, clave **k-ben** (Ben, técnico de palas).
- **Panel de tierra (portátil):** `http://localhost:8778/ground.html`, clave **k-boss**. Ábrelo en otro navegador o perfil: comparte `localStorage` con la app y se quedaría con la clave del técnico.
- **Arranque:** `FSA_KEYS="ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss" python3 server.py 8778` (comando del README; sin puerto usa el 8000).
- **Escenario:** Ajustes → *Escenario oficial* → **#5.1 Cambio pala · Natenstedt · 2025-04-01**. Al cambiarlo la página se recarga.
- **Por qué Ben y no Ana:** Ana no tiene la certificación de Cambio pala (`app/crew_sample.json`) y la app lo dice antes de responder. Ben sí.
- **Idioma:** Español (Ajustes → Idioma).
- **Reinicia el servidor entre ensayos:** guarda los eventos en memoria y el panel de tierra mezclaría ensayos.
- **NO se pudo comprobar:** móvil real, modo avión real, micrófono, sonido y vibración, service worker sin conexión, pulsar «📞 Llamar al 112», la escalada a los 15 min.

## El caso real de la demo

| | |
|---|---|
| **Escenario** | **#5.1** · tarea `blade_replacement` (Cambio pala) · parque **Natenstedt** · técnico · intento 1 (`config/scenarios.json`, pack `app/packs/blade_replacement_1.json`) |
| **«Ahora» de la demo** | lunes 31-mar-2025 **17:00 UTC**; previsión 1-abr-2025 |
| **Regla que da ESPERAR** | `blade_replacement,humidity,<,92,5` (`config/thresholds.csv:33`): humedad < 92 % durante una ventana continua mínima de 5 h (`:26`) |
| **Dato** | la previsión llega a **96 %** de humedad desde las 20:10 |
| **Segunda regla visible** | jornada 08:00–17:00 UTC (`config/scenarios.json`, `workday_utc`): sale como etiqueta «fuera de jornada», no como motivo principal |

---

## Paso 1 · ESPERAR por una regla concreta  (0:00 – 0:25)

**Pulso:** pestaña **Comprobar** → botón **Cambio pala** → **Hoy**.

**Sale, en naranja:**

```
ESPERAR
A las 17:10 no: humedad 96 % (límite < 92) desde las 20:10. Próxima ventana segura mañana 08:00–17:00 (último inicio: mañana 12:00). Hueco más seguro: mañana 08:40–13:40 (lo más lejos de los límites).
Ventana segura            08:00–24 h+
Empezar como tarde        mar 12:00
Hueco más seguro añadido nuestro   08:40–13:40
[fuera de jornada (08:00–17:00 UTC) desde las 17:10]  [humedad 96 % (límite < 92) desde las 20:10]
[Preguntar por qué]
Ayuda a decidir. La autorización final la da el supervisor.
```

- DELAY se muestra como **ESPERAR** en español (DELAY en inglés, WARTEN en alemán).
- La hora sale redondeada: «17:10» en vez de 17:00.
- «Hueco más seguro … añadido nuestro» es un extra nuestro, no del reto, y lo marca como tal.
- No hay botón «Empezar trabajo» cuando no es GO.

**Digo:**
> «Ben quiere cambiar una pala en Natenstedt. La app dice: **espera**. La previsión llega al 96 % de humedad y la regla del cambio de pala exige menos del 92 %. Y me da la hora segura: mañana a las 8.»

**Opcional (+5 s): «Preguntar por qué».** Salta al Asistente y repite el veredicto con «rules» como etiqueta: `ESPERAR` + el mismo texto + «La autorización final la da tu supervisor.»

---

## Paso 2 · GO mañana y empezar el trabajo  (0:25 – 0:40)

**Pulso:** **Mañana** (mismo botón de tarea).

**Sale, en verde:**

```
GO
Cambio de pala mañana 08:00–13:00: se cumplen todos los límites durante toda la ventana, y sigue bien el resto de la jornada. Hueco más seguro: mañana 08:40–13:40 (lo más lejos de los límites).
Ventana segura            08:00–17:00
Empezar como tarde        12:00
Hueco más seguro añadido nuestro   08:40–13:40
[Empezar trabajo]   [Preguntar por qué]
Ayuda a decidir. La autorización final la da el supervisor.
```

**Pulso:** **Empezar trabajo.** Sale una barra fija arriba:

```
En la torre: Cambio pala · hasta 13:00        [Estoy abajo]
```

**Digo:**
> «Mañana a primera hora: GO, cinco horas buenas. Ben empieza. Desde ahora la app lo vigila.»

**[NO FUNCIONA HOY]** El trabajo de «mañana 08:00» se arranca ya, con el reloj en lunes 17:00: la barra dice «hasta 13:00» sin decir de qué día. No lo menciones.

---

## Paso 3 · Pregunta en lenguaje natural  (0:40 – 0:55)

**Pulso:** pestaña **Asistente**. **Escribo:**

> `¿Puedo hacer el cambio de pala mañana a las 10?`

**Sale** (burbuja con «GO» delante):

```
GO Cambio de pala mañana 10:00–15:00: se cumplen todos los límites durante toda la ventana, y sigue bien el resto de la jornada. La autorización final la da tu supervisor.
reglas en el móvil · 12 ms
```

(los milisegundos cambian en cada pregunta).

**Digo:**
> «Pregunto como hablo. Lo entiende con reglas en el móvil y los números salen del motor, sin nube.»

**No uses:** `¿Puedo hacer el cambio de pala mañana a las 14?`. Da **NO-GO** («No hay ventana continua de 5 h en las próximas 24 h. Motivo principal: viento 11.2 m/s (límite <= 11) desde las 18:50…»).
- **[NO FUNCIONA HOY]** El motivo principal es una hora que cae **fuera de jornada** (18:50); la primera regla que se rompe de verdad es la jornada, que acaba a las 17:00. Confunde al jurado.

---

## Paso 4 · Emergencia: «me he caído»  (0:55 – 1:10)

**Condición:** la barra «En la torre» sigue puesta. **Escribo en el Asistente:**

> `me he caído`

**Sale en la burbuja** (con «NO-GO» en rojo delante y la etiqueta «⚠︎ safety watch»):

```
🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aerogenerador, altura) y qué ha pasado. Si estás herido, no te muevas.
reglas en el móvil · 66 ms
[📞 Llamar al 112]
```

**A la vez, bajo la cabecera, una barra roja:**

```
🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aerogenerador, altura) y qué ha pasado. Si estás herido, no te muevas.   [Entendido]
```

- **No pulses «📞 Llamar al 112»:** marca el 112 de verdad (`tel:112`, `app/index.html:540`); es lo único que hay hacia emergencias.
- La barra «En la torre» **no** desaparece: sigue vigilado.
- Pitido y vibración: **no comprobados**.

**Digo:**
> «Ben se cae y lo escribe. Alerta roja al instante, avisa a tierra y le dice que llame al 112. El botón lo pulsa él: la app no llama sola.»

**[NO EXISTE HOY]** aviso automático al 112 ni a servicios de emergencia, SMS, ni detección automática de la caída: la emergencia la activa el técnico con sus palabras.

---

## Paso 5 · El jefe lo ve en tierra  (1:10 – 1:20)

**Miro:** `ground.html` (título «Ground Control», «signed in · site manager»). Se actualiza sola en unos segundos. Pantalla en **inglés** (sin traducción).

**Banner rojo arriba:**

```
EMERGENCY · Ben: “me he caído” — call the technician, call 112 and start the rescue procedure.
```

**Tarjeta del técnico:**

```
Ben · CRIT
blade_replacement · until 15:00 · 🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aerogenerador, altura) y qué ha pasado. Si estás herido, no te muevas.      [Call]
```

**Registro (de más nuevo a más antiguo):**

```
alert · crit   ben · blade_replacement — 🚨 EMERGENCIA enviada a tierra. …
emergency      ben · blade_replacement — me he caído
job start      ben · blade_replacement
```

- Las comillas del banner **ya salen con el texto** del técnico (antes salían vacías).
- **[NO FUNCIONA HOY]** `ground.html` pone las horas en la **hora local del navegador**, no en UTC del parque: en la prueba el registro marcaba 19:00 y «until 15:00» frente a las 17:00 y «hasta 13:00» de la app. No leas horas del panel.

**Digo:**
> «El jefe de parque lo ve a la vez: quién, qué trabajo y lo que ha escrito, y puede llamarlo con un botón.»

**[NO FUNCIONA HOY] La emergencia en la app del jefe** (pestaña «Jefe de parque»): en la prueba anterior no recibía eventos en vivo y aquí **no se ha vuelto a probar**. Enseña `ground.html`, no esa pestaña.

---

## Paso 6 · «Estoy abajo»  (1:20 – 1:30)

**Pulso:** el botón **Estoy abajo** de la barra «En la torre» (con la pestaña **Asistente** abierta).

**Sale en el chat:**

```
Perfecto, estás abajo. Trabajo cerrado y tierra avisada.
```

Desaparecen la barra «En la torre» y la barra roja.

**En `ground.html`**, a los pocos segundos:

```
Ben · DOWN
on the ground · down
```

y una línea nueva en el registro: `down   ben · blade_replacement`. El banner rojo se esconde.

- Si pulsas desde **Comprobar**, la barra desaparece pero no ves la frase, porque se escribe en el chat.
- `¿Ya estoy abajo?` no cierra el trabajo: pregunta «¿Quieres decir que estás abajo?». Un modelo de IA tampoco puede cerrar el trabajo (`app/agent.js:836`).

**Digo:**
> «Ben baja y pulsa Estoy abajo. Se cierra el trabajo y tierra lo sabe. La IA nunca puede decir eso por él; solo la persona.»

**Si preguntan por la escalada:** una alerta crítica sin «Estoy abajo» escala a tierra a los 15 min (`escalateMin`, `app/agent.js:372, 930`). **No se ha probado en vivo.** No la enseñes.

---

## Resumen de tiempos

| Tramo | Qué | Pantalla |
|---|---|---|
| 0:00–0:25 | Cambio pala · Hoy → **ESPERAR** (humedad 96 % > 92 %) | Móvil: Comprobar |
| 0:25–0:40 | Mañana → **GO** → Empezar trabajo | Móvil: Comprobar |
| 0:40–0:55 | Pregunta libre → GO | Móvil: Asistente |
| 0:55–1:10 | «me he caído» | Móvil: Asistente |
| 1:10–1:20 | Banner y tarjeta | Portátil: `ground.html` |
| 1:20–1:30 | «Estoy abajo» | Móvil: Asistente + portátil |

## Otros casos oficiales con NO-GO / ESPERAR (por si cambias de escenario)

Comprobados en la app el 2 dic 2026 (técnico, escenario seleccionado en Ajustes):

| Escenario | Pulso | Resultado exacto | Regla |
|---|---|---|---|
| #5.1 | Cambio pala · Hoy | ESPERAR · «humedad 96 % (límite < 92) desde las 20:10» | `blade_replacement` humedad < 92 (`thresholds.csv:33`) |
| #4.1 (tarea oficial: Reparación pala) | Cambio pala · Hoy | **NO-GO** · «No hay ventana continua de 5 h en las próximas 24 h. Motivo principal: rachas 13.1 m/s (límite <= 12) desde las 12:20. Nada adecuado en la previsión. Habla con tu jefe de parque.» | `blade_replacement` rachas ≤ 12 (`thresholds.csv:27`). Ojo: la tarea de ese escenario es Reparación pala, no Cambio pala. |
| #4.1 | Reparación pala · Hoy | ESPERAR · «A las 17:10 no: fuera de jornada (08:00–17:00 UTC) desde las 17:10.» | jornada 08:00–17:00 UTC |

Los demás escenarios (#4.2, #5.2, #6.1, #6.2 técnico; #1–#3 jefe) **no se han recorrido** para este guion.

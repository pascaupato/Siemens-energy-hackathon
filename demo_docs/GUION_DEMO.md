# Guion de demo · 90 segundos · Field Safety Assistant

Jurado del reto «IA segura para técnicos de parques eólicos». Vista de **jefe de parque** (75 s) + bloque de **técnico** (15 s).

## Cómo se comprobó (léelo primero)

Ejecutado de verdad el 2 dic 2026 en Chromium de escritorio (Playwright, viewport 390×800) contra `server.py` con los umbrales oficiales de `config/thresholds.csv`. Los textos de pantalla se copiaron de la app, no de los ficheros.

- **Arranque:** `FSA_KEYS="ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss" python3 server.py 8778` (comando del README; sin puerto usa el 8000).
- **Jefe de parque (app):** `http://localhost:8778/`, clave **k-boss** → «Conectado como jefe de parque». Pestañas: Comprobar · Asistente · Jefe de parque · Ajustes.
- **Escenario:** Ajustes → *Escenario oficial* → **#2.1 Grúa · Suderdeich · 2025-02-22**. Al cambiarlo la página se recarga y la cabecera dice «#2.1 · Suderdeich (54.2°N, 8.9°E) · 2025-02-22 → 2025-02-27 · UTC», «08:00», «sábado».
- **Panel de tierra (solo bloque técnico):** `http://localhost:8778/ground.html`, clave k-boss, en **otro navegador o perfil**: comparte `localStorage` con la app y se quedaría con la clave del técnico.
- **Idioma:** Español (Ajustes → Idioma).
- **Reinicia el servidor entre ensayos:** guarda los eventos en memoria.
- **NO se pudo comprobar:** móvil real, modo avión real, micrófono, sonido y vibración, service worker sin conexión, pulsar «📞 Llamar al 112», la escalada a los 15 min.

## Lo esperado por el equipo frente a lo que sale

Esperado: DELAY por ráfagas 12,4 (límite ≤ 12) hasta las 08:30, ventana 08:30–17:00, inicio máximo 13:00, más segura 11:00–15:00.

| Dato | Esperado | En la app | |
|---|---|---|---|
| Veredicto | DELAY | **ESPERAR** (DELAY en español) | ✓ |
| Regla | ráfagas ≤ 12 | «rachas … (límite <= 12)» = `crane,wind_gust,<=,12,4` (`config/thresholds.csv:19`) | ✓ |
| Valor de las ráfagas | **12,4** | **12.3** con el inicio por defecto (08:10); **12.4** si pones la hora de inicio en **08:00** | ⚠ ver abajo |
| Ventana segura | 08:30–17:00 | 08:30–17:00 | ✓ |
| Inicio máximo | 13:00 | «último inicio: 13:00» | ✓ |
| Hueco más seguro | 11:00–15:00 | 11:00–15:00 | ✓ |

**Por qué 12.3 y no 12.4:** el pack `app/packs/crane_1.json` trae 12.4 m/s a las 08:00, 12.3 a las 08:10, 12.2 a las 08:20 y 12.0 a las 08:30. La app redondea el inicio a los 10 min siguientes («ahora» 08:00 → 08:10) y por eso enseña el valor de las 08:10. **Para que salga 12.4 pon la hora de inicio en 08:00** (campo de hora, paso 1). Con 08:00 el texto coincide con el del equipo.

## El caso real de la demo

| | |
|---|---|
| **Escenario** | **#2.1** · tarea `crane` (Grúa, **4 h**) · **Suderdeich** · jefe de parque · intento 1 · «ahora» sábado 22-feb-2025 08:00 UTC; previsión 22→27 feb (`config/scenarios.json`) |
| **Regla que da ESPERAR** | `crane,wind_gust,<=,12,4` (`config/thresholds.csv:19`): ráfagas ≤ 12 m/s durante una ventana continua mínima de 4 h (`:18-25`) |
| **Dato** | 12.4 m/s a las 08:00, baja a 12.0 a las 08:30 |
| **Otras reglas de la grúa que verá en la lista** | viento ≤ 11, rayos < 25, lluvia < 0.5, humedad < 95, temperatura entre -5 y 32 |

---

## Paso 1 · ESPERAR por una regla concreta  (0:00 – 0:25)

**Pulso:** pestaña **Comprobar** → en «Tareas de jefe de parque» el botón **Grúa** → **Hoy** → pon el campo de hora en **08:00** (duración **4 h**, ya sale por defecto).

**Sale, en naranja:**

```
ESPERAR
A las 08:00 no: rachas 12.4 m/s (límite <= 12) desde las 08:00. Próxima ventana segura hoy 08:30–17:00 (último inicio: 13:00). Hueco más seguro: hoy 11:00–15:00 (lo más lejos de los límites).
Ventana segura            08:30–17:00
Empezar como tarde        13:00
Hueco más seguro añadido nuestro   11:00–15:00
[rachas 12.4 m/s (límite <= 12) desde las 08:00]
[Preguntar por qué]
Ayuda a decidir. La autorización final la da el supervisor.
```

Debajo, la lista de límites de la grúa: viento <= 11, rachas <= 12, riesgo de rayos < 25, lluvia < 0.5, hielo en pala <= 0, temperatura < 32, temperatura > -5, humedad < 95, work_hours > 0.5.

- Con el inicio por defecto sale lo mismo con **08:10** y **12.3**: «A las 08:10 no: rachas 12.3 m/s (límite <= 12) desde las 08:10.» Los demás datos no cambian.
- «Hueco más seguro … añadido nuestro» es un extra nuestro, no del reto, y lo marca como tal.
- No hay botón «Empezar trabajo» cuando no es GO.

**Digo:**
> «Grúa de 4 horas en Suderdeich, sábado a las 8. La app dice: **espera**. Las ráfagas son 12,4 y el límite de la grúa es 12. A las 8:30 ya bajan; la ventana segura es de 8:30 a 17:00 y hay que empezar como tarde a las 13:00.»

---

## Paso 2 · La misma pregunta en lenguaje natural  (0:25 – 0:40)

**Pulso:** pestaña **Asistente**. **Escribo:**

> `¿Puedo hacer la grúa a las 8?`

**Sale** (burbuja con «ESPERAR» delante):

```
ESPERAR A las 08:00 no: rachas 12.4 m/s (límite <= 12) desde las 08:00. Próxima ventana segura hoy 08:30–17:00 (último inicio: 13:00). Hueco más seguro: hoy 11:00–15:00 (lo más lejos de los límites). La autorización final la da tu supervisor.
reglas en el móvil · 45 ms
```

(los milisegundos cambian). El asistente del jefe saluda con «Hola. Pregúntame por el equipo: «¿Quién puede hacer la grúa mañana?», «¿Qué hace Ben hoy?», «¿Cómo está el equipo?» — o por cualquier tarea y hora, como un técnico.»

**Digo:**
> «Pregunto como hablo y contesta con el mismo veredicto. Los números los pone el motor, en el móvil, sin nube.»

---

## Paso 3 · La semana: avisos tempranos y mejor día  (0:40 – 1:15)

**Pulso:** en el Asistente, botón **Plan de la semana**.

**Sale:**

```
Próximos 5 días · Suderdeich. ⚠ Avisos tempranos: dom 23 humedad 99 % (< 99) · mar 25 humedad 99 % (< 99) · mié 26 humedad 99 % (< 99). Grúa: sáb 22 ✓ 08:30–17:00 · dom 23 ✗ humedad · lun 24 ✗ viento · mar 25 ✗ humedad · mié 26 ✗ humedad. Mejor día para Grúa: sáb 22 (08:30–17:00). Otras tareas: Acceso: sáb lun · Correctivo: sáb · Cambio pala: sáb · Reparación pala: sáb · Inspección: sáb lun.
reglas en el móvil · 69 ms
```

**Pulso (opcional, +10 s):** pestaña **Jefe de parque** → **Vista semanal**. Arriba repite los avisos y el «Mejor día para Grúa: sáb 22 (08:30–17:00).» y debajo la tabla «QUÉ TAREAS CABEN CADA DÍA»:

```
Grúa 4 h   sáb 22 ✓ 08:30 · dom 23 ✕ humedad · lun 24 ✕ rachas · mar 25 ✕ humedad · mié 26 ✕ humedad
```

(leyenda: «ventana en horario laboral (primera hora)», «solo fuera de horario», «sin ventana (motivo principal)»).

**Digo:**
> «Y para la semana: avisos tempranos. La grúa solo cabe el sábado, de 8:30 a 17:00. El resto de la semana, humedad del 99 % y viento. Si no entra hoy a las 8, entra hoy más tarde.»

**[NO FUNCIONA HOY]** El resumen de texto dice «lun 24 ✗ **viento**» pero la tabla de la vista semanal pone «✕ **rachas**» para la misma celda. No leas esa celda en voz alta.

**[NO FUNCIONA HOY]** La pestaña «Jefe de parque» no se ha probado aquí como alerta en vivo de emergencias. Enseña `ground.html`, no esa pestaña, si te preguntan por emergencias.

**Otra cosa vista en la pestaña «Jefe de parque»:** la lista de «Órdenes de trabajo» (13 de ejemplo) trae 4 GO, 2 a reprogramar y 7 sin hueco. Algunas órdenes salen **NO-GO** con «humedad 99 % (límite < 95) desde las 08:00». Son órdenes de ejemplo desplazadas al escenario; no las uses como caso de demo.

---

## Bloque técnico · 15 s: «me he caído» y «Estoy abajo»  (1:15 – 1:30)

**Este bloque es otro dispositivo y otro escenario.** Un técnico no puede elegir el #2.1: Ajustes solo le deja los escenarios 4–6 («Technicians only see technician scenarios»). Se usa **Ben (clave k-ben), escenario #5.1 Cambio pala · Natenstedt**, probado igual que antes.

**Preparación antes de subir (sin contar tiempo):** móvil de Ben → Ajustes → #5.1 → Comprobar → **Cambio pala** → **Mañana** → **Empezar trabajo**. Sale la barra:

```
En la torre: Cambio pala · hasta 13:00        [Estoy abajo]
```

**[NO FUNCIONA HOY]** El trabajo de «mañana 08:00» arranca ya, con el reloj en lunes 17:00: la barra dice «hasta 13:00» sin decir de qué día. No lo menciones.

**Pulso:** pestaña **Asistente**. **Escribo:**

> `me he caído`

**Sale en la burbuja** (con «NO-GO» en rojo delante y la etiqueta «⚠︎ safety watch»):

```
🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aerogenerador, altura) y qué ha pasado. Si estás herido, no te muevas.
reglas en el móvil · 66 ms
[📞 Llamar al 112]
```

y una barra roja bajo la cabecera con el mismo texto y el botón **Entendido**. La barra «En la torre» sigue puesta.

**En `ground.html`** (clave k-boss, en inglés):

```
EMERGENCY · Ben: “me he caído” — call the technician, call 112 and start the rescue procedure.
Ben · CRIT
```

**Pulso:** botón verde **Estoy abajo** de la barra «En la torre».

**Sale en el chat:**

```
Perfecto, estás abajo. Trabajo cerrado y tierra avisada.
```

Desaparecen la barra «En la torre» y la barra roja. En `ground.html`: tarjeta «Ben · DOWN / on the ground · down», línea `down   ben · blade_replacement` y el banner rojo se esconde.

**Digo:**
> «Si el técnico se cae, lo escribe: alerta roja al instante y aviso a tierra. El botón del 112 lo pulsa él. Cuando baja, pulsa Estoy abajo y se cierra. La IA nunca puede decir eso por él.»

- **No pulses «📞 Llamar al 112»:** marca el 112 de verdad (`tel:112`, `app/index.html:540`).
- **[NO EXISTE HOY]** aviso automático al 112 o a servicios de emergencia, SMS, y detección automática de caídas: la emergencia la activa el técnico con sus palabras.
- Un modelo de IA tampoco puede cerrar el trabajo: su `confirm_down` se convierte en una pregunta con botones (`app/agent.js:836`).
- **[NO FUNCIONA HOY]** `ground.html` muestra las horas en **hora local del navegador**, no en UTC del parque (en la prueba: 19:00 y «until 15:00» frente a 17:00 y «hasta 13:00» de la app). No leas horas del panel.
- Si pulsas «Estoy abajo» desde **Comprobar**, la barra desaparece pero no ves la frase de confirmación, porque se escribe en el chat.

---

## Qué NO tocar en la demo

Fallos ya conocidos, **[NO FUNCIONA HOY]**. Si el jurado los pide, di «eso está pendiente» y vuelve al guion.

1. **«¿Puedo hacer el cambio de pala mañana a las 14?» en el #5.1.** Da NO-GO con «viento 11.2 m/s (límite <= 11) desde las 18:50»: ese motivo cae fuera de jornada (08:00–17:00 UTC) y la primera regla que se rompe es la jornada.
2. **La hora de `ground.html`.** Sale en hora local del navegador, no en UTC del parque (en la prueba, 19:00 y «until 15:00» frente a 17:00 y «hasta 13:00» de la app). No leas horas del panel de tierra.
3. **La barra «En la torre» al empezar un trabajo de mañana (#5.1).** El trabajo de «mañana 08:00» arranca ya, con el reloj en lunes 17:00, y la barra dice «hasta 13:00» sin decir de qué día. Prepara la sesión de Ben antes de subir y no comentes la barra.
4. **«lun 24 ✗ viento» del resumen de la semana (#2.1).** La tabla de la vista semanal pone «✕ rachas» para la misma celda. No leas esa celda en voz alta.
5. **La pestaña «Jefe de parque» como alerta de emergencia en vivo.** No se ha probado; las emergencias se enseñan en `ground.html`. Sus órdenes de ejemplo salen NO-GO por humedad al 99 %: no son caso de demo.
6. **Cambiar de escenario a mitad de demo.** La página se recarga.
7. **«📞 Llamar al 112».** Marca el 112 de verdad. Señálalo, no lo pulses.
8. **Modo avión durante el paso de tierra** y **«Estoy abajo» desde Comprobar** (la barra desaparece pero no se ve la confirmación, porque se escribe en el chat).

## Resumen de tiempos

| Tramo | Qué | Pantalla |
|---|---|---|
| 0:00–0:25 | Grúa · Hoy · 08:00 → **ESPERAR** (rachas 12.4 > 12) | Jefe: Comprobar |
| 0:25–0:40 | «¿Puedo hacer la grúa a las 8?» | Jefe: Asistente |
| 0:40–1:15 | «Plan de la semana»: avisos tempranos y mejor día | Jefe: Asistente / Vista semanal |
| 1:15–1:30 | «me he caído» + «Estoy abajo» | Técnico (Ben, #5.1) + `ground.html` |

## Otros casos oficiales con NO-GO / ESPERAR (comprobados el 2 dic 2026)

| Escenario | Pulso | Resultado exacto | Regla |
|---|---|---|---|
| #2.1 (jefe) | Grúa · Hoy · 08:00 | ESPERAR · «rachas 12.4 m/s (límite <= 12) desde las 08:00» | `crane` rachas ≤ 12 (`thresholds.csv:19`) |
| #5.1 (técnico) | Cambio pala · Hoy | ESPERAR · «humedad 96 % (límite < 92) desde las 20:10» | `blade_replacement` humedad < 92 (`thresholds.csv:33`) |
| #4.1 (técnico) | Cambio pala · Hoy | **NO-GO** · «No hay ventana continua de 5 h en las próximas 24 h. Motivo principal: rachas 13.1 m/s (límite <= 12) desde las 12:20. Nada adecuado en la previsión. Habla con tu jefe de parque.» | `blade_replacement` rachas ≤ 12 (`thresholds.csv:27`). La tarea oficial de ese escenario es Reparación pala, no Cambio pala. |

**[NO FUNCIONA HOY]** En #5.1, «¿Puedo hacer el cambio de pala mañana a las 14?» da NO-GO con «viento 11.2 m/s (límite <= 11) desde las 18:50»: el motivo principal cae fuera de jornada (08:00–17:00 UTC), y la primera regla que se rompe es la jornada. Confunde; no lo uses.

Los demás escenarios (#1.x, #2.2, #3.x, #4.2, #5.2, #6.x) **no se han recorrido** para este guion.

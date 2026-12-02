# ENSAYO DEMO · hoja del día · 90 s · Field Safety Assistant

Detalle de cada pantalla en `GUION_DEMO.md`. Probado en navegador de escritorio el 2 dic 2026.

**Montaje (jefe, 75 s):** móvil o navegador con la app (clave **k-boss**, idioma **Español**, Ajustes → *Escenario oficial* → **#2.1 Grúa · Suderdeich · 2025-02-22**; la página se recarga).
**Montaje (técnico, 15 s):** segundo móvil con la app (clave **k-ben**, escenario **#5.1 Cambio pala · Natenstedt**) + portátil con `ground.html` (clave **k-boss**, otro navegador o perfil) · mismo Wi-Fi.
**Antes de subir:** reiniciar servidor (`FSA_KEYS="ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss" python3 server.py`; el README usa el puerto 8000) · volumen alto · en el móvil de Ben ya hecho **Cambio pala → Mañana → Empezar trabajo** (barra «En la torre: Cambio pala · hasta 13:00») · panel de tierra con la tarjeta de Ben en UP.
**Por qué dos escenarios:** el técnico no puede elegir el #2.1 (solo ve los 4–6).

**Caso de la demo:** escenario **#2.1** (Suderdeich, `crane`, 4 h). ESPERAR por la regla `wind_gust ≤ 12` (`config/thresholds.csv:19`): rachas 12.4 m/s a las 08:00, 12.0 a las 08:30.

## 1 · Pasos en orden

| Tiempo | Acción | Debe salir | Digo |
|---|---|---|---|
| 0:00 | Comprobar → **Grúa** + **Hoy**, hora de inicio **08:00** | **ESPERAR** (naranja): «A las 08:00 no: rachas 12.4 m/s (límite <= 12) desde las 08:00. Próxima ventana segura hoy 08:30–17:00 (último inicio: 13:00). Hueco más seguro: hoy 11:00–15:00 (lo más lejos de los límites).» Ventana segura 08:30–17:00 · Empezar como tarde 13:00 · Hueco más seguro añadido nuestro 11:00–15:00 | «Espera: las ráfagas son 12,4 y el límite de la grúa es 12. A las 8:30 bajan; ventana de 8:30 a 17:00, último inicio a las 13:00.» |
| 0:25 | Asistente, escribir `¿Puedo hacer la grúa a las 8?` | **ESPERAR** con el mismo texto + «La autorización final la da tu supervisor.» + «reglas en el móvil · NN ms» | «Pregunto como hablo. Números del motor, sin nube.» |
| 0:40 | Asistente, botón **Plan de la semana** | «Próximos 5 días · Suderdeich. ⚠ Avisos tempranos: dom 23 humedad 99 % (< 99) · mar 25 … · mié 26 … Grúa: sáb 22 ✓ 08:30–17:00 · dom 23 ✗ humedad · lun 24 ✗ viento · mar 25 ✗ humedad · mié 26 ✗ humedad. Mejor día para Grúa: sáb 22 (08:30–17:00). …» (opcional: pestaña Jefe de parque → Vista semanal) | «Para la semana: la grúa solo cabe el sábado, de 8:30 a 17:00. Después, humedad del 99 % y viento.» |
| 1:15 | **Móvil de Ben**, Asistente, escribir `me he caído` | Burbuja con NO-GO rojo y barra roja «🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora…». **No pulsar «Llamar al 112»** (marca de verdad). En `ground.html`: «EMERGENCY · Ben: “me he caído” — call the technician, call 112 and start the rescue procedure.» y «Ben · CRIT» | «Se cae y lo escribe. Alerta roja y aviso a tierra. El botón del 112 lo pulsa él.» |
| 1:25 | Botón **Estoy abajo** | «Perfecto, estás abajo. Trabajo cerrado y tierra avisada.» Barras desaparecen. En tierra: «Ben · DOWN» y línea `down` | «Baja, confirma y se cierra. La IA nunca puede decir eso por él.» |

**Si el valor sale 12.3:** el inicio por defecto es 08:10 y la app enseña las ráfagas de las 08:10 («A las 08:10 no: rachas 12.3 m/s…»). Pon el campo de hora en 08:00 para ver 12.4, que es el valor que da el equipo. Ventana, último inicio y hueco más seguro no cambian.

## Qué NO tocar en la demo

1. **«¿Puedo hacer el cambio de pala mañana a las 14?» en el #5.1:** NO-GO con «viento 11.2 m/s (límite <= 11) desde las 18:50», fuera de jornada. **[NO FUNCIONA HOY]**
2. **La hora de `ground.html`:** hora local del navegador, no UTC del parque (19:00 en vez de 17:00). **[NO FUNCIONA HOY]**
3. **La barra «En la torre» al empezar mañana (#5.1):** «hasta 13:00» sin día; el trabajo de mañana arranca con el reloj en lunes 17:00. **[NO FUNCIONA HOY]**
4. **«lun 24 ✗ viento»** del resumen de la semana (#2.1): la tabla dice «✕ rachas» para la misma celda. **[NO FUNCIONA HOY]**
5. **La pestaña «Jefe de parque»** como alerta de emergencia en vivo (no re-probada) y sus órdenes de ejemplo (NO-GO por humedad 99 %).
6. **«📞 Llamar al 112»** (marca de verdad), **cambiar de escenario** a mitad (recarga), **modo avión** en el paso de tierra, **«Estoy abajo» desde Comprobar** (sin confirmación visible).

**Detalle de lo mismo:**
- Leer «lun 24 ✗ viento» del resumen de la semana: **[NO FUNCIONA HOY]** la tabla de la vista semanal pone «✕ rachas» para la misma celda.
- Enseñar la pestaña «Jefe de parque» como alerta de emergencia en vivo (**[NO FUNCIONA HOY]**, no re-probado) y usar sus órdenes de ejemplo como caso (salen NO-GO de humedad 99 %).
- Leer horas del panel de tierra: **[NO FUNCIONA HOY]** salen en hora local del navegador (19:00 en vez de 17:00).
- Decir «hasta 13:00» de la barra de Ben como si fuera hoy: **[NO FUNCIONA HOY]** el trabajo de mañana arranca con el reloj en lunes 17:00.
- `¿Puedo hacer el cambio de pala mañana a las 14?` en el #5.1: **[NO FUNCIONA HOY]** da NO-GO por «viento 11.2 m/s … desde las 18:50», fuera de jornada.
- Modo avión durante el paso de tierra, pulsar «Estoy abajo» desde Comprobar (no se ve confirmación), cambiar de escenario a mitad (recarga la página).

## 2 · Si falla algo (alternativa en 10 s)

| Fallo | Qué hacer en 10 s |
|---|---|
| **Sin internet / Wi-Fi** | Los pasos del jefe funcionan en el móvil sin red (motor y reglas son locales). Pulsa la pill de cobertura para simular «Sin cobertura (guardado)» y sigue. Para tierra: enseña la captura/vídeo y di «los mensajes se guardan y llegan marcados *delayed*». **No recargues la página**: por `http://<ip>` puede quedar en blanco (el service worker no se ha probado en móvil real). |
| **Servidor caído** | Si la entrada con clave falla, pulsa **«Demo sin servidor»**: los pasos del jefe y «Estoy abajo» funcionan en local. El panel de tierra pasa a vídeo/captura. Di: «Tierra recibe cuando el servidor está disponible.» |
| **La app no responde / se congela** | Recarga (si el servidor responde). Si no: Ajustes → **Reiniciar demo**. Último recurso: `http://localhost:8000` en el portátil. |
| **No salta la alerta** | 1) Comprueba que sigue la barra «En la torre»; si no, **Cambio pala → Mañana → Empezar trabajo** y repite. 2) Escribe otra vez exactamente `me he caído`. 3) Si la pill dice «Sin cobertura», púlsala para volver a «Con cobertura»: tierra recibirá los mensajes en cola como *delayed*. 4) Si nada: captura y sigue con «Estoy abajo». |
| **El panel de tierra enseña eventos viejos** | No reiniciaste el servidor: guarda en memoria los últimos 500 eventos. Reinícialo y repite la preparación. |
| **Sale 12.3 en vez de 12.4** | Ver el recuadro de arriba: pon la hora de inicio en 08:00. |

*Llevar siempre: capturas/vídeo de los pasos 1, 4 y 5, móvil cargado, portátil en el mismo Wi-Fi.*

## 3 · Preguntas difíciles del jurado

1. **¿Funciona de verdad sin internet?** El motor y las reglas corren en el móvil y las respuestas llevan «reglas en el móvil». El modo avión real y el modo sin conexión por `http` no están probados en un móvil real. El LLM local es opcional y hay que descargarlo antes.
2. **¿Son los límites oficiales?** Sí. `config/thresholds.csv` tiene los umbrales oficiales del reto (6 tareas; p. ej. `crane` rachas ≤ 12 y 4 h, `site_access` viento ≤ 15, rachas ≤ 20, rayos < 75, ventana 9 h) y los antiguos están en `thresholds_prechallenge.csv`. La jornada 08:00–17:00 UTC sale de `config/scenarios.json`. Cambiar límites exige regenerar el pack (`build_pack.py`), no reescribir la app.
3. **¿Por qué 12.4 y no 12.3?** La previsión es a 10 min: 12.4 a las 08:00, 12.3 a las 08:10, 12.0 a las 08:30. La app redondea el inicio a los 10 min siguientes; con el inicio a las 08:00 enseña 12.4.
4. **¿Y si la IA se equivoca?** El modelo solo interpreta la frase. El número lo calcula el motor y la respuesta sale de plantillas. «Estoy abajo» nunca lo confirma el LLM: su `confirm_down` se convierte en una pregunta con botones (`app/agent.js:836`). En el test ciego con frases humanas nuevas las reglas acertaron ~81–85 % antes de afinar; ese hueco es el trabajo del LLM y su medida sigue en evaluación.
5. **¿Y si el técnico no pulsa «Estoy abajo»?** Hay avisos escalonados y una alerta crítica sin confirmar escala a tierra a los 15 min (`escalateMin`, `app/agent.js:372, 930`). **No se ha probado en vivo**; solo está en el código y en los tests del agente.
6. **¿Detecta solo una caída?** **[NO EXISTE HOY]** sensores ni detección automática. La emergencia se activa cuando el técnico la dice o la escribe.
7. **¿Avisa al 112?** **[NO EXISTE HOY]** aviso automático a emergencias ni SMS. Hay mensaje «Llama al 112», botón «📞 Llamar al 112» (`tel:112`, `app/index.html:540`) que pulsa la persona, y aviso a tierra con el texto del técnico (`agent.js:491-496`, `ground.html:62`).
8. **¿La previsión es en tiempo real?** Es un paquete de previsión a 10 min construido con la API de la organización, y la app lo usa sin conexión. Si el dato envejece, avisa «Previsión hace N h». No mide el viento en la torre.
9. **¿El jefe recibe la emergencia en su móvil?** Hoy la recibe el panel `ground.html`. La pestaña «Jefe de parque» de la app **no se ha vuelto a probar** como alerta en vivo.
10. **¿Puede responder «qué pasaría si espero 2 horas»?** **[NO EXISTE HOY]** como pregunta temporal. Sí existe un what-if de **valor de viento** (`agent.js:753-769`, no re-probado aquí) y responde ESPERAR/GO/NO-GO para una hora o un día concretos con la ventana segura.
11. **¿Por qué el motivo de un NO-GO es a veces una hora de la noche?** **[NO FUNCIONA HOY]** el motor cita la regla meteorológica aunque antes se rompa la jornada (08:00–17:00 UTC). Caso: #5.1, cambio de pala mañana a las 14.

**Cierre si preguntan quién decide:** la app ayuda a decidir, la autorización final es del supervisor (lo dice en pantalla).

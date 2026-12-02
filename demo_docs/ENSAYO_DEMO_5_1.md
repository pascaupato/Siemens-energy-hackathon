# ENSAYO DEMO · hoja del día · 90 s · Field Safety Assistant · VERSIÓN RESPALDO ESCENARIO #5.1

> Copia de respaldo del ensayo del escenario oficial #5.1. El original se sobrescribió al rehacer la demo con el #2.1; esta copia se **reconstruyó** a partir del contenido escrito y comprobado el 2 dic 2026. Detalle de cada pantalla en `GUION_DEMO_5_1.md`.

**Montaje:** móvil con la app (clave **k-ben**, Ben, idioma **Español**, Ajustes → *Escenario oficial* → **#5.1 Cambio pala · Natenstedt**) · portátil con `ground.html` (clave **k-boss**, otro navegador o perfil) · mismo Wi-Fi.
**Antes de subir:** reiniciar servidor (`FSA_KEYS="ana=k-ana,ben=k-ben,carla=k-carla,david=k-david,manager=k-boss" python3 server.py`; el README usa el puerto 8000) · elegir el escenario #5.1 (la página se recarga) · volumen alto · pestaña **Comprobar** · «Con cobertura» · panel de tierra con «No technician has started a job yet».
**Por qué Ben:** Ana no tiene certificación de Cambio pala y la app se lo dice.

**Caso de la demo:** escenario **#5.1** (Natenstedt, `blade_replacement`). ESPERAR por la regla `humidity < 92` (`config/thresholds.csv:33`, ventana 5 h `:26`): la previsión llega a 96 % desde las 20:10.

## 1 · Pasos en orden

| Tiempo | Acción | Debe salir | Digo |
|---|---|---|---|
| 0:00 | Comprobar → **Cambio pala** + **Hoy** | **ESPERAR** (naranja): «A las 17:10 no: humedad 96 % (límite < 92) desde las 20:10. Próxima ventana segura mañana 08:00–17:00 (último inicio: mañana 12:00).» Etiquetas «fuera de jornada (08:00–17:00 UTC) desde las 17:10» y «humedad 96 % (límite < 92) desde las 20:10» | «Espera: la humedad llega al 96 % y el límite es 92. Y me da la hora segura: mañana a las 8.» |
| 0:25 | **Mañana** → **Empezar trabajo** | **GO** (verde): «Cambio de pala mañana 08:00–13:00: se cumplen todos los límites durante toda la ventana…». Barra «En la torre: Cambio pala · hasta 13:00» | «Mañana: GO, cinco horas buenas. Ben empieza y la app lo vigila.» |
| 0:40 | Pestaña **Asistente**, escribir `¿Puedo hacer el cambio de pala mañana a las 10?` | **GO** «Cambio de pala mañana 10:00–15:00…» + «reglas en el móvil · NN ms» | «Pregunto como hablo. Números del motor, sin nube.» |
| 0:55 | Escribir `me he caído` | Burbuja con NO-GO rojo y barra roja «🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora…». **No pulsar «Llamar al 112»** (marca de verdad) | «Alerta roja al instante, avisa a tierra. El botón del 112 lo pulsa él; la app no llama sola.» |
| 1:10 | Mirar el portátil (`ground.html`) | Banner «EMERGENCY · Ben: “me he caído” — call the technician, call 112 and start the rescue procedure.», tarjeta «Ben · CRIT», registro `alert · crit` / `emergency` / `job start` | «El jefe lo ve: quién, qué trabajo y lo que ha escrito.» |
| 1:20 | En **Asistente**, botón **Estoy abajo** | «Perfecto, estás abajo. Trabajo cerrado y tierra avisada.» Barras desaparecen. En tierra: «Ben · DOWN» y línea `down` | «Baja, confirma y se cierra. La IA nunca puede decir eso por él.» |

**No hacer:**
- `¿Puedo hacer el cambio de pala mañana a las 14?` → da NO-GO con «viento 11.2 m/s (límite <= 11) desde las 18:50»: **[NO FUNCIONA HOY]** el motivo principal cae fuera de jornada (17:00). Confunde.
- Leer horas del panel de tierra: **[NO FUNCIONA HOY]** salen en hora local del navegador (19:00 en vez de 17:00).
- Decir «hasta 13:00» como si fuera hoy: **[NO FUNCIONA HOY]** el trabajo de mañana arranca con el reloj en lunes 17:00.
- Enseñar la pestaña «Jefe de parque» como alerta en vivo (no re-probado), modo avión durante el paso de tierra, pulsar «Estoy abajo» desde Comprobar (no se ve confirmación), cambiar de escenario a mitad (recarga la página).

## 2 · Si falla algo (alternativa en 10 s)

| Fallo | Qué hacer en 10 s |
|---|---|
| **Sin internet / Wi-Fi** | Pasos 1–3 funcionan en el móvil sin red (motor y reglas son locales). Pulsa la pill de cobertura para simular «Sin cobertura (guardado)» y sigue. Para tierra: enseña la captura/vídeo del paso de `ground.html` y di «los mensajes se guardan y llegan marcados *delayed*». **No recargues la página**: por `http://<ip>` puede quedar en blanco (el service worker no se ha probado en móvil real). |
| **Servidor caído** | Si la entrada con clave falla, pulsa **«Demo sin servidor»**: pasos 1–3 y «Estoy abajo» funcionan en local. El panel de tierra pasa a vídeo/captura. Di: «Tierra recibe cuando el servidor está disponible.» |
| **La app no responde / se congela** | Recarga (si el servidor responde). Si no: Ajustes → **Reiniciar demo**. Último recurso: `http://localhost:8000` en el portátil con la clave de Ben. |
| **No salta la alerta** | 1) Comprueba que sigue la barra «En la torre»; si no, **Mañana** → «Empezar trabajo» y repite. 2) Escribe otra vez exactamente `me he caído`. 3) Si la pill dice «Sin cobertura», púlsala para volver a «Con cobertura»: tierra recibirá los mensajes en cola como *delayed*. 4) Si nada: captura y sigue con «Estoy abajo». |
| **El panel de tierra enseña eventos viejos** | No reiniciaste el servidor: guarda en memoria los últimos 500 eventos. Reinícialo y repite el paso 2. |

*Llevar siempre: capturas/vídeo de los pasos 4 y 5, móvil cargado, portátil en el mismo Wi-Fi.*

## 3 · Preguntas difíciles del jurado

1. **¿Funciona de verdad sin internet?** El motor y las reglas corren en el móvil y las respuestas llevan «reglas en el móvil». El modo avión real y el modo sin conexión por `http` no están probados en un móvil real. El LLM local es opcional y hay que descargarlo antes.
2. **¿Son los límites oficiales?** Sí. `config/thresholds.csv` tiene los umbrales oficiales del reto (6 tareas; p. ej. `site_access` viento ≤ 15, rachas ≤ 20, rayos < 75, ventana 9 h) y los antiguos están en `thresholds_prechallenge.csv`. La jornada 08:00–17:00 UTC sale de `config/scenarios.json`. Cambiar límites exige regenerar el pack (`build_pack.py`), no reescribir la app.
3. **¿Y si la IA se equivoca?** El modelo solo interpreta la frase. El número lo calcula el motor y la respuesta sale de plantillas. «Estoy abajo» nunca lo confirma el LLM: su `confirm_down` se convierte en una pregunta con botones (`app/agent.js:836`). En el test ciego con frases humanas nuevas las reglas acertaron ~81–85 % antes de afinar; ese hueco es el trabajo del LLM y su medida sigue en evaluación.
4. **¿Y si el técnico no pulsa «Estoy abajo»?** Hay avisos escalonados y una alerta crítica sin confirmar escala a tierra a los 15 min (`escalateMin`, `app/agent.js:372, 930`). **No se ha probado en vivo**; solo está en el código y en los tests del agente.
5. **¿Detecta solo una caída?** **[NO EXISTE HOY]** sensores ni detección automática. La emergencia se activa cuando el técnico la dice o la escribe.
6. **¿Avisa al 112?** **[NO EXISTE HOY]** aviso automático a emergencias ni SMS. Hay mensaje «Llama al 112», botón «📞 Llamar al 112» (`tel:112`, `app/index.html:540`) que pulsa la persona, y aviso a tierra con el texto del técnico (`agent.js:491-496`, `ground.html:62`).
7. **¿La previsión es en tiempo real?** Es un paquete de previsión a 10 min construido con la API de la organización, y la app lo usa sin conexión. Si el dato envejece, avisa «Previsión hace N h». No mide el viento en la torre.
8. **¿El jefe recibe la emergencia en su móvil?** Hoy la recibe el panel `ground.html`. La pestaña «Jefe de parque» de la app **no se ha vuelto a probar** como alerta en vivo.
9. **¿Puede responder «qué pasaría si espero 2 horas»?** **[NO EXISTE HOY]** como pregunta temporal. Sí existe un what-if de **valor de viento** (`agent.js:753-769`, no re-probado aquí) y responde GO/ESPERAR/NO-GO para una hora o un día concretos con la ventana segura.
10. **¿Por qué el motivo de un NO-GO es a veces una hora de la noche?** **[NO FUNCIONA HOY]** el motor cita la regla meteorológica aunque antes se rompa la jornada (08:00–17:00 UTC). Caso: #5.1, cambio de pala mañana a las 14.

**Cierre si preguntan quién decide:** la app ayuda a decidir, la autorización final es del supervisor (lo dice en pantalla).

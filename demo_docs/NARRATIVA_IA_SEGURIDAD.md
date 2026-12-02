# Narrativa para el jurado: IA y seguridad

Todo lo de este documento está sacado de lo que hace el código (`core/engine.py`, `app/engine.js`, `app/agent.js`, `app/index.html`, `server.py`, `README.md`, `eval/EVAL.md`). Lo que no existe está marcado **[NO EXISTE HOY]**.

> Nota: no hay carpeta `docs/` en el repositorio. Se han leído `README.md`, `eval/EVAL.md`, `core/` y `app/agent.js`. Se han mirado además `app/index.html` y `server.py` para comprobar la cola sin cobertura y la ruta a la nube.

---

## La idea en una frase

**La IA entiende lo que dice el técnico. El motor decide. La IA nunca decide ni escribe un número de seguridad.**

---

## 1. Qué decide el motor y qué hace la IA

### El motor decide (reglas, sin IA)

- Lee la tabla de límites (`config/thresholds.csv`: tarea, variable, operador, límite, horas mínimas) y la previsión del tiempo cada 10 minutos.
- Exige que **todas** las condiciones de la tarea se cumplan **a la vez** durante una **ventana continua**. No se permite partir la ventana.
- Devuelve una de tres respuestas:
  - **GO**: la ventana planificada cumple todo.
  - **DELAY**: ahora no, pero hay una ventana segura más tarde.
  - **NO-GO**: no hay ventana adecuada en el periodo evaluado.
- Si falta previsión para esa hora, devuelve **NO DATA** y no inventa nada.
- Añade datos calculados con la misma tabla: hora de último inicio, y los avisos de "cerca del límite" (margen del 10 %, extra nuestro y marcado como tal).
- Hay un motor de referencia en Python (`core/engine.py`) y un port en JavaScript para el móvil (`app/engine.js`). El README dice que dan el mismo resultado en 408 planes y en una matriz de 7 días.
- **Los límites de `config/thresholds.csv` son los OFICIALES del reto** (6 tareas; p. ej. `site_access`: viento ≤ 15, rachas ≤ 20, rayos < 75, ventana mínima 9 h, líneas 2-4). Los antiguos provisionales están aparte en `config/thresholds_prechallenge.csv`. `tests/test_official.py` los comprueba. *(Corregido: antes decía que la tabla oficial estaba pendiente.)*

### La IA hace una sola cosa: traducir palabras a una consulta

- El técnico escribe o dice una frase libre en español, inglés o alemán.
- La IA la convierte en **una llamada a una herramienta** con una lista cerrada: `check_task`, `find_window`, `conditions_now`, `week_overview`, `report_hazard`, `confirm_down`, `acknowledge`, `help`.
- Su salida está limitada por un esquema JSON. La tarea, el día, el peligro y el idioma solo pueden tomar valores de listas cerradas. La hora debe tener formato HH:MM. Si la respuesta no es válida, se descarta (`validIntent`).
- **Primero van las reglas de palabras clave** (siempre activas, menos de 0,1 ms). El modelo se consulta **solo cuando las reglas no están seguras**. Es el orden que mejor funcionó al medirlo.
- Orden de prioridad cuando las reglas dudan: modelo en el móvil (Qwen3.5 vía WebLLM, opcional) → modelo en la nube (solo si hay cobertura y el servidor tiene clave) → reglas.

### Lo que el técnico lee

- La respuesta sale de **plantillas fijas** en EN/ES/DE que rellenan los números que calculó el motor (`describe()` en `agent.js`).
- La IA no redacta la respuesta. Ningún número llega al técnico sin haber salido del motor.
- Toda respuesta de planificación termina con: *"La autorización final la da tu supervisor."* (`human`).

---

## 2. Qué NO puede hacer la IA, y por qué es seguro

| Lo que la IA no puede hacer | Cómo lo impide el código |
|---|---|
| Dar un GO, DELAY o NO-GO | El estado lo calcula `E.assess(...)`. El modelo solo elige qué herramienta se llama. |
| Escribir o cambiar un número (viento, hora, límite) | Las respuestas son plantillas con datos del motor. La IA no genera texto para el técnico. |
| Cambiar un límite o saltarse una regla | Los límites viven en el CSV y los lee el motor. La IA no tiene acceso a ellos. |
| Inventar valores fuera de lo permitido | El esquema cierra tareas, días, peligros e idiomas. Lo que no encaja se descarta. |
| **Dar por cerrada la vigilancia ("estoy abajo")** | Si la IA devuelve `confirm_down`, el código lo convierte en una **pregunta con botones** al técnico (`app/agent.js:836`). Solo la persona, o una frase que las reglas reconocen con seguridad, puede cerrar el trabajo. |
| Anular un aviso de peligro | Un reporte del técnico ("veo rayos") fuerza **NO-GO durante 2 h** para esa consulta y lanza un aviso crítico si hay trabajo en curso. |
| Quedar como único juez en frases ambiguas | Las reglas tienen veto: una negación o un futuro ("no hemos bajado aún", "voy bajando") **no** cuenta como "estoy abajo". Si no está claro, se pregunta con botones en vez de adivinar. |
| Aportar respuestas vacías que tapen las correctas | Una respuesta de la IA solo se acepta si añade algo útil (tarea, peligro, tiempo, semana). Sus "ok" o "ayuda" se descartan. |

### Cifras que respaldan esto (de `README.md` y `eval/EVAL.md`)

- **Falsos "estoy abajo": 0 en 1.000.000 de frases generadas.** Es el error más peligroso: la app dejaría de vigilar a alguien que sigue en la torre.
- Pruebas ciegas de testers independientes: 80,6 % y 84,7 % **antes** de ajustar, 99,4 % y 98,0 % **después**. Esas cifras "después" ya no son ciegas, y el propio documento lo dice. En la primera prueba ciega aparecieron 4 falsos "estoy abajo", y se arreglaron.
- Con la IA de 2B medida sola: 70 % de herramienta correcta y 1 falso "abajo". Con reglas primero y modelo de apoyo: 98,0 % (reglas solas 97,7 %) y 0 falsos "abajo".
- El README reconoce que la cifra honesta con frases humanas nuevas ronda el 85 %. Ese hueco es el trabajo de la IA, y `eval.html` lo mide.
- Conclusión del propio equipo: los modelos pequeños **no son fiables para decidir nada de seguridad**. Por eso solo actúan como apoyo detrás de reglas deterministas.

### Emergencias y alerta al 112

- **Existe** el mensaje «Llama al 112 ahora…» y un botón **«📞 Llamar al 112»** que abre el marcador del teléfono (`location.href = "tel:112"`, `app/index.html:540`). Además, una frase de emergencia («me he caído») envía un evento `emergency` a tierra con el texto del técnico (`app/agent.js:491-496`) y `ground.html:62` muestra un banner. *(Corregido: antes decía que no había `tel:`.)*
- **[NO EXISTE HOY] Aviso automático a los servicios de emergencia:** ni llamada automática al 112, ni SMS, ni integración con servicios de emergencia. Solo el botón que marca el técnico y el aviso a tierra.
- Lo que sí existe es **escalada a tierra**:
  1. Con un trabajo en curso, el motor vuelve a evaluar las condiciones y avisa por niveles: **info** (con antelación), **warn** ("empieza a bajar ya") y **crit** ("PARA Y BAJA YA").
  2. Si hay un aviso crítico y el técnico no responde "estoy abajo" en 15 minutos (ajustable), la app **escala** y avisa a la vista de control en tierra (`ground.html`).
  3. Un reporte de peligro del técnico, el "estoy abajo", el "entendido" y el inicio del trabajo también se envían a tierra.
- El enlace con tierra funciona hoy en un solo navegador (BroadcastChannel) o por `server.py` (`/api/event`). En `index.html` se describe como un **enlace SMS/datos simulado**. **[NO EXISTE HOY] No hay un canal real de SMS o radio.**
- La decisión final es humana: el README la presenta como apoyo a la decisión, y el reto exige que la autorización final sea de una persona.
- En el pitch: *"avisamos a tierra y damos un botón para llamar al 112; el aviso automático a emergencias es trabajo futuro"*.

---

## 3. Qué pasa si falla la IA o no hay conexión

| Situación | Qué ocurre (según el código) |
|---|---|
| **El modelo en el móvil no está descargado, o el móvil no tiene WebGPU** | La app funciona igual con las reglas de palabras clave. La IA es opcional. |
| **El modelo da error o una respuesta inválida** | Reintenta una vez. Si sigue fallando, usa las reglas. |
| **No hay cobertura** | El motor y las reglas funcionan sin red. Con la previsión ya cargada en el móvil (`pack.json`, o los 12 `packs/*.json` oficiales) y el modo sin conexión (`sw.js`), la app responde igual. El README dice que, tras una visita, funciona en modo avión. |
| **Falla la nube o tarda más de 6 s** | La petición se cancela y se siguen usando las reglas. La nube nunca es imprescindible. |
| **No hay cobertura y hay que avisar a tierra** | Los mensajes (reporte, "estoy abajo", alertas, escalada) van a una **cola local** y se envían al volver la señal. Tierra los ve marcados como **"delayed"**. La respuesta al técnico incluye "en cola — se enviará cuando haya cobertura". |
| **Falta previsión para esa hora** | El motor responde **SIN DATOS** y pide actualizar. No inventa un GO. |
| **El técnico dice algo que no se entiende** | Respuesta de ayuda, o pregunta con botones. Nunca una decisión adivinada. |

**Limitaciones que conviene decir con honestidad:**

- El aviso a tierra sin cobertura **no llega hasta que vuelve la señal**. La app avisa al técnico con la alerta local (banner, vibración, sonido, voz), pero la cola no sustituye un canal de emergencia real.
- La previsión es un paquete generado antes (`build_pack.py`). Sin cobertura no se actualiza, así que el motor trabaja con lo que ya tiene.
- La ruta a la nube envía el **texto de la frase** al servidor del equipo, que lo reenvía a Groq. Solo se activa con cobertura y con una clave configurada; si no hay clave, queda apagada. Conviene decir que la nube es opcional y que la app no la necesita.
- `verifyNumbers()` (comprobar que ningún número de un texto redactado por IA esté fuera de los datos del motor) existe en el código, pero **hoy no se usa en ningún flujo**: ninguna respuesta la necesita porque las respuestas son plantillas. El propio comentario del código dice que es para un uso futuro. **[NO EXISTE HOY] como protección activa.**

---

## 4. Tres frases cortas para el pitch (inglés)

1. **"The AI understands the technician; the engine makes the safety decision."**
2. **"Our model can never say 'I'm down', so it can never switch off the safety watch."**
3. **"No signal, no AI, no problem: the rules and the engine still answer."**

> Cuidado: no digas que la app «avisa al 112» ni a «emergency services». Eso es **[NO EXISTE HOY]**. Existe el botón «Llamar al 112» (lo pulsa la persona), el aviso escalonado y la escalada a tierra.

# Decisiones de seguridad y negocio del equipo (HackSTEM, Team 2)

Última actualización: 2 dic 2026, 19:36. Decide: Adrián. Estado: cerradas; solo queda la confirmación con mentores de la decisión 1.

Cómo leerlo: cada decisión tiene la regla en una frase, un ejemplo, el porqué y qué hacer si alguien pregunta. No hace falta haber leído ningún chat.

---

## Decisión 1 (la principal): si la tarea toca un tramo de 10 minutos, se evalúa el tramo entero

**Regla:** los datos del tiempo vienen en tramos de 10 minutos (06:00, 06:10, 06:20...). Si el plan empieza a las 06:05, ese inicio cae dentro del tramo 06:00 a 06:10. La app evalúa **todo ese tramo**, no solo desde el siguiente (06:10).

**Ejemplo** (números inventados, solo para ilustrar; el límite de viento real lo da el reto):

```
Hora del tramo:      06:00     06:10     06:20     06:30
Viento (m/s):         12        8         7         7
Límite de viento:     10        10        10        10
                      ^^^
Plan: empieza 06:05  [========= la tarea en marcha =========>

ANTES (se saltaba el tramo parcial):  mira 06:10 en adelante -> todo bajo el límite -> GO
AHORA (tramo entero):                 mira 06:00 en adelante -> 12 > 10            -> DELAY
```

A las 06:05 el viento real todavía puede ser alto: el dato de 06:00 es el último que tenemos de ese momento. Ignorarlo es asumir que el viento bajó justo al empezar.

**Por qué (decisión de Adrián, 2 dic 19:34):** en una app de seguridad es mejor un DELAY de más que un GO que no era seguro. Es más precavido, no pierde información y protege justo las tareas cercanas a los valores límite, aunque el dato venga de minutos pasados.

**Qué cambia en la práctica:** algunos planes que antes daban GO ahora dan DELAY (los de inicio no alineado con el paso de 10 min). Los 12 escenarios oficiales dan **exactamente lo mismo que antes** (60 evaluaciones en JS y 288 en Python, sin diferencias). Los motores Python y JS coinciden en 1.620 combinaciones de pruebas con inicios no alineados y duraciones con decimales. Además se cubren siempre todos los pasos del plan, redondeando hacia arriba.

**Frase para el pitch (inglés):**

> "If a task touches a 10-minute slot, we check the whole slot. When in doubt, we say DELAY, never a false GO."

**Pendiente:** confirmar con los mentores que el criterio es correcto (pregunta 15 del PDF de preguntas, prioridad baja). Si el reto dijera explícitamente que el tramo parcial se ignora, se volvería al criterio anterior. No lo sabemos, por eso se elige el lado seguro.

---

## Decisión 2: precaución extra si falta un dato (no es un punto del pitch)

**Contexto:** según el Q&A de los organizadores, en el reto no habrá datos que falten. Por eso esto **no es un punto fuerte ni de pitch**: es solo una precaución por si pasa.

**Regla:** si faltara un dato necesario, el motor no inventa un veredicto: devuelve **NO_DATA** (sin veredicto) con el dato que falta. La pantalla y el agente lo muestran en el idioma de la interfaz:

| Idioma | Texto que ve el usuario |
|---|---|
| Inglés | `no data: wind speed 06:20 UTC` |
| Español | `sin dato: viento 06:20 UTC` |

Nunca debe verse "worst null" ni un "0" en su lugar.

**Estado:** hecho. El agente CMD 5 ya cambió `app/agent.js`, `app/orders.js` y `app/index.html` (sin tocar el `reason` del motor), con tests, y los 12 escenarios oficiales no cambian. La vista de semana (`week()`) se queda como está: trata un dato que falta como "no seguro", que no es incorrecto.

## Decisiones ya tomadas antes (de la llamada del 28 nov)

- **Sin "CAUTION" (B3):** solo hay GO, DELAY y NO-GO. Los umbrales oficiales ya traen margen de seguridad; añadir un nivel intermedio o margen propio resta fuerza.
- **Dato que falta, sin veredicto (B4):** coherente con la decisión 2 (precaución extra).
- **Las reglas calculan, la IA explica:** el veredicto sale de reglas deterministas; el agente solo explica y responde "¿y si...?". Los organizadores aceptan este enfoque.

## Cambios técnicos relacionados

- `/api/pack` ahora escribe en `app/packs/<pack>.json` (antes `app/pack.json`). CMD 4 comprueba que nada dependiera del archivo antiguo.
- `official_results.json` no se ha tocado.

---

## Si el jurado pregunta

- **¿Por qué DELAY y no GO si el viento ya bajó?** Porque a la hora de inicio el último dato conocido era alto. Preferimos pecar de precavidos.
- **¿Y si falta un dato?** Según el Q&A no debería pasar. Si pasara, no inventamos nada: decimos qué falta y a qué hora.

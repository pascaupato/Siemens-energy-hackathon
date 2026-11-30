# Referencia de los ejemplos

Cuatro ejemplos del resultado del cálculo, para avanzar sin esperar. Nada de esto es oficial ni está acordado.

## Los 4 archivos

- `real_GO.json`, `real_DELAY.json` y `real_NO_GO.json`: **reales**. Salen del motor de la demo de Luis (función `assess` de `app/engine.js`), ejecutado sin cambios sobre su archivo de datos (`app/pack.json`) en una copia.
- `sintetico_SIN_VEREDICTO.json`: **sintético**, escrito a mano. **NO conectar directo: requiere soporte futuro.**

Datos comunes a los tres reales:

- Tarea: `blade_delamination` (reparación de pala), con la duración mínima de 3 horas.
- Se mira 24 horas hacia delante.
- El reloj del pack ("ahora") marca el 4 jun 2025 a las 06:00 UTC.
- Hora local del parque de prueba: UTC+2.

## GO

- Inicio: 4 jun 2025, 06:10 UTC (08:10 local).
- Qué dice: en las 3 horas pedidas se cumplen todos los límites. Se puede empezar como muy tarde a las 07:20 UTC, porque la franja buena termina a las 10:20 UTC.
- Ojo: trae los campos `caution` y `plan_margin`, que avisan de valores cerca del límite (aquí, ráfagas y humedad). Son de la demo; si se quedan está pendiente.

## DELAY

- Inicio: 4 jun 2025, 06:00 UTC (08:00 local).
- Qué dice: a las 06:00 la humedad vale 85 y el límite es "menos de 85". Diez minutos después ya cumple, así que se puede empezar a partir de las 06:10 UTC y como muy tarde a las 07:20 UTC.

## NO_GO

- Inicio: 5 jun 2025, 20:00 UTC (22:00 local).
- Qué dice: hay **riesgo real de rayos**. Dentro de las horas pedidas, la probabilidad de rayos llega al 30 % (el límite es 10 %) entre las 22:00 y las 23:00 UTC. En las 24 horas siguientes no hay ninguna franja de 3 horas que cumpla.
- No es un problema de datos: los datos están completos.

## Tres situaciones que no hay que confundir

- **NO_GO**: hay datos y dicen que hay riesgo. Ejemplo: `real_NO_GO.json`.
- **NO_DATA**: el pack se acaba antes de que termine la franja pedida. El motor de la demo ya lo devuelve. Aquí no hay archivo de ejemplo.
- **Sin veredicto**: falta un dato en medio de la franja pedida. Es una propuesta; el motor actual no lo devuelve. Ejemplo: `sintetico_SIN_VEREDICTO.json`.

## Campos

- **De la demo** (los tres reales), siempre: `task`, `plan_start`, `status`, `plan_end`, `required_h`, `horizon_h`, `windows` (franjas que cumplen) y `hazards_in_plan` (qué límite falla, cuándo y su peor valor).
- **Según el resultado**:
  - GO y DELAY: `window` y `latest_start`.
  - Solo DELAY: `earliest_start`.
  - Solo NO_GO: `window` vale `null`.
- **Pendientes de acordar**: `caution` y `plan_margin` (solo en GO) y `safest` (la franja más segura). Son de la demo y no se han acordado.
- **Propuestos**, solo en el sintético: `NO_VERDICT`, `reason` y `gaps`. Los nombres no están validados.

## Cómo reproducirlos

Pendiente. Los resultados reales se obtuvieron llamando a `assess` del motor de la demo con la tarea y las horas de arriba. Ese comando no forma parte de la entrega.

## Cómo los usaría la pantalla

Hoy la pantalla no lee estos archivos: calcula ella misma en el navegador con el motor. Para usarlos haría falta un adaptador (un cambio pequeño que, en modo prueba, cargue uno de estos ejemplos en vez de calcular). Es una propuesta y está sin hacer.

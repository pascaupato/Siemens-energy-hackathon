# El cálculo: cómo decide GO, DELAY o NO-GO

Parte B del equipo 2 (HackSTEM, 3 dic). Responsable: Aarón. Coordinación: Adrián (datos que entran en la regla) y Armando (casos de prueba).
Estado: **propuesta para revisar en el grupo**. No cambia el motor: solo añade pruebas, un script y este documento.

## 1. Qué es el motor

Es la regla fija que decide. Está escrita dos veces y las dos deben dar siempre lo mismo:

- `core/engine.py`: versión de referencia en Python. La usa `build_pack.py` y sirve para las pruebas.
- `app/engine.js`: copia en JavaScript. **Es la que usa la app del móvil**, sin conexión.

La IA no decide nunca: solo explica con palabras el resultado del motor.

## 2. Cómo decide, en 5 pasos (función `assess`)

1. **Recorta el periodo.** Toma la previsión desde la hora de inicio pedida hasta 24 h después (`horizon_h`), en bloques de 10 minutos. Si los datos no cubren ni la duración de la tarea, devuelve `NO_DATA`.
2. **Revisa bloque a bloque.** Un bloque es bueno solo si cumple **todas** las reglas de la tarea a la vez (las del CSV de umbrales, por ejemplo `humidity < 85`). Si falta un dato, el bloque cuenta como malo.
3. **Busca franjas.** Junta los bloques buenos seguidos. Un tramo es una franja válida (`windows`) si dura al menos lo que dura la tarea (3 h = 18 bloques). Una franja no se puede partir.
4. **Decide:**
   - **GO**: todos los bloques desde la hora pedida hasta el final de la tarea son buenos.
   - **DELAY**: eso no se cumple, pero más tarde, dentro del periodo, empieza una franja válida. Da `earliest_start` (lo antes posible) y `latest_start` (lo más tarde para acabar dentro de la franja).
   - **NO_GO**: no hay ninguna franja válida en el periodo. En pantalla se muestra "NO-GO".
5. **Explica:** `hazards_in_plan` dice qué regla falla durante la tarea pedida, entre qué horas, cuántos minutos y su peor valor.

Extras de la demo (no acordados por el equipo): `caution` (valores a menos del 10 % del límite), `plan_margin` y `safest` (la franja con más distancia a los límites).

## 3. Los tres ejemplos reales, comprobados con los datos

Tarea: reparación de pala (`blade_delamination`), 3 h. Reglas: viento < 10, ráfagas < 12, rayos < 10, lluvia ≤ 0, humedad < 85, temperatura > 5 y < 35, hielo ≤ 0. Horas en UTC (en el parque, +2 h).

| Caso | Inicio | Resultado | Por qué (valores del pack) |
|---|---|---|---|
| GO | 4 jun 06:10 | GO | De 06:10 a 10:20 todo cumple. A las 10:20 las ráfagas valen 12 y "< 12" ya no se cumple: la franja termina ahí, y la hora límite es 10:20 − 3 h = **07:20**. |
| DELAY | 4 jun 06:00 | DELAY | A las 06:00 la humedad vale **85** y la regla pide "< 85". A las 06:10 ya cumple: empezar entre **06:10 y 07:20**. |
| NO_GO | 5 jun 20:00 | NO_GO | A las 22:00 los rayos llegan a 10 y suben hasta 70 a las 23:00. Por la noche y la mañana del 6 fallan la humedad (hasta 96), las ráfagas (hasta 15,8) y la lluvia. Por la tarde hay huecos buenos, pero de menos de 2 h. No hay 3 h seguidas en las 24 h. |

Se reproducen con `python3 tests/reproduce_examples.py`: los dos motores dan **exactamente** los archivos de `ejemplos/`.

## 4. Cómo comprobar que decide bien

```bash
python3 tests/test_parity.py          # de Luis: Python = JS en 408 planes reales + vista semanal
python3 tests/test_engine_cases.py    # nuevo: 20 casos límite, comprobados a mano, en los dos motores
python3 tests/reproduce_examples.py   # nuevo: regenera los 3 ejemplos y avisa si algo cambia
```

`test_engine_cases.py` usa previsiones pequeñas inventadas (de 06:00 a 14:00) en las que se sabe de antemano la respuesta. Cada caso lleva el resultado esperado y su porqué. Hay dos grupos:

- **Reglas (R01–R14).** Lo que dicen las bases. Si alguno falla, el motor está mal.
  - Valor justo en el límite con "<" o ">": falla (R02, R03).
  - Valor justo en el límite con "≤": cumple (R04).
  - Un fallo en el último bloque basta para decir que no (R05).
  - Una franja exacta da GO con hora límite igual al inicio (R06).
  - Diez minutos de menos dan NO-GO (R07); dos trozos que solo suman juntos no valen (R08).
  - Varias reglas fallando a la vez, en orden y con su peor valor (R09); mínimo y máximo de la misma variable (R10).
  - DELAY a horas vista (R11); `NO_DATA` (R12).
  - El periodo de 24 h corta franjas (R13 y R14).
- **Pendientes (P01–P06).** El comportamiento **actual** en puntos que el equipo no ha decidido. La prueba lo fija para que nadie lo cambie sin querer. Si el equipo decide otra cosa, se cambia el valor esperado en el mismo cambio.

## 5. Lo que he encontrado

### Un fallo real: con un dato vacío, Python no da el motivo (casos P01 y P06)
Cuando falta un dato, los dos motores deciden lo mismo (lo tratan como inseguro). Pero:
- `app/engine.js` dice el motivo: "wind_speed < 10, de 06:20 a 06:30, peor valor: sin dato".
- `core/engine.py` no da **ningún motivo** (`hazards_in_plan` vacío). Si hay un fallo al lado, da otra hora de inicio y otros minutos.

**Por qué no se veía:** el pack de prueba no tiene ningún dato vacío, así que `test_parity.py` nunca pasó por este caso.
**Impacto:** la app del móvil usa el JS, así que la demo funciona bien. Pero la referencia en Python ya no es igual a la app.
**Arreglo propuesto (no aplicado):** `propuestas/fix_missing_data_hazards.patch`, 2 líneas en `core/engine.py`. Con el arreglo, la paridad de Luis sigue bien, los 20 casos pasan y los 3 ejemplos no cambian. Para aplicarlo cuando el equipo lo apruebe: `git apply propuestas/fix_missing_data_hazards.patch`. Después hay que quitar `known_diff` de P01 y P06; la prueba avisa con "FIXED".

### Decisiones pendientes que afectan al resultado (para el grupo)
1. **Datos que faltan (P01).** Hoy se tratan como inseguros (DELAY o NO-GO). Está propuesto un "sin veredicto" (`ejemplos/sintetico_SIN_VEREDICTO.json`). Hay que decidirlo antes de tocar el motor.
2. **Inicio entre dos bloques (P02).** Si se empieza a las 06:05, el motor salta al bloque de las 06:10 y **no mira el de las 06:00**. Con humedad 85 a las 06:00, el inicio a las 06:05 da GO. ¿Un valor de las 06:00 vale para el instante o para todo el tramo hasta las 06:10? Hay que preguntarlo a la organización. La opción segura sería mirar también el bloque ya empezado.
3. **Valor justo en el límite.** "< 85" con 85 falla. Los ejemplos DELAY y GO dependen de eso. Hay que confirmarlo con el CSV oficial el día 3 (si pone "<" o "≤").
4. **Aviso "caution" (P03).** Funciona, pero no está acordado.
5. **Plan más largo que el mínimo (P04).** Si el técnico pide 2 h y la tarea mínima es 1 h, el DELAY propone una hora calculada con la duración mínima, en la que 2 h no caben. Además, nunca ofrece la propia hora pedida. Propuesta: calcular el DELAY con la duración pedida.
6. **Datos más cortos que el periodo (P05).** Si el pack acaba antes de 24 h, el motor evalúa lo que hay y sigue diciendo `horizon_h: 24`. Propuesta: devolver el periodo real o avisar.
7. **La humedad es provisional** (según la guía). El ejemplo DELAY depende justo de ella. Coordinar con Adrián.

Aclaración: el nombre `NO_GO` del motor no es un problema, porque `app/agent.js` ya lo convierte en "NO-GO" en pantalla.

## 6. El día 3, con los datos y umbrales oficiales

1. Poner el CSV oficial en `config/thresholds.csv` y reconstruir el pack (README, "On 3 December").
2. Ejecutar las tres comprobaciones del punto 4.
3. Si cambian los ejemplos: `python3 tests/reproduce_examples.py --write` y revisar que GO, DELAY y NO-GO siguen saliendo con una hora de inicio razonable. Si no, buscar tres nuevas horas de ejemplo y avisar a quien lleve la pantalla y la IA.
4. Mirar si el CSV oficial usa "<" o "≤" en cada regla (punto 5.3).

## 7. Declaración

Archivos nuevos de esta parte: `tests/test_engine_cases.py`, `tests/engine_cases_run.js`, `tests/reproduce_examples.py`, `propuestas/fix_missing_data_hazards.patch` y este documento. Preparados antes del evento, con ayuda de un asistente de IA. Se declara si la organización lo pide (bases, uso de trabajo previo y de IA). El motor es de Luis y no se ha modificado.

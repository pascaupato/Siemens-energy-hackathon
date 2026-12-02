# Plan: cliente-servidor (rama `alberto/cliente-servidor`)

**Objetivo:** el servidor tiene la lógica (engine), el checker de datos y la IA. El móvil es un cliente por rol (técnico / manager) que pide datos y habla con la IA por una API interna cuando hay conexión.
**Regla que no cambia:** sin conexión el móvil sigue decidiendo con `engine.js` y el último pack en caché (offline puntúa en UX y es parte de la demo). Online manda el servidor; offline, la copia local, marcada "cálculo local".

## API interna v1 (JSON, cabecera `X-FSA-Key`, el rol lo pone el servidor)

| Endpoint | Quién | Hace |
|---|---|---|
| `GET /api/me` | todos | ya existe |
| `GET /api/catalog` | todos | sitios, tareas y escenarios visibles para su rol |
| `GET /api/forecast?site=&from=&to=` | todos | pack validado por el checker, en caché por sitio (sustituye a `/api/pack`) |
| `POST /api/assess {site,task,start,hours}` | todos | `core/engine.py assess()` → GO / DELAY / NO-GO + ventana + motivo |
| `GET /api/week?site=&tasks=` | manager | `week()` 5 días |
| `POST /api/plan {orders_csv}` | manager | órdenes de trabajo + reparto de cuadrilla |
| `POST /api/chat {text,lang,card}` | todos | IA → una tool call validada → engine → respuesta con plantilla |
| `GET /api/health` | todos | estado del checker y edad del pack |
| `POST /api/event`, `GET /api/events` | ya existen | vigilancia y escalado a tierra |

## Trabajos

| # | Trabajo | Depende de | Estimación | Quién |
|---|---|---|---|---|
| 1 | Contrato de la API (esta tabla con ejemplos de petición/respuesta) | nada | 1 h | Alberto |
| 2 | Reorganizar `server.py` en rutas + servicios; `/api/catalog`, `/api/forecast` (caché), `/api/assess`, `/api/week` llamando a `core/engine.py` | 1 | 2–3 h | Luis o Adrián |
| 3 | `core/checker.py`: cobertura del periodo, huecos/NaN, rangos (lpi 0–100 en pasos de 10, tp ≥ 0, unidades), edad del pack; `/api/health` | 1 | 1–2 h | Adrián |
| 4 | Roles en cada endpoint (403 al técnico en `week`/`plan`/eventos de manager) | 2 | 0,5 h | quien haga 2 |
| 5 | Cliente: `app/api.js` (online → servidor; offline o error → `engine.js` local con el pack en caché y etiqueta "cálculo local") y cambiar Check/Week a usarlo | 1 | 2 h | Luis / Alberto |
| 6 | IA en servidor `/api/chat`: Groq → `validIntent` portado a Python → engine → plantillas EN/ES/DE. **Versión barata:** el servidor solo devuelve la tool call y el móvil sigue montando la respuesta | 2 | 3–4 h (barata: 1 h) | Luis |
| 7 | Plan de órdenes y cuadrilla en Python (`orders.js` → `core/orders.py`) + `/api/plan`, con test de paridad | 2 | 2 h | Aarón |
| 8 | Tests: `tests/test_api.py` (cada endpoint, roles, 403, checker), fallback offline en `smoke_app.py`; paridad Python = JS se mantiene | 2–5 | 1–2 h | Adrián |
| 9 | Docs: ARCHITECTURE, README, diagrama y guion de demo | todo | 1 h | Alberto / Aarón |
| 10 | Pitch: coste (un servidor por parque, una llamada a la API por sitio, IA en servidor) | 1 | 1 h | Armando |

**Total:** ~15–18 h-persona en versión completa, ~8 h en versión mínima (1–5, 8, 9 y la IA barata).

## Riesgos
- **Congelación a las 22:00 de hoy.** Luis (en China) duerme hacia las 18:00 hora de España, y 2, 5 y 6 son su código.
- La demo en modo avión tiene que seguir funcionando: no se borra `engine.js` del móvil.
- Si no está verde a las 21:30, la rama no entra en master y se presenta como "siguiente paso" en el pitch (sección Deployment).

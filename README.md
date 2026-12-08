# Moneygame

Analizador de instrumentos (acciones, ETFs, índices, cripto, divisas y materias primas) que detecta **banderas chartistas** (bull/bear flag) en velas de 15m y diarias, cruza el resultado con noticias recientes y genera una **predicción determinista** de la próxima bandera. Incluye búsqueda de instrumentos, watchlist dinámica, balance de la cuenta de Capital.com, **actualización en tiempo real** del instrumento seleccionado, API REST (pensada para agentes) y una interfaz React.

## Qué hace

1. Descarga velas (15m + diarias) de los instrumentos de tu watchlist.
2. Detecta banderas: polo → consolidación → ruptura, con calidad, objetivo y stop.
3. Consulta noticias y calcula un sentimiento léxico simple.
4. Predice la siguiente bandera combinando: bandera en formación, secuencia/momentum, sentimiento y acuerdo con la tendencia diaria.
5. Muestra balance, disponible y P/L de la cuenta de Capital.com.
6. Expone todo por REST y lo visualiza en un dashboard (buscador, watchlist, chart con marcadores, banderas, noticias y predicción).
7. Mantiene el gráfico, las banderas y la probabilidad del instrumento seleccionado al día mediante WebSocket (con fallback REST).
8. Motor de trading opcional (`backend/app/trading/`): opera banderas detectadas en modo paper o demo Capital.com, con aprendizaje determinista por resolución (regresión logística sobre calidad, ratio ganancia/riesgo, sentimiento, etc.).

La predicción es **determinista** (misma entrada → misma salida). No usa LLM en el núcleo.

## Arquitectura

```
backend/                         frontend/
├── app/                         ├── src/
│   ├── main.py   FastAPI        │   ├── App.tsx
│   ├── api.py    REST + WS      │   ├── api.ts
│   ├── services.py  orquestación│   ├── types.ts
│   ├── scheduler.py auto-refresh│   ├── hooks/
│   ├── live.py   motor en vivo  │   │   └── useLiveDetail.ts
│   ├── db.py     SQLite models  │   └── components/
│   ├── schemas.py               │       ├── AccountBar.tsx
│   ├── config.py                │       ├── SearchBox.tsx
│   ├── analysis/                │       ├── InstrumentList.tsx
│   │   ├── flags.py             │       ├── InstrumentDetail.tsx
│   │   ├── predictor.py         │       ├── CandleChart.tsx
│   │   └── indicators.py        │       ├── FlagBadge.tsx
│   ├── capital/                 │       ├── PredictionCard.tsx
│   │   ├── client.py            │       ├── NewsList.tsx
│   │   └── stream.py  WS        │       ├── TradingPanel.tsx
│   ├── trading/                 │       ├── ResolutionPanel.tsx
│   │   ├── engine.py  motor      │       └── ResolutionSwitcher.tsx
│   │   ├── learner.py  RL        │   └── vite.config.ts (proxy /api + WS → :8000)
│   │   ├── runtime_config.py    │
│   │   └── api.py  WS REST       │
│   ├── news/provider.py
├── tests/
└── data/moneygame.db  (se crea al arrancar)
```

Flujo: `POST /api/instruments` (o el scheduler sobre la watchlist) → cliente Capital (o mock) + proveedor de noticias → detector de banderas → predictor → SQLite. El frontend consume `GET /api/account`, `GET /api/markets/search`, `GET /api/instruments` y `GET /api/instruments/{epic}`; para el instrumento abierto mantiene `WS /api/live` (con fallback a REST).

## Requisitos

- Python 3.12 (gestionado con [uv](https://docs.astral.sh/uv/))
- Node.js + npm

## Puesta en marcha

```bash
cp backend/.env.example backend/.env   # opcional: sin .env arranca en modo mock
./scripts/setup.sh                     # crea backend/.venv, instala deps Python y npm
./scripts/dev.sh                       # backend :8000 + frontend :5173
```

La base de datos empieza **vacía**: abre el dashboard y usa el buscador para agregar tus primeros instrumentos (ej. `AAPL`, `GOLD`, `BTCUSD`). Con `DATA_SOURCE=capital` el header muestra el balance real de la cuenta demo.

`dev.sh` corre en primer plano; deténlo con `Ctrl+C`. Para empezar de cero: `rm backend/data/moneygame.db`.

- Dashboard: http://localhost:5173
- API docs: http://localhost:8000/docs

Manual:

```bash
export PATH="$HOME/.local/bin:$PATH"
cd backend && .venv/bin/python -m uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
```

Por defecto usa datos **mock** deterministas; no necesitas credenciales. La watchlist ya no se siembra automáticamente: se gestiona desde el buscador o con `POST /api/instruments`. Con una watchlist vacía, el refresco inicial y el scheduler no hacen llamadas a la API.

## API

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/health` | Estado, fuente de datos, proveedor de noticias y `watchlist_count` |
| GET | `/api/account` | Balance, disponible, P/L y moneda de la cuenta de Capital.com |
| GET | `/api/markets/search?q=apple&limit=10` | Busca instrumentos por nombre/símbolo/epic |
| GET | `/api/instruments?lookback=5` | Watchlist con últimas N banderas + predicción (orientado a agentes) |
| POST | `/api/instruments` | Agrega un instrumento a la watchlist (`{"epic":"AAPL"}`) y lo analiza |
| DELETE | `/api/instruments/{epic}` | Quita un instrumento de la watchlist |
| GET | `/api/instruments/{epic}?lookback=8` | Detalle: velas 15m/diarias, banderas, noticias, predicción |
| GET | `/api/live/status` | Estado del motor en vivo (fuente, conexión, instrumentos enfocados) |
| WS | `/api/live` | Suscripción al instrumento abierto (`subscribe`/`unsubscribe`/`ping`) |
| POST | `/api/refresh?epic=AAPL` | Re-descarga datos y recalcula banderas + predicciones (sin `epic`: toda la watchlist) |

### Trading (bot de banderas)

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/trading/status` | Estado del motor live (modo, paused, P/L, learner por resolución) |
| GET | `/api/trading/trades` | Lista operaciones abiertas/cerradas con filtros de estado y resolución |
| GET | `/api/trading/decisions` | Últimas decisiones del motor (apertura/cierre/omitida) |
| POST | `/api/trading/run` | Ejecuta un ciclo de trading manualmente |
| POST | `/api/trading/pause` | Pausa nuevas entradas |
| POST | `/api/trading/resume` | Reanuda nuevas entradas |
| POST | `/api/trading/trades/{id}/close` | Cierra una operación abierta manualmente |
| GET | `/api/trading/resolutions` | Configuración de resoluciones del bot y estadísticas por resolución |
| PUT | `/api/trading/resolutions` | Cambia resolución principal y resoluciones de trading del bot |

Ejemplo para un agente:

```bash
curl -s localhost:8000/api/instruments | jq '.[] | {symbol, last_price, flags: [.flags[] | {direction,status,quality}], prediction}'
```

## Configuración

Copia `backend/.env.example` a `backend/.env`:

| Variable | Default | Descripción |
| --- | --- | --- |
| `DATA_SOURCE` | `mock` | `mock` (sintético) o `capital` (Capital.com demo) |
| `CAPITAL_BASE_URL` | demo | Endpoint de Capital.com |
| `CAPITAL_API_KEY` | — | API key del dashboard de Capital.com |
| `CAPITAL_IDENTIFIER` | — | Email/login de la cuenta (obligatorio) |
| `CAPITAL_API_KEY_PASSWORD` | — | Contraseña de la API key (obligatorio) |
| `CAPITAL_TIMEOUT_SECONDS` | 30 | Timeout HTTP contra Capital.com |
| `CAPITAL_STREAMING_URL` | vacío | Override del endpoint WebSocket de Capital.com |
| `SEARCH_LIMIT` | 10 | Resultados por defecto del buscador (máx. 25) |
| `MAX_WATCHLIST` | 25 | Máximo de instrumentos en la watchlist |
| `UNIVERSE` | vacío | Legacy; la watchlist se gestiona desde el buscador/API |
| `NEWS_PROVIDER` | `mock` | `mock` o `rss` (Google News, con fallback a mock) |
| `FLAGS_RESOLUTION` / `DAILY_RESOLUTION` | `MINUTE_15` / `DAY` | Temporalidades |
| `CANDLES_15M` / `CANDLES_DAILY` | 260 / 160 | Velas a descargar |
| `FLAGS_LOOKBACK` | 5 | Banderas por defecto en el resumen |
| `FLAGS_CANDLE_COUNT_15M` | 260 | Velas de 15 min consideradas para la detección de banderas |
| `FLAGS_CANDLE_COUNT_DAILY` | 160 | Velas diarias consideradas para la detección de banderas |
| `FLAGS_GRAACE_MINUTES` | 60 | Minutos sin ruptura antes de considerar una bandera expirada |
| `AUTO_REFRESH` | `true` | Activa el refresco en segundo plano |
| `REFRESH_INTERVAL_SECONDS` | 300 | Intervalo mínimo entre refrescos (mín. 30s) |
| `STARTUP_REFRESH` | `true` | Refresca al arrancar aunque haya datos |
| `LIVE_ENABLED` | `true` | Activa el motor en tiempo real |
| `LIVE_SOURCE` | `auto` | `auto` (WS + fallback), `stream` (solo WS) o `poll` (solo REST) |
| `LIVE_PRICE_TYPE` | `bid` | Precio usado para las velas live |
| `LIVE_PUSH_SECONDS` | 0.5 | Frecuencia de envío a clientes WebSocket |
| `LIVE_ANALYSIS_SECONDS` | 1 | Recalculo mínimo de banderas/predicción |
| `LIVE_PERSIST_SECONDS` | 15 | Persistencia periódica en SQLite (además del cierre de vela) |
| `LIVE_RECONCILE_SECONDS` | 30 | Reconciliación REST de velas recientes |
| `LIVE_HEARTBEAT_SECONDS` | 240 | Ping/renovación de sesión del stream |
| `LIVE_RECONNECT_MAX_SECONDS` | 60 | Backoff máximo de reconexión |
| `LIVE_FOCUS_GRACE_SECONDS` | 30 | Gracia antes de desuscribir un instrumento |
| `LIVE_POLL_SECONDS` | 5 | Polling REST cuando el stream no está disponible |
| `CORS_ORIGINS` | localhost:5173 | Orígenes permitidos |

Capital.com exige **las tres** credenciales (`CAPITAL_API_KEY`, `CAPITAL_IDENTIFIER` y `CAPITAL_API_KEY_PASSWORD`). Si falta alguna, el backend no cae a mock: registra el error y `/api/refresh` responde `502`.

### Refresco automático

Con `AUTO_REFRESH=true`, la app lanza una tarea en segundo plano (`backend/app/scheduler.py`) que cada `REFRESH_INTERVAL_SECONDS` vuelve a descargar velas/noticias de la watchlist, detecta banderas y recalcula la predicción. Los refrescos están serializados con un lock, así que el botón «Actualizar», el alta de instrumentos y el scheduler nunca se pisan. Si la watchlist está vacía, el ciclo es un no-op. El estado del último refresco se expone en `GET /api/health` (`refresh.last_started_at`, `refresh.last_finished_at`, `refresh.last_error`, `refresh.last_counts`).

Al cambiar `DATA_SOURCE` (por ejemplo de `mock` a `capital`), la app limpia los datos antiguos para no mezclar datos sintéticos con reales (`reset_for_data_source` en `backend/app/db.py`).

### Tiempo real

Con `LIVE_ENABLED=true`, `backend/app/live.py` mantiene en memoria solo el instrumento abierto en el dashboard:

- Capital.com WebSocket (`backend/app/capital/stream.py`) para quotes y velas; si falla, `LIVE_SOURCE=auto` activa polling REST cada `LIVE_POLL_SECONDS`.
- Las quotes actualizan la vela de 15m en curso (close/high/low), así el gráfico se mueve intra-vela.
- Banderas y predicción se recalculan como máximo cada `LIVE_ANALYSIS_SECONDS`.
- Se persiste en SQLite cada `LIVE_PERSIST_SECONDS` y al cerrar vela, no en cada tick.
- `WS /api/live` acepta `{"type":"subscribe","epic":"BTCUSD"}`, `{"type":"unsubscribe","epic":"BTCUSD"}` y `{"type":"ping"}`; el servidor envía `snapshot`, `update`, `status` y `pong`.

Capital.com usa el endpoint de streaming de producción también para la cuenta demo; si tu entorno necesita otro host, define `CAPITAL_STREAMING_URL` (por defecto `wss://api-streaming-capital.backend-capital.com/connect`). El frontend reconecta solo y usa `GET /api/instruments/{epic}` como respaldo.

## Detección de banderas

En `backend/app/analysis/flags.py`:

- **Polo**: movimiento direccional fuerte (≥ 2.5× ATR) en una ventana corta.
- **Bandera**: consolidación posterior con retroceso < 50% del polo y rango comprimido.
- **Ruptura**: cierre que supera el extremo de la bandera → bandera `completed` con `target = breakout ± pole_height` y `stop` en el lado opuesto. Si no rompe, queda `forming`.
- **Calidad** (0..1): pondera tamaño del polo, compresión de la bandera y retroceso.

## Predicción determinista

En `backend/app/analysis/predictor.py`:

- Parte de la bandera en formación (o la última) como sesgo base.
- Ajusta por secuencia de las últimas banderas (momentum).
- Ajusta por sentimiento de noticias.
- Ajusta por acuerdo con la tendencia diaria.
- Devuelve `direction`, `probability`, `rationale` y `components` (trazabilidad de cada factor).

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q
```

Cubren el detector (serie sintética conocida + generador mock), el predictor (determinismo y coherencia de dirección), el cliente Capital/mock (parseo de mercados, cuentas y búsqueda) y el motor live (merge de velas/quotes, IDs estables y parseo de frames WebSocket).

## Notas y siguientes pasos

- `DATA_SOURCE=capital` usa la API demo de Capital.com (auth CST/X-SECURITY-TOKEN, refresh y reintentos); revisa las credenciales en `.env`.
- El stream de Capital.com comparte sesión con REST; si aparece `429`, el motor sigue con polling y reintenta la conexión con backoff.
- `reference/` contiene clones de repos externos usados solo para estudio (no se versionan).
- Próximas fases previstas: adaptador MCP sobre la API REST, noticias con `browser-use` local y una capa LLM opcional para interpretar noticias, manteniendo el núcleo determinista.

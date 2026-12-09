# Sincronización del Razonamiento: Dashboard vs Motor de Trading

## 1. El problema actual

- **Dashboard**: muestra `prediction: bear 0.65` para AAPL con razón *"Secuencia reciente con momentum -1.00; tendencia diaria en contra -> próxima bandera bear"*.
- **Bot**: omite la operación con mensaje *"ruptura demasiado antigua (131.0 velas; máx 3)"* — la última bandera completada sin ruptura en la DB tiene >130 velas y excede el límite `signal_max_age_bars = 3`.

Resultado: el usuario ve "65% de probabilidad" y espera que el bot opere, pero el bot dice "no hay señal operable". Esto parece irrazonable porque ambos sistemas son correctos para sus preguntas distintas, pero el usuario ve una desconexión.

## 2. Por qué falla el razonamiento (hasta ahora)

| | Predictor (dashboard) | Bot (trading engine) |
|---|---|---|
| **Pregunta** | ¿Hacia qué dirección tenderá la **próxima bandera** que forme? | ¿Hay una **señal operable** (ruptura reciente + calidad + RR) para operar ahora? |
| **Datos** | Últimas banderas detectadas (sequence/momentum/sentimiento) | Flags en DB con `breakout_ts`, `quality`, `age_bars`, `rr` |
| **Umbrales** | Ninguno (determinista pura) | `age_bars ≤ 3`, `quality ≥ 0.5`, `rr ≥ 1.2`, `expected_r ≥ 0.05` |
| **Acción** | Mostrar dirección + probabilidad | Abrir solo si se cumplen todos los umbrales |

**Ninguno falla**: contestan preguntas distintas. El predictor dice "la próxima bandera probablemente será bear". El bot dice "no hay ruptura reciente y calificada para operar ahora".

## 3. Propuesta: Unificar el razonamiento en un solo flujo

Basado en las respuestas del usuario:

- **Mostrar ambas probabilidades separadas** en el dashboard (no una sola cifra).
- **"Siguiente bandera"** = patrón completo (polo + consolidación + ruptura), sin fecha fija. Depende de la formación del mercado, no de un reloj.
- **El porcentaje** representa P(dirección de la próxima bandera), no P(ganar dinero si operamos).
- **Añadir `skip_reason` / `operable`** que el bot comparte con el dashboard para que el usuario vea por qué se omite.

### Flujo unificado propuesto

1. **Dashboard**: muestra `prediction.direction` + `prediction.probability` (P proxima bandera) + **nuevo campo** `operable: bool` + `skip_reason: string | null`.
2. **Motor de trading**: antes de omitir, calcula y comparte el motivo:
   - `age_bars > 3` → `"ruptura demasiado antigua"`.
   - `quality < 0.5` → `"calidad baja"`.
   - `rr < 1.2` → `"ganancia/riesgo insuficiente"`.
   - Si el flag tiene ruptura válida pero `expected_r < 0.05`, el motor podría opcionalmente mostrar `"baixa ventaja esperada"`.
3. **Integración opcional**: el campo `prediction` ya llega al `build_features` del learner. Si el motor usa la predicción del predictor como característica (en lugar de ignorarla), el `expected_r` ya incluye la opinión del sistema, y la decisión de operar o no ya es consistente.

### Campos nuevos sugeridos

| Campo | Tipo | Origen | Significado |
|---|---|---|---|
| `prediction.operable` | bool | Motor trading | ¿La señal es operable bajo umbrales actuales? |
| `prediction.skip_reason` | str | Motor trading | Si `!operable`, la razón principal. |
| `prediction.probability` | float | Predictor | P(dirección próxima bandera), tal como hoy. |
| `prediction.components.momentum` | float | Predictor | Ya viene (ej. -1.0). |

### Decisiones por defecto (sin cambiar comportamiento actual)

- Dashboard sigue mostrando `prediction.probability` = 0.65 (P proxima bandera bear).
- Bot sigue operando solo con flags `status=completed AND breakout_ts IS NOT NULL AND age_bars ≤ 3 AND quality ≥ 0.5 AND rr ≥ 1.2`.
- Si el bot omite, agrega `skip_reason` al objeto prediction que se devuelve vía API, y el dashboard lo muestra como un subtítulo gris pequeño: *"omite: ruptura antigua"*.

### Alternativa más agresiva (cambiar lógica de bot)

Si se quiere que el bot opere más cerca de la predicción:

1. Reducir `signal_max_age_bars` de 3 a 1 (solo rupturas de la vela actual).
2. Opcionalmente, permitir que el motor considere flags `status=completed` sin `breakout_ts` si la predicción tiene `probability ≥ 0.7`, marcando `operable: true` pero con advertencia `"solo predicción, sin ruptura confirmada"`.
3. El learner ya incluye `pred_agree` y `pred_conf`; si `probability` alta y `pred_agree = +1`, el `expected_r` sube y el bot operaría antes.

## 4. Próximos pasos en el código

1. **API**: modificar `_summary_fields` (services.py) y `InstrumentSummary` (schemas.py) para incluir `operable: bool` y `skip_reason: str | None` en el objeto prediction.
2. **Engine**: en `_collect_candidates`, después de los filtros habituales, si la señal fue omitida, intentar calcular un `skip_reason` y adjuntarlo al último prediction que se devuelve al dashboard (o crear un campo nuevo en Flag/Prediction DB).
3. **Dashboard**: en `InstrumentList.tsx`, renderizar `skip_reason` como subtexto si existe.
4. **Tests**: asegurar que `list_instrument_summaries` devuelva los nuevos campos sin romper modelos Pydantic.

## 5. Resumen para el usuario

- El sistema **no está roto**: predice dirección (65% bear) y el bot opera rupturas recientes (requiere `breakout_ts` reciente, calidad ≥ 0.5, RR ≥ 1.2).
- La propuesta muestra **ambas informaciones** y el **por qué se omite**, eliminando la sensación de "absurdo".
- El porcentaje **sigue siendo** P(proxima bandera bear), no P(ganar trade). Si el usuario quiere P(ganar), debe verse un campo separado o ellearner ya lo calcula.

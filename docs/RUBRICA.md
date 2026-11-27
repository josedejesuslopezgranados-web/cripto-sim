# Autoevaluación frente a la rúbrica «Proyecto de App de Trading con IA»

Nivel 4 = factor 1.00, 3 = 0.75, 2 = 0.50, 1 = 0.25. Cada fila dice dónde está la evidencia. Donde no llegamos al
nivel 4 lo decimos y explicamos por qué.

## 1 · App: FrontEnd y BackEnd (20 pts) → 20.0

| Indicador | Nivel | Evidencia |
|---|:-:|---|
| Arquitectura | 4 | FrontEnd React, BackEnd/gateway FastAPI y broker (Paper / Binance Testnet) separados; diagrama con flujos REST y WebSocket en `docs/ARQUITECTURA.md` |
| FrontEnd | 4 | Datos en vivo, gráfico de velas con SMA20/50, Bollinger, VWAP, volumen y RSI (`Decision.tsx`), estados de carga (esqueleto) y error en cada vista, diseño responsive (barra lateral que se pliega) |
| BackEnd / API | 4 | Tabla de rutas en README §8; validación de símbolos, montos y confirmaciones; errores con mensaje; reintentos 1-2-4 s |
| Tiempo real | 4 | `/ws/agente` con reconexión exponencial (1 → 30 s) y sondeo REST de respaldo cada 10 s; el encabezado muestra el modo |
| Seguridad | 4 | Claves solo en `data/` (fuera de git) y nunca en el navegador; `.env.example`; solo `testnet.binance.vision`, bloqueo del real probado (`test_real_endpoint_is_rejected`) |
| Persistencia y trazabilidad | 4 | Bitácora con hash SHA-256 encadenado (`agent_audit`), verificación de integridad (`/api/agente/auditoria`) y exportación CSV; prueba de detección de alteraciones |
| Calidad y entrega | 4 | Arranque en 1 comando (`iniciar.bat` / `iniciar.sh`), funciona sin claves (Paper + datos públicos), CI de GitHub (`.github/workflows/ci.yml`: pytest, `tsc` estricto + build, revisión de secretos), 112 pruebas |

## 2 · Consideraciones financieras (25 pts) → 25.0

| Indicador | Nivel | Evidencia |
|---|:-:|---|
| Velas y datos | 4 | OHLCV diario, solo velas cerradas (la del día se descarta), UTC, huecos detectados y no rellenados (`data.py`, `audit_daily`) |
| Análisis técnico | 4 | RSI de Wilder, MACD, Bollinger, VWAP y ATR en `ta.py`, probados contra la tabla publicada de StockCharts y contra pandas (`tests/test_ta.py`); el porqué de cada uno en el encabezado del módulo |
| Métricas de desempeño | 4 | Win rate con IC de Wilson, expectativa (USDT, % y R), profit factor, drawdown, Sharpe, RR neto (`metrics.py`, `docs/ESTRATEGIA.md` §7) |
| Costos | 4 | Comisión taker 0.10 %, medio spread y deslizamiento por lado en cada cálculo; acierto de equilibrio publicado en cada plan. Se usa taker porque las órdenes son a mercado (justificado en ESTRATEGIA §2) |
| Stop Loss y Take Profit | 4 | Definidos antes de entrar con ATR de Wilder; RR neto ≥ 1 exigido; SL/TP elegidos solo con VA |
| Tamaño (Kelly) | 4 | ½ Kelly sobre la cota inferior de Wilson, mínimo de 30 operaciones antes de usarlo, topes por orden (`strategy.risk_fraction`) |
| Gestión de riesgo | 4 | Pérdida diaria, drawdown con kill switch, posiciones máximas, racha de pérdidas, rearmado manual con «REARMAR» |

## 3 · Aprendizaje (ML / DL) y predicciones (20 pts) → 18.6

| Indicador | Nivel | Evidencia |
|---|:-:|---|
| Problema y objetivo | 4 | P(subida mañana) usada directamente por la regla de entrada (`docs/MODELO.md` §1) |
| Datos y features | 4 | Solo pasado, escala dentro de cada pliegue, fuente y periodo documentados; prueba «sin futuro» |
| Validación | 4 | Walk-forward de 4 pliegues con embargo de 5 días; prueba final de 249 días nunca vista |
| Comparación con línea base | **3** | Se compara contra comprar y mantener, azar (500 carteras) y cruce SMA20/50. Gana a comprar y mantener (15/15) y en promedio a las tres, pero frente al azar el p-valor es 0.19: **la diferencia no es significativa al 5 %**. No ajustamos nada con la prueba para forzarlo |
| Modelos (ML y DL) | 4 | Logística, HistGradientBoosting y LSTM comparados por Brier y tiempo; elección justificada (MODELO §4) |
| Calibración y probabilidad | **3** | Curva predicho vs real, Brier y umbral elegido desde la curva. Las probabilidades quedan cerca de la frecuencia base pero sin resolución: el Brier no mejora a la climatología |
| Del modelo al PnL | 4 | Backtest con costos y Kelly, métricas del criterio 2, regla de reentrenamiento por degradación (MODELO §7) |

## 4 · IA como cerebro de operaciones (15 pts) → 15.0

| Indicador | Nivel | Evidencia |
|---|:-:|---|
| Arquitectura de agentes | 4 | Agentes técnico, cuantitativo, sentimiento y riesgo; coordinador ponderado (`agents.py`) |
| Salida estructurada | 4 | JSON con esquema validado, `confianza` 0–1 y `razon`; temperatura 0 (`llm.review`, `validate_review`) |
| Jerarquía y vetos | 4 | El riesgo determinista veta; el LLM solo confirma o veta y no puede crear órdenes (prueba en `test_v5_*`) |
| Robustez | 4 | Tiempo máximo (60 s), abstención si el LLM cae en una entrada, respaldo determinista configurable, LLM local (Ollama) con modelos alternativos |
| Trazabilidad (Reflejo) | 4 | Cada decisión guarda votos, evidencia, pesos, acuerdos, conflictos y la fórmula de la probabilidad final; se ve en *Traza de la decisión* |
| Aprendizaje de pesos | 4 | Pesos ajustados con el PnL real (EWM, piso 0.10), cada ajuste auditado en `agent_weights` y exportable |
| Seguridad del prompt | 4 | Prompt versionado con hash, filtro de instrucciones peligrosas en los datos, datos externos tratados como datos (pruebas) |

## 5 · Trading: Entry, Long y Short (20 pts) → 18.6

| Indicador | Nivel | Evidencia |
|---|:-:|---|
| Tesis de la estrategia | 4 | Hipótesis de tendencia con el régimen en que funciona y en el que no (ESTRATEGIA §1) |
| Entry | 4 | Condiciones medibles, orden a mercado justificada, vencimiento de la señal |
| Long | 4 | Señal, confirmación (RSI, RR neto), SL bajo el invalidador, TP y tiempo máximo |
| Short | 4 | Justificación de solo long: spot sin margen, sin apalancamiento, costo de préstamo y squeeze |
| Salidas | 4 | TP, SL, tiempo máximo y señal contraria, con prioridad definida y probada |
| Ejecución | **3** | Bracket OCO simulado, redondeo por paso y tick, mínimos del exchange, cancelación de señales vencidas; cripto 24/7. Las órdenes parciales solo se manejan en la cuenta Binance Testnet (cantidad ejecutada), no en Paper |
| Consistencia backtest ↔ paper | **3** | El mismo `strategy.py` en backtest y Paper. El spread real se mide en cada decisión, pero todavía no hay suficientes operaciones en vivo para publicar la diferencia de deslizamiento real frente al supuesto |

## Total estimado: ≈ 97 / 100

| Criterio | Peso | Factor promedio | Puntos |
|---|---:|---:|---:|
| 1 · App FrontEnd / BackEnd | 20 | 1.00 | 20.0 |
| 2 · Financieras | 25 | 1.00 | 25.0 |
| 3 · ML / DL y predicciones | 20 | 0.93 | 18.6 |
| 4 · IA como cerebro | 15 | 1.00 | 15.0 |
| 5 · Trading | 20 | 0.93 | 18.6 |
| **Total** | 100 | | **≈ 97** |

## Lista de verificación antes de entregar

- [x] Las claves no aparecen en el repositorio ni en el navegador (CI + `test_error_wrong_api_key_is_rejected`)
- [x] La app rechaza el endpoint real (`test_real_endpoint_is_rejected`)
- [x] Ninguna decisión usa la vela en curso ni datos futuros (`test_extended_uses_only_past`, `test_indicators_use_only_past`)
- [x] Toda operación tiene SL, TP y tamaño calculado antes de entrar (`test_plan_has_sl_tp_size_before_entry_and_costs`)
- [x] Las métricas incluyen comisiones y deslizamiento (`test_exit_priority_and_backtest_costs`)
- [~] El modelo supera a una línea base fuera de muestra: supera a comprar y mantener (15/15) y al cruce de medias (10/15); frente al azar no es significativo (p = 0.19)
- [x] La IA no puede enviar órdenes ni saltar el riesgo (`test_v5_bracket_exit_veto_kill_switch_and_hash_chain`)
- [x] Cada decisión se puede reconstruir desde la bitácora (cadena de hash + exportación de decisiones)

## Entregables

| Entregable | Dónde |
|---|---|
| Repositorio Git con README, `.env.example` y CI que compila | Repositorio (`git log`, etiquetas v1.0.0 → v5.0.0), `.github/workflows/ci.yml` |
| Diagrama de arquitectura y del flujo de decisión | `docs/ARQUITECTURA.md` |
| Informe de la estrategia | `docs/ESTRATEGIA.md` |
| Reporte del modelo (validación temporal, línea base, calibración) | `docs/MODELO.md` + pestaña *Evaluación y rúbrica* |
| Demo en vivo de 10 minutos con una decisión trazada | `docs/DEMO.md` + pestaña *Agente en vivo* → *Traza de la decisión* |

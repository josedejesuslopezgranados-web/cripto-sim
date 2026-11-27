# Informe del modelo · validación temporal, línea base y calibración

Generado con `app/agent/evaluation.py` sobre los datos reales de MEXC guardados en la base (15 activos, 1,700 velas
diarias cada uno). Se repite desde la interfaz: pestaña **Evaluación y rúbrica** → *Ejecutar evaluación*. Los
resultados completos están en `docs/resultados/evaluacion.json`.

## 1. Objetivo alineado con la regla de trading

- **Objetivo del clasificador:** probabilidad de que el cierre de mañana supere al de hoy, *P(rₜ₊₁ > 0)*. Es lo que
  usa la regla de entrada: se compra si la probabilidad combinada del equipo de agentes supera el umbral.
- **Objetivo del modelo de la práctica (LSTM/MLP):** rendimiento de mañana *rₜ₊₁ = Pₜ₊₁/Pₜ − 1*. El agente
  cuantitativo lo convierte en probabilidad con *Φ(pronóstico / RMSE de validación)* y una calibración de Platt.

## 2. Datos y variables

- Fuente: MEXC spot, velas diarias **cerradas** (la vela en curso se descarta), UTC, del 2022-04-01 al 2026-11-25.
  Los huecos de calendario invalidan las ventanas afectadas y no se rellenan.
- Variables (solo pasado): 20 rendimientos rezagados, distancia a la SMA20, volatilidad de 20 días, RSI de Wilder,
  histograma MACD, %B de Bollinger, ATR/precio, distancia a SMA50 y SMA200, distancia al VWAP de 20 días.
- La escala (media y desviación) se ajusta **dentro de cada pliegue** solo con su entrenamiento.

## 3. Validación walk-forward con embargo

- 4 pliegues expansivos de 120 días de prueba. Entre el último día de entrenamiento y el primero de prueba hay un
  **embargo de 5 días** sin usar. Nunca se mezclan los datos al azar.
- **Prueba final:** los últimos 249 días de cada activo (2026-03-22 → 2026-11-25), que no se usan para elegir
  modelos, umbrales ni parámetros.
- En cada pliegue, el último 15 % del entrenamiento es la validación interna donde se ajusta la calibración de Platt.

## 4. Modelos comparados (ML clásico frente a DL)

Resultados agregados de los 4 pliegues de desarrollo de los 15 activos (7,200 predicciones):

| Modelo | Brier | Brier de la climatología | Log-loss | Acierto | AUC |
|---|---:|---:|---:|---:|---:|
| logistica | 0.2553 | 0.2495 | 0.7048 | 50.5 % | 0.507 |
| hgb | 0.2530 | 0.2495 | 0.6997 | 50.3 % | 0.507 |
| lstm | 0.2515 | 0.2495 | 0.6962 | 50.4 % | 0.516 |

Tiempo medio de entrenamiento por pliegue: logística 0.01 s, HistGradientBoosting
0.11 s, LSTM 0.46 s.

**Elección y justificación.** En cada activo se elige el modelo con menor Brier en desarrollo. La LSTM fue la mejor en
el agregado, pero cuesta unas 45 veces más que la logística y la mejora es de milésimas. Por eso el sistema mantiene
un modelo profundo (LSTM de la práctica) como agente cuantitativo y lo combina con agentes técnico y de sentimiento,
en vez de depender solo de él.

**Lectura honesta.** Ningún modelo supera de forma clara a la climatología en Brier: la dirección diaria de las cripto
es casi impredecible con estas variables. El modelo sirve para filtrar, no para adivinar.

## 5. Calibración y umbral para operar

![Calibración](img/calibracion.png)

Prueba final del modelo elegido (todas las criptos, 3735 días): Brier 0.2512 frente a
0.2494 de la climatología, AUC 0.518, acierto 52.0 %.

| Intervalo predicho | n | Predicho medio | Real |
|---|---:|---:|---:|
| 0.2–0.3 | 1 | 0.290 | 0.000 |
| 0.3–0.4 | 604 | 0.385 | 0.434 |
| 0.4–0.5 | 2584 | 0.446 | 0.483 |
| 0.5–0.6 | 527 | 0.530 | 0.490 |
| 0.6–0.7 | 19 | 0.624 | 0.421 |

**Umbral.** Se elige con la curva de calibración de la probabilidad combinada en VA: el menor corte en el que la
frecuencia REAL de subida entre las señales alcanza 52 % con al menos 40 señales (`choose_threshold`). Si ningún corte
lo logra, se usa 55 %. El umbral de cada activo queda en `data/agente_modelos/<ACTIVO>/agentes.json`.

## 6. Del modelo al PnL

Ver `docs/ESTRATEGIA.md`: backtest con las mismas reglas que la cuenta Paper, comisiones, spread, deslizamiento y
tamaño Kelly. Métricas del criterio 2 y comparación con tres líneas base.

## 7. Degradación y reentrenamiento

- Cada ciclo guarda pronóstico, probabilidades por agente y resultado, así que el acierto y el Brier se pueden
  recalcular sobre ventanas móviles desde la bitácora.
- **Regla de reentrenamiento:** reentrenar el activo (práctica cap. 7–11) cuando, en los últimos 60 días, su Brier
  sea peor que la climatología en más de 0.01, o cada 90 días como máximo. La evaluación se vuelve a ejecutar
  después de reentrenar.
- Los pesos de los agentes se ajustan con el PnL real de cada operación cerrada (ver `docs/ESTRATEGIA.md`).

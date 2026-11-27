# Informe de la estrategia

Implementación única para el backtest y la cuenta Paper: `app/agent/strategy.py`. El mismo código decide en el
replay de la evaluación y en el ciclo en vivo (`runner.py`), así que las reglas son idénticas.

## 1. Tesis y régimen

Seguimiento de tendencia de corto plazo con confirmación. En cripto los rendimientos diarios tienen autocorrelación
débil y la volatilidad se agrupa: se entra solo cuando el equipo de agentes estima una probabilidad de subida
suficiente, y el riesgo de cada operación se acota con el ATR.

- **Funciona** en régimen alcista o lateral con volatilidad normal.
- **No funciona** en caídas fuertes y continuas (lo mitigan el filtro de régimen de BTC del agente de sentimiento y
  el stop) ni en mercados sin dirección con mucha volatilidad, donde los stops se activan seguido.

## 2. Reglas long

| Elemento | Regla |
|---|---|
| Señal | Probabilidad combinada *p ≥ umbral de compra* del activo (elegido con la curva de calibración en VA) |
| Confirmación | RSI de Wilder < 70 y RR neto ≥ 1 después de costos |
| Entrada | Orden a mercado en la apertura de la vela siguiente (en Paper: al precio actual, que es esa apertura). Se usa mercado porque la decisión es diaria y una orden límite podría no llenarse; su costo (comisión taker + medio spread + deslizamiento) está incluido. Una señal vence si no se ejecuta en la vela siguiente |
| Stop loss (invalidador) | Entrada − 3.0·ATR14 de Wilder, redondeado al tick a favor del riesgo |
| Take profit | Entrada + 4.5·ATR14 (RR bruto 1.50) |
| Tiempo máximo | 5 velas |
| Salidas y prioridad | 1) stop (si la apertura abre bajo el SL, se sale a la apertura) · 2) take profit · 3) señal contraria (*p* < umbral de venta) al cierre → apertura siguiente · 4) tiempo máximo. Si en la misma vela se tocan SL y TP, se asume el SL |
| Ejecución | Bracket OCO simulado: SL y TP quedan fijados al entrar y la primera que se toque cancela a la otra. Cantidad redondeada al paso del par; mínimos del exchange respetados. Cripto opera 24/7: no hay horario de mercado; la decisión se toma una vez por vela diaria cerrada (UTC) |

SL, TP y tiempo máximo se eligieron **solo con VA** entre 27 combinaciones (SL 1.5/2/3·ATR, TP 2/3/4.5·ATR, tiempo
5/10/20) por expectativa en múltiplos de R. Las 5 mejores en VA:

| SL·ATR | TP·ATR | Tiempo | Operaciones VA | Expectativa (R) | Profit factor |
|---:|---:|---:|---:|---:|---:|
| 3.0 | 4.5 | 5 | 211 | -0.050 | 0.80 |
| 1.5 | 3.0 | 5 | 227 | -0.057 | 0.86 |
| 1.5 | 4.5 | 5 | 222 | -0.063 | 0.84 |
| 1.5 | 2.0 | 5 | 240 | -0.070 | 0.82 |
| 2.0 | 4.5 | 5 | 215 | -0.078 | 0.77 |

## 3. Short

No se opera en corto. MEXC y Binance spot no permiten ventas en corto sin cuenta de margen, el protocolo del curso
prohíbe el apalancamiento, y el préstamo de cripto tiene un costo variable y riesgo de *squeeze*. Cuando no hay señal
long, la estrategia queda en efectivo, que en un mercado bajista es la posición defensiva.

## 4. Costos (en cada cálculo)

Comisión taker 0.10 % por lado (Binance spot, nivel base), medio spread 0.02 %
y deslizamiento 0.05 % por lado. El **acierto de equilibrio** de cada plan, 1/(1 + RR neto), se
muestra antes de entrar. En vivo se registra el spread real de cada decisión (`spread_medido`) y se compara con el
supuesto; la cuenta Binance Testnet registra el precio ejecutado de cada orden.

## 5. Tamaño de posición

- Mientras haya menos de 30 operaciones cerradas: riesgo fijo de 0.5 % del patrimonio por operación.
- Después: **½ Kelly sobre la cota inferior de Wilson del acierto**, *f = ½·(p_inf − (1 − p_inf)/RR_neto)*, entre
  0.25 % y 1.0 %. Si Kelly ≤ 0 se usa el mínimo (tamaño de exploración).
- Cantidad = riesgo / (pérdida neta por unidad hasta el SL). Topes por orden: el presupuesto del activo en la cartera
  (reparto por volatilidad) y 20 % del patrimonio.

## 6. Gestión de riesgo (determinista, con veto vinculante)

Pérdida diaria máxima 3 %, drawdown máximo 10 % desde el pico (kill switch automático), 6 posiciones abiertas como
máximo, 3 pérdidas seguidas bloquean nuevas entradas, exposición máxima 95 %, datos con más de 30 h bloquean órdenes.
El kill switch y la racha solo se rearman a mano escribiendo **REARMAR** (botón *Rearmar* o `POST /api/agente/rearmar`).

## 7. Resultados en la prueba final (con costos)

Periodo TE de cada activo (2026-03-22 → 2026-11-25), 50,000 USDT por activo, parámetros congelados desde VA.

| Métrica | Valor |
|---|---:|
| Operaciones | 120 |
| Acierto (IC 95 % de Wilson) | 42.5 % (34.0 – 51.4 %) |
| Acierto de equilibrio | 44.2 % |
| Expectativa por operación | -0.024 R · -2.93 USDT |
| Profit factor | 0.93 |
| RR neto medio | 1.26 |
| PnL total | -352.08 USDT (costos pagados 883.09 USDT) |
| Duración media | 4.3 días |

Rendimiento medio por activo y líneas base:

| Estrategia | Rendimiento medio por activo |
|---|---:|
| Equipo de agentes (estas reglas) | -0.05 % |
| Comprar y mantener | -28.90 % |
| Cruce SMA20/SMA50 con las mismas salidas | -0.09 % |
| Entradas al azar (500 carteras, mismas reglas) | -0.49 % (percentil 95: +0.34 %) |

![Curva de la cartera](img/curva_cartera.png)
![Prueba de suerte](img/prueba_suerte.png)

El agente supera a comprar y mantener en 15 de 15 activos y al cruce de medias en
10 de 15. Frente al azar, el p-valor es 0.19: **la ventaja sobre el azar
no es estadísticamente significativa al 5 %**. Con costos, la estrategia queda cerca del equilibrio (profit factor
0.93); su valor demostrado es preservar el capital en un periodo en que el mercado cayó
29 %.

Por activo:

| Activo | Modelo | Brier / climatología | Umbral | Ops | Agentes | Comprar y mantener | Cruce SMA | Azar | Sharpe | Máx. DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BTCUSDT | lstm | 0.2528 / 0.2500 | 0.55 | 6 | 0.01 % | -15.42 % | -0.33 % | -0.89 % (p 0.14) | 0.03 | -0.39 % |
| ETHUSDT | hgb | 0.2512 / 0.2500 | 0.55 | 10 | -0.73 % | -21.99 % | 0.66 % | -1.05 % (p 0.36) | -1.17 | -1.01 % |
| BNBUSDT | hgb | 0.2500 / 0.2491 | 0.50 | 14 | 0.15 % | -14.87 % | 0.84 % | -0.32 % (p 0.30) | 0.24 | -0.63 % |
| XRPUSDT | lstm | 0.2436 / 0.2487 | 0.55 | 3 | -0.04 % | -36.18 % | -0.95 % | -0.59 % (p 0.20) | -0.29 | -0.15 % |
| ADAUSDT | lstm | 0.2551 / 0.2475 | 0.57 | 3 | 0.32 % | -45.71 % | 0.00 % | -0.23 % (p 0.23) | 0.94 | -0.26 % |
| SOLUSDT | hgb | 0.2516 / 0.2496 | 0.56 | 7 | -0.63 % | -22.65 % | -0.78 % | -0.83 % (p 0.39) | -1.24 | -0.73 % |
| DOGEUSDT | hgb | 0.2512 / 0.2463 | 0.55 | 4 | -0.47 % | -41.43 % | -0.61 % | -0.59 % (p 0.41) | -1.77 | -0.47 % |
| TRXUSDT | lstm | 0.2485 / 0.2499 | 0.53 | 25 | -0.66 % | -0.79 % | -0.96 % | -0.12 % (p 0.74) | -0.86 | -1.29 % |
| LTCUSDT | logistica | 0.2505 / 0.2498 | 0.59 | 5 | -0.04 % | -27.45 % | -0.31 % | -0.50 % (p 0.29) | -0.10 | -0.41 % |
| LINKUSDT | logistica | 0.2508 / 0.2491 | 0.55 | 7 | 0.07 % | -3.17 % | 1.04 % | -0.04 % (p 0.44) | 0.13 | -0.58 % |
| DOTUSDT | lstm | 0.2523 / 0.2471 | 0.55 | 5 | -0.17 % | -56.44 % | -0.56 % | -0.42 % (p 0.36) | -0.37 | -0.49 % |
| AVAXUSDT | hgb | 0.2517 / 0.2497 | 0.56 | 6 | 0.27 % | -31.51 % | 0.47 % | -0.40 % (p 0.19) | 0.38 | -0.48 % |
| XLMUSDT | lstm | 0.2518 / 0.2481 | 0.55 | 7 | 0.31 % | -25.21 % | 0.01 % | -0.37 % (p 0.21) | 0.50 | -0.50 % |
| BCHUSDT | lstm | 0.2498 / 0.2499 | 0.55 | 7 | 0.81 % | -58.49 % | -0.30 % | -0.78 % (p 0.03) | 0.99 | -0.60 % |
| ATOMUSDT | lstm | 0.2506 / 0.2490 | 0.51 | 11 | 0.09 % | -32.18 % | 0.47 % | -0.17 % (p 0.39) | 0.12 | -0.71 % |

## 8. Consistencia backtest ↔ Paper

- Mismo módulo (`strategy.py`) para plan de entrada, salidas y tamaño; mismos parámetros (`data/agente_estrategia.json`).
- Diferencias medidas: el spread real de cada decisión se guarda junto al supuesto; la cuenta Binance Testnet guarda el
  precio y la cantidad ejecutados de cada orden (`live_orders`), con lo que se calcula el deslizamiento real.

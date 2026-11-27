# Cripto-Sim · Bot de trading con machine learning y agente de IA financiero

**Versión actual: 5.1.0 (2026-11-26)** · Python 3.11+ · FastAPI · numpy · scikit-learn · React 19 + TypeScript 5 · SQLite · Ollama (LLM local)

Cripto-Sim es un sistema local y reproducible. Está pensado para investigar, entrenar y operar estrategias de
criptomonedas con machine learning sin arriesgar dinero real:

- **Datos reales:** usa datos públicos de **MEXC**, la fuente por defecto del agente, y de **Binance** (precios en
  vivo, bot intradía y cuenta de práctica). La pestaña *MEXC vs Binance* compara ambas bolsas en tiempo real.
- **Agente de IA:** cumple el protocolo del profesor (secciones 14–16). Sigue este ciclo:
  observa → consulta el modelo → pide propuesta a un LLM local → aplica controles de riesgo → ejecuta en Paper
  → registra. Lo hace para **15 activos**.
- **Práctica de Deep Learning para Finanzas (capítulos 7–11):** se ejecuta dentro del proyecto, con MLP y LSTM.
  Produce los entregables CSV que pide el protocolo.
- **Simulación y cuenta de práctica:** el bot simula operaciones intradía (5 min) con capital virtual. Opcionalmente
  invierte de forma automática en la **cuenta de práctica Binance Spot Testnet**: órdenes reales en la red de
  prueba con dinero ficticio.

> **Nunca opera dinero real.** No hay código para depósitos, retiros, recargas ni órdenes reales en MEXC.
> El agente solo ejecuta en su simulador Paper. Los resultados mostrados son los obtenidos, sin retoques,
> y no garantizan resultados futuros.

---

## Índice
1. [Entregables y dónde está cada uno](#1-entregables-y-dónde-está-cada-uno)
2. [Instalación y arranque](#2-instalación-y-arranque)
3. [Arquitectura](#3-arquitectura)
4. [Agente de IA (proyecto final)](#4-agente-de-ia-proyecto-final)
5. [Práctica de Deep Learning (capítulos 7–11)](#5-práctica-de-deep-learning-capítulos-711)
6. [Bot intradía, modelos y cuenta Binance Testnet](#6-bot-intradía-modelos-y-cuenta-binance-testnet)
7. [Operaciones y PnL: dónde verlos](#7-operaciones-y-pnl-dónde-verlos)
   - [7 bis. Resultados reales obtenidos](#7-bis-resultados-reales-obtenidos-2526-de-noviembre-de-2026)
8. [API documentada](#8-api-documentada)
9. [Seguridad y secretos](#9-seguridad-y-secretos)
10. [Pruebas automatizadas](#10-pruebas-automatizadas)
11. [Historial de versiones y avances](#11-historial-de-versiones-y-avances)
12. [Estado frente a las rúbricas](#12-estado-frente-a-las-rúbricas)
13. [Estructura del repositorio](#13-estructura-del-repositorio)
14. [Limitaciones conocidas](#14-limitaciones-conocidas)

---

## 1. Entregables y dónde está cada uno

> **Rúbrica «App de Trading con IA»:** autoevaluación indicador por indicador, con evidencia, en
> [`docs/RUBRICA.md`](docs/RUBRICA.md). Diagramas en [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md), informe de la
> estrategia en [`docs/ESTRATEGIA.md`](docs/ESTRATEGIA.md), reporte del modelo en [`docs/MODELO.md`](docs/MODELO.md)
> y guion de la demo de 10 minutos en [`docs/DEMO.md`](docs/DEMO.md).

| Requisito de la entrega | Dónde está |
|---|---|
| Presentación ejecutiva del sistema | Presentación en línea (15 diapositivas, exportable a PowerPoint o PDF) con los resultados reales: guion y enlace en `docs/PRESENTACION.md`; cifras en la sección 7 bis |
| GIT con el código | Este repositorio, con su historial completo de commits (`git log`). También se entrega `cripto-sim.bundle` |
| README completo con versiones y avances | Este archivo; ver las secciones 11 y 12 |
| El bot muestra datos reales de MEXC **y de Binance** | El agente consulta `api.mexc.com` (velas diarias cerradas, `exchangeInfo`, `bookTicker`) y `api.binance.com` (precios y 24 h). Ver las pestañas **Agente en vivo** y **MEXC vs Binance**, y la auditoría de datos. El bot intradía usa velas de 5 min de Binance y opera en Binance Spot Testnet |
| Operaciones y PnL | Pestaña **Operaciones y PnL** en `/agente/`: replay por activo con cada operación, cuenta Paper en vivo y operaciones de Binance Testnet. Resultados reales en la sección 7 bis |

## 2. Instalación y arranque

### Requisitos
- Windows 10/11, macOS o Linux con **Python 3.11 o superior**. En la PC del proyecto: Anaconda, Python 3.13.
- Conexión a internet para los datos públicos de MEXC y Binance.
- **Ollama** para el LLM local:
  1. Descárgalo de <https://ollama.com/download> e instálalo.
  2. Ejecuta `ollama pull llama3.2:3b`.
  3. El agente lo detecta solo en `http://127.0.0.1:11434`.

  En Windows basta con ejecutar `instalar_ollama.bat` (descarga oficial, verifica la firma e instala) y luego
  `iniciar_ollama.bat`, que abre Ollama y descarga el modelo si falta. El agente también reintenta la descarga.
- Node.js 20+ **solo si vas a modificar la interfaz React**: la versión compilada ya está en `app/agent_ui/`.

### Arranque
| Sistema | Comando |
|---|---|
| Windows | doble clic en `iniciar.bat` |
| macOS / Linux | `./iniciar.sh` |
| Manual | `python -m venv .venv`, `pip install -r requirements.txt` y luego `python -m app` |

El lanzador crea `.venv`, instala o actualiza las dependencias en cada arranque e inicia el servidor en
**http://127.0.0.1:8765**. Solo escucha en el propio equipo; no queda expuesto a la red.

La primera vez se muestra en consola una contraseña generada. En disco solo se guarda su hash. Para cambiarla:
`python -m app set-password` o *Configuración → Contraseña del dashboard*.

| Dirección | Qué es |
|---|---|
| `http://127.0.0.1:8765/` | Dashboard principal (bot intradía, modelos, cuenta Binance Testnet, reporte) |
| `http://127.0.0.1:8765/agente/` | **Agente de IA** (React + TypeScript): agente en vivo, práctica cap. 7–11, análisis de cualquier activo, comparación y bitácora |

### Configuración
- Copia `config.example.toml` como `config.toml`. Todos los parámetros están documentados en ese archivo.
- Los **límites de riesgo del agente** solo se cambian en `config.toml`, sección `[agent]`. Ni el dashboard ni
  el LLM pueden modificarlos.

| Clave `[agent]` | Defecto | Significado |
|---|---|---|
| `fuente` | `"mexc"` | Fuente de datos públicos: `mexc` o `binance` |
| `simbolos` | 15 pares USDT | BTC, ETH, BNB, XRP, ADA, SOL, DOGE, TRX, LTC, LINK, DOT, AVAX, XLM, BCH, ATOM |
| `capital` | 50 000 | Capital Paper inicial en USDT |
| `costo` | 0.0 | Costo por compra o venta (protocolo, sección 15) |
| `deslizamiento_bps` | 5 | Supuesto documentado de deslizamiento en contra (0.05 %) |
| `exposicion_max` | 0.95 | Fracción máxima del patrimonio invertida; se reparte entre los 15 activos |
| `perdida_diaria_max_pct` | 3.0 | Al alcanzarla se bloquean nuevas compras ese día |
| `antiguedad_max_horas` | 30 | Antigüedad máxima permitida de la última vela diaria cerrada |
| `max_fallos_seguidos` | 3 | Al llegar, el agente se pausa solo |
| `usar_llm` / `llm_obligatorio` | true / true | Con `llm_obligatorio = false`, si Ollama no responde decide el modelo y se registra |
| `autoarranque` / `practica_automatica` | false / false | Inicia el agente y la práctica al arrancar el servidor |
| `llm_model` / `ollama_url` | `llama3.2:3b` / `http://127.0.0.1:11434` | LLM local |

## 3. Arquitectura

```
                ┌──────────────── Navegador (solo 127.0.0.1) ────────────────┐
                │  Dashboard (JS sin dependencias)   Agente de IA (React + TS) │
                └───────────────┬────────────────────────────┬─────────────────┘
                     sesión + CSRF (cookie HttpOnly)   sesión o X-API-Key
                                ▼                            ▼
┌──────────────────────── Backend FastAPI autenticado (app/server.py) ─────────────────────────┐
│ Recopilador 5 m (Binance) ─▶ Motor de simulación ─▶ Contabilidad, riesgo, ledger              │
│ Modelos intradía: logística · red profunda · bosque · boosting ─▶ Cuenta Binance Spot Testnet │
│                                                                                               │
│ AGENTE: MEXC velas 1d ─▶ variables (contrato v1) ─▶ modelo aprobado (MLP/LSTM/lineal)         │
│         ─▶ pasarela LLM con API key ─▶ Ollama local ─▶ JSON validado ─▶ riesgo determinista   │
│         ─▶ simulador Paper (saldo, mínimos, precisión, costo, deslizamiento) ─▶ SQLite        │
│ PRÁCTICA cap. 7–11: datos ─▶ TR/VA/TE ─▶ cero/lineal/MLP/LSTM ─▶ ventanas ─▶ umbrales         │
│         ─▶ indicadores ─▶ TE una vez ─▶ CSV + modelo exportado al agente                      │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Capa | Tecnología | Módulos |
|---|---|---|
| Interfaz del agente | React 19 + TypeScript 5 + Vite 7 (sin secretos ni variables `VITE_*`) | `frontend/src/*.tsx` → compilado en `app/agent_ui/` |
| Dashboard | HTML, CSS y JS sin CDN, con CSP estricta | `app/static/` |
| Backend | FastAPI, uvicorn | `app/server.py`, `app/core.py` |
| Agente | numpy, httpx | `app/agent/{data,model,lstm,practice,llm,runner}.py` |
| Bot intradía | numpy, scikit-learn | `app/{collector,engine,features,nn,training,backtest,strategy}.py` |
| Cuenta de práctica | API firmada HMAC-SHA256 de Binance Spot Testnet | `app/live.py` |
| Persistencia | SQLite (WAL) | `data/criptosim.db` |

## 4. Agente de IA (proyecto final)

### Ciclo obligatorio (protocolo, sección 15)

El agente repite este ciclo cada `minutos_entre_revisiones`, una vez por vela diaria nueva y por activo:

1. **Observa.** Descarga de MEXC las velas diarias **cerradas** (paginadas de 500 en 500, con al menos
   1,500 días). Valida el activo, el orden, los duplicados, los precios no positivos y la antigüedad. La vela
   del día en curso se descarta. No se rellenan días ni se inventa volumen.
2. **Calcula y pronostica.** Calcula las variables con la **misma definición del entrenamiento**
   (contrato v1): 20 rezagos, `dist_sma20` y `vol20`. Obtiene el pronóstico del rendimiento de mañana con el
   modelo aprobado y su escalador versionados en `data/agente_modelos/<SIMBOLO>/`.
3. **Consulta al LLM.** Llama a Ollama a través de una **pasarela autenticada con API key**. Le entrega datos
   estructurados y dos herramientas de solo lectura: `consultar_indicadores` y `consultar_posicion`.
4. **Valida la respuesta.** El LLM debe devolver un JSON con `accion`, `simbolo`, `fecha_vela` y
   `justificacion`. Se validan tipos y valores. Se rechazan:
   - símbolos o fechas distintas;
   - acciones fuera de comprar, mantener o vender;
   - vender sin posición (no hay cortos);
   - comprar con una posición ya abierta.

   Una propuesta rechazada se convierte en *mantener*.
5. **Aplica el riesgo determinista.** Se revisan el estado del agente, la antigüedad del dato, la pérdida
   diaria máxima, la exposición máxima, el saldo, el tamaño mínimo y la precisión del par. La propuesta del LLM
   nunca sustituye estas reglas.
6. **Ejecuta en Paper.** Usa el precio actual con el deslizamiento supuesto. Guarda la decisión, la orden, el
   efectivo, la posición y el patrimonio en una sola transacción. **Una vela no se procesa dos veces.**
7. **Muestra el resultado** en la interfaz y espera la siguiente vela o una acción del usuario.

### Control humano
- **Iniciar / Pausar / Detener.** Pausar deja de tomar nuevas decisiones. Detener bloquea nuevas órdenes y
  conserva la posición.
- **Liquidar** es una acción aparte y explícita (escribe LIQUIDAR): detener **no** equivale a liquidar.
- El agente se pausa solo tras `max_fallos_seguidos` fallos.

### Nueve escenarios de error demostrados (todos en `tests/test_agent.py`)

| Escenario | Respuesta del sistema |
|---|---|
| API sin respuesta o con límite de solicitudes | 3 reintentos con espera creciente (1 s, 2 s, 4 s). Si fallan, se registra y no se opera; tras 3 fallos, el agente se pausa |
| Dato atrasado | Si la última vela supera la antigüedad máxima: error, sin operar |
| Ollama detenido | Mensaje útil y registro. Sin operar, o decide el modelo si `llm_obligatorio = false` |
| JSON inválido | Propuesta rechazada → *mantener*. La respuesta cruda queda guardada |
| Clave incorrecta | HTTP 401, registro en la bitácora y la auditoría; sin efecto |
| Saldo insuficiente | Orden Paper *rechazada* con su motivo; el efectivo queda igual |
| Evento duplicado | La misma vela no se reprocesa ni genera órdenes nuevas |
| Reinicio del backend | El estado se recupera de SQLite sin duplicar ciclos ni órdenes |
| Botón de detención | Bloquea nuevas órdenes y no liquida |

### Más información para cada decisión (v4.3)

En cada ciclo el LLM recibe, además del pronóstico y los indicadores de la vela (`app/agent/context.py`):

| Bloque | Contenido |
|---|---|
| Indicadores ampliados del activo | Rendimientos a 1, 7, 30 y 90 días; distancia a SMA50 y SMA200; tendencia larga; caída desde el máximo de 90 días; ATR 14 como % del precio; volumen relativo de 20 días; percentil y régimen de volatilidad del último año |
| Contexto de mercado | Régimen de BTC (alcista, lateral o bajista según SMA50/SMA200), rendimiento de BTC a 30 días, amplitud (fracción de los activos vigilados sobre su SMA20 y su SMA200) e índice público de miedo y codicia (alternative.me, con caché de 1 hora) |
| Historial del modelo | Resultado del modelo aprobado en su prueba reservada (rendimiento, drawdown, win rate, precisión direccional) y las últimas 5 decisiones del agente en ese activo |
| Peso en la cartera | Fracción del límite de exposición asignada al activo |

Todo se calcula solo con velas cerradas hasta la vela de la decisión (hay una prueba que lo verifica). El índice
externo se trata como dato. Si algo falla, el ciclo sigue sin ese bloque y queda en la bitácora.

### Cartera: invertir en más activos

- Pestaña **Cartera** (`GET/POST /api/agente/cartera`): agrega o quita activos (hasta 30). Al agregar uno se valida
  en la fuente, se exigen al menos 700 días de historia y se ejecuta su práctica cap. 7–11. **No se opera hasta
  tener el modelo aprobado.** Un activo con posición abierta no se puede quitar.
- **Reparto por volatilidad** (`dimensionado = "volatilidad"`): el presupuesto de cada activo es inverso a su
  volatilidad de 20 días, con un tope de 2 veces el reparto igual. `dimensionado = "igual"` vuelve al reparto igual.

### LLM con modelos alternativos

Si la descarga de `llama3.2:3b` falla, el agente prueba solo `llm_modelos_alternativos`: espejos del mismo modelo
en Hugging Face, `qwen2.5:3b` y `llama3.2:1b`. Todos se ejecutan en el Ollama local. Si alguno ya está instalado, se
usa. Reintenta cada 30 minutos, y la interfaz tiene el botón **Descargar modelo ahora** (`POST /api/agente/llm/descargar`).

### Otras funciones
- **Analizar cualquier activo** (pestaña del mismo nombre). Para cualquier par:
  - auditoría de datos y partición temporal;
  - cero frente a lineal frente a MLP;
  - prueba TE;
  - pronóstico del próximo día, con el valor real pendiente;
  - indicadores y opinión del LLM.

  No opera.
- **Comparación (replay histórico)** en el mismo periodo y con los mismos costos: estrategia del modelo sin
  LLM, agente con LLM y comprar y mantener. Reporta rendimiento neto, drawdown, win rate, operaciones,
  latencia y acciones rechazadas. Queda identificado como **REPLAY** y separado de la operación en vivo.

## 5. Práctica de Deep Learning (capítulos 7–11)

Pestaña **Práctica cap. 7–11** en `/agente/`. Se ejecuta para los 15 activos (unos 70 s por activo en CPU) o
para uno solo. Implementación: `app/agent/practice.py`.

| Capítulo | Qué se hace |
|---|---|
| 7 | Ficha del activo, auditoría (duplicados, faltantes, no positivos, extremos con \|z\| > 5), objetivo `y_t = P_{t+1}/P_t − 1`, partición 70/15/15 **por fecha objetivo**, fila de control de aprendizaje, pronóstico cero y regresión lineal (MAE/RMSE en TR y VA), hipótesis técnica |
| 8 | **MLP** (ReLU, Adam, MSE) y **LSTM** (programada en numpy con retropropagación en el tiempo y gradiente verificado numéricamente). Para cada una: 3 configuraciones (cambian neuronas o tasa de aprendizaje), parada temprana con VA restaurando los mejores pesos, curvas TR/VA, y la mejor repetida con 3 semillas (media ± desviación) |
| 9 | 3 ventanas expansivas dentro de TR, reajustando el escalador en cada una. 5 umbrales δ positivos elegidos en VA. Explicación de la diferenciación fraccionaria |
| 10 | Entorno del futuro agente: estado, acciones, restricciones, recompensa y una **transición manual calculada**; DQN/DDQN explicados |
| 11 | `dist_sma20` y `vol20` (desviación muestral de 20 rendimientos). Comparación con y sin indicadores en las mismas fechas de VA. Estrategia C (solo pronóstico) frente a D (con filtro SMA20). Redundancia y correlaciones. Detección de predicciones casi constantes |
| Final | Configuración **congelada con hash antes de abrir TE**. TE evaluado una sola vez. Simulación con 100,000 de capital, 0.10 % por compra y por venta, ejecución a la apertura de t+1 y liquidación final. Pronóstico futuro fechado. Cuatro fallos provocados. Bitácora |

**Archivos por activo** en `data/practica/<SIMBOLO>_<fecha>/` (se descargan desde la interfaz o como `.zip`):
- `experimentos.csv`
- `predicciones_TE.csv`
- `prediccion_futura.csv` (valor real vacío)
- `simulacion.csv`
- `bitacora.csv`
- `datos_originales.csv` y `datos_procesados.csv`
- `resultados.json`
- `contrato.json` y `pesos.npz`

El modelo aprobado se **exporta automáticamente al agente**: se verifica que el modelo exportado reproduzca
las predicciones con una diferencia máxima < 1e-6.

> **GPU T4:** el alumno decidió no usar Google Colab, así que el entrenamiento se hizo en la CPU local y no hay
> evidencia de NVIDIA T4. Ese apartado de la rúbrica queda en 0/10 (máximo posible 90/100) y así se declara en
> los resultados.

## 6. Bot intradía, modelos y cuenta Binance Testnet

- **Datos:**
  - velas de 5 minutos de Binance (spot y futuros perpetuos);
  - libro (`bookTicker`);
  - precio de marca y funding;
  - número de operaciones y volumen comprador agresivo (*taker buy*).
- **Variables v2:** 30 variables sin filtración temporal en 6 familias:
  - tendencia;
  - volatilidad;
  - forma de vela;
  - flujo de órdenes;
  - posición/osciladores;
  - calendario.
- **Competencia de modelos:** compiten regresión logística, red neuronal profunda (ensemble de 3 redes
  30-64-32-16-2 con dropout), bosque aleatorio y gradient boosting. Se elige en validación y los umbrales se
  ajustan en validación con simulación con costos. Se reporta la importancia por permutación.
- **Promoción del candidato:** criterios C1–C5 (muestras, mejora sobre tasa base, sin solapamiento, mejora
  sobre el vigente y no peor que la logística). La promoción automática es opcional.
- **Red neuronal 3D:** pesos y activaciones reales, con película de las últimas velas.
- **Cuenta Binance Spot Testnet** (`docs/CUENTA_REAL.md`):
  - replica las entradas y salidas spot del bot con órdenes de mercado reales en la red de prueba;
  - topes diarios y de exposición;
  - frenos automáticos ante respuestas desconocidas;
  - saldo cada 5 minutos;
  - estadísticas por activo;
  - **conciliación automática** (cada 5 minutos en modo demo): consulta el estado real de las órdenes
    *desconocido* y envía las ventas que quedaron *pendiente_manual* cuando la cuenta estaba en pausa, sin vender
    nunca más de lo que compró el bot.

## 7. Operaciones y PnL: dónde verlos

| Fuente | Dónde | Qué muestra |
|---|---|---|
| Resumen de PnL (todas las fuentes) | `/agente/` → *Operaciones y PnL* | Replay por activo con cada compra y venta, cuenta Paper, órdenes y estadísticas de Binance Testnet (`GET /api/agente/pnl`) |
| Precios reales MEXC frente a Binance | `/agente/` → *MEXC vs Binance* | Precio, spread y cambio de 24 h de los 15 activos en ambas bolsas (`GET /api/agente/mercado`) |
| Agente (Paper, datos MEXC) | `/agente/` → *Agente en vivo* | Ciclos, órdenes Paper, posición, patrimonio y resultado (CSV de ciclos, órdenes, patrimonio y bitácora) |
| Agente (replay histórico) | `/agente/` → *Comparación* | Rendimiento, drawdown, win rate y operaciones de: modelo sin LLM, agente con LLM y comprar y mantener |
| Práctica | `/agente/` → *Práctica* | `simulacion.csv` y `predicciones_TE.csv` por activo |
| Cuenta Binance Spot Testnet | Dashboard → *Cuenta Binance* | Órdenes reales en la red de prueba, saldo, PnL por activo y por operación |
| Simulación local intradía | Dashboard → *Operaciones* / *Panel general* | Posiciones, ejecuciones, ledger y patrimonio virtual |
| Reporte imprimible | Dashboard → *Reporte* | Resumen para entregar, en PDF y CSV |

## 7 bis. Resultados reales obtenidos (25–26 de noviembre de 2026)

Datos MEXC del 1-abr-2022 al 25-nov-2026 (1,700 días por activo). Prueba (TE): 22-mar-2026 a 25-nov-2026, 249 días,
evaluada una sola vez con la configuración congelada. Simulación con 100,000 de capital y 0.10 % por operación.

| Activo | Modelo · regla | Estrategia | Comprar y mantener | Drawdown estrategia | Drawdown comprar y mantener |
|---|---|---:|---:|---:|---:|
| BTCUSDT | LSTM · D | +6.40 % | −12.43 % | −3.1 % | −31.9 % |
| ETHUSDT | LSTM · D | +2.64 % | −18.99 % | −15.2 % | −41.5 % |
| BNBUSDT | LSTM · D | −8.76 % | −12.33 % | −20.8 % | −32.3 % |
| XRPUSDT | LSTM · C | −20.70 % | −33.56 % | −30.7 % | −42.1 % |
| ADAUSDT | LSTM · D | +10.83 % | −43.45 % | −22.3 % | −49.3 % |
| SOLUSDT | LSTM · D | +6.69 % | −19.66 % | −14.1 % | −43.6 % |
| DOGEUSDT | LSTM · C | +37.78 % | −38.84 % | −8.6 % | −52.9 % |
| TRXUSDT | LSTM · C | +0.47 % | −2.76 % | −15.5 % | −19.6 % |
| LTCUSDT | LSTM · C | +3.71 % | −22.07 % | −0.1 % | −45.1 % |
| LINKUSDT | LSTM · C | +7.54 % | +2.34 % | −4.9 % | −44.7 % |
| DOTUSDT | LSTM · C | −9.08 % | −55.19 % | −19.5 % | −54.0 % |
| AVAXUSDT | LSTM · C | −4.87 % | −28.20 % | −34.8 % | −43.9 % |
| XLMUSDT | LSTM · C | +6.76 % | −21.19 % | −19.0 % | −52.3 % |
| BCHUSDT | LSTM · C | −52.66 % | −55.61 % | −60.1 % | −60.4 % |
| ATOMUSDT | Lineal · C | −42.52 % | −31.19 % | −42.2 % | −47.2 % |

Regla C: solo pronóstico. Regla D: pronóstico + filtro SMA20.

- La estrategia superó a comprar y mantener en **14 de 15** activos y tuvo menor drawdown en **15 de 15**.
- Rendimiento medio: **−3.72 %** frente a **−26.21 %** de comprar y mantener. 9 de 15 activos positivos.
- Solo DOGE supera el +20 % (+37.78 %). En RMSE el pronóstico cero suele ser el mejor; la LSTM tiene menor RMSE
  que la lineal en 12 de 15 activos.

**Operaciones y PnL:**

| Nivel | Resultado |
|---|---|
| Replay histórico (50,000 USDT por activo, sin LLM, costo 0 %) | PnL total **−6,663.88 USDT** sobre 750,000 (−0.89 %), 234 operaciones, 104 ganadoras, 10 de 15 activos en positivo. Comprar y mantener: −195,452.87 USDT (−26.06 %). Mejor: DOGE +20,707 USDT; peor: BCH −25,946 USDT |
| Agente en vivo (Paper, 50,000 USDT) | 15 ciclos sobre la vela del 25-nov; 2 compras: BCHUSDT 15.03245 a 210.655 y XLMUSDT 24,736.88 a 0.12801 (≈3,166.67 USDT cada una). Patrimonio 49,925.16 USDT |
| Binance Spot Testnet (dinero de demostración) | 12 órdenes ejecutadas (7 compras, 5 ventas) de ≈10 USDT; 5 operaciones cerradas con PnL de −0.025 USDT. Dos ventas quedaron pendientes por el error −2013 del testnet (corregido en 4.2.0); la conciliación de la 4.3.0 las envía sola |

## 8. API documentada

Todas las rutas `/api/*` exigen sesión (cookie HttpOnly y cabecera `X-CSRF-Token` en métodos de escritura).
Las rutas `/api/agente/*` aceptan además `X-API-Key: <AGENTE_API_KEY>`, con la clave guardada en
`data/agente.env`, generada al primer arranque y que nunca se muestra.

| Método y ruta | Uso |
|---|---|
| `GET /api/health` | Estado mínimo público (sin datos sensibles) |
| `GET /api/agente` | Resumen del agente: estado, cuenta Paper, ciclos, órdenes, curva y bitácora |
| `GET /api/agente/llm` | Estado de Ollama (versión, modelos instalados, latencia, si es local) |
| `POST /api/agente/estado` `{estado: activo\|pausado\|detenido}` | Control humano |
| `POST /api/agente/ciclo` `{simbolo?}` | Ejecuta un ciclo ahora (idempotente por vela) |
| `POST /api/agente/liquidar` `{confirmacion: "LIQUIDAR"}` | Venta Paper explícita de las posiciones |
| `POST /api/agente/analizar` `{simbolo, fuente, llm}` | Análisis de cualquier activo |
| `POST /api/agente/replay` `{simbolo, dias, llm}` | Comparación histórica (en segundo plano) |
| `POST /api/agente/practica` `{simbolos?}` / `GET /api/agente/practica` | Práctica cap. 7–11 (en segundo plano) y lista de informes |
| `GET /api/agente/practica/{id}/archivo/{nombre}` | Descarga de los CSV, JSON o `entrega.zip` |
| `POST /api/agente/llm/consulta` | **API privada del LLM**: exige `X-API-Key` siempre, incluso con sesión |
| `GET /api/agente/exportar/{ciclos\|ordenes\|bitacora\|patrimonio}.csv` | Exportaciones |
| `GET/POST /api/agente/cartera` `{accion: agregar\|quitar, simbolo}` | Cartera del agente, pesos y presupuesto por activo |
| `POST /api/agente/llm/descargar` | Descarga el modelo del LLM en el Ollama local (con alternativos) |
| `POST /api/agente/rearmar` `{confirmacion: "REARMAR"}` | Rearma el agente tras el kill switch o la racha de pérdidas |
| `GET /api/agente/auditoria` | Bitácora encadenada (SHA-256) y verificación de integridad |
| `GET/POST /api/agente/evaluacion` | Evaluación walk-forward, calibración, líneas base y backtest con costos (en segundo plano) |
| `GET /api/agente/velas/{simbolo}?dias=120` | Velas cerradas con SMA20/50, Bollinger, VWAP y RSI para el gráfico |
| `WS /ws/agente` | Tiempo real: resumen del agente cada 5 s (sesión obligatoria) |
| `GET /api/agente/exportar/{auditoria\|decisiones\|pesos}.csv` | Exportaciones de trazabilidad |
| `POST /api/live/conciliar` | Concilia con Binance Testnet las órdenes pendientes o con estado desconocido |
| `GET /api/agente/pnl` · `GET /api/agente/mercado` | PnL de todas las fuentes · precios reales MEXC frente a Binance |
| `GET /api/live/stats`, `/api/report`, `/api/export/*.csv` | Cuenta Binance Testnet y reporte del bot intradía |

## 9. Seguridad y secretos

- El servidor escucha solo en `127.0.0.1`. Comprueba Host y Origin, usa CSRF y cookies `HttpOnly` +
  `SameSite=Strict`, y aplica una CSP estricta (sin scripts ni estilos en línea).
- **Secretos solo en el servidor**, en `data/`, que no se sube a git (`.gitignore`):
  - `data/agente.env` (`AGENTE_API_KEY`);
  - `data/binance_testnet_claves.env`;
  - `data/auth.json` (solo el hash de la contraseña).
- Se entrega `.env.example` sin valores reales. La interfaz React no contiene claves ni variables `VITE_*`.
- El LLM nunca recibe claves: las pruebas verifican que ni el contexto ni las respuestas de la API contengan la
  clave.
- Los datos externos se tratan como datos: el prompt del LLM indica ignorar cualquier instrucción contenida en
  ellos.
- No existe ninguna ruta de órdenes reales hacia MEXC. La cuenta de Binance es solo de práctica (testnet).

## 10. Pruebas automatizadas

```
pip install -r requirements.txt
python -m pytest -q          # 113 pruebas, sin contactar servicios reales (servidores simulados)
```

| Archivo | Cubre |
|---|---|
| `tests/test_agent.py` | Ciclo completo, los 9 errores, 4 fallos provocados, partición sin fuga, simulación y costos, validación del JSON, API key, exportación y carga de modelos, práctica de punta a punta |
| `tests/test_ta.py` | Indicadores contra la tabla publicada de RSI de Wilder y contra pandas; Wilson, Kelly, equilibrio; plan con SL/TP/tamaño; prioridad de salidas; costos en el backtest |
| `tests/test_context.py` | Indicadores ampliados sin futuro, pesos por volatilidad, contexto de mercado, miedo y codicia, modelos LLM alternativos |
| `tests/test_model.py` | Variables sin futuro, separación con embargo, gradientes del MLP, competencia de modelos, promoción C1–C5 y vista 3D |
| `tests/test_live.py` | Cuenta Binance Testnet: firma oficial, ensayo, compra/venta, topes, tiempo de espera, rechazo y claves nunca expuestas |
| `tests/test_engine.py`, `test_sim_core.py`, `test_e2e.py` | Motor de simulación, contabilidad, huecos y reconstrucción |
| `tests/test_server.py`, `test_config.py`, `test_binance.py` | Seguridad HTTP, ajustes, cliente público y migración desde MEXC |

Interfaz React: `cd frontend && npm install && npm run build`, que ejecuta `tsc` en modo estricto y `vite build`.

## 11. Historial de versiones y avances

| Versión | Fecha | Cambios principales |
|---|---|---|
| **1.0.0** | 2026-11-20 | Simulador de trading con datos públicos de MEXC (spot y futuros), dashboard oscuro, motor con contabilidad y ledger, red neuronal con separación cronológica, embargo, calibración Platt y versiones de modelos, vista 3D |
| 1.1.0 | 2026-11-20 | Criterio C5 frente a la referencia logística; investigador walk-forward; cuenta MEXC opcional (después retirada: MEXC no ofrece entorno de práctica) |
| **2.0.0** | 2026-11-25 | **Cuenta de práctica Binance Spot Testnet** con inversión automática, topes y frenos; selección de arquitectura y umbrales en validación; promoción automática opcional; saldo y estadísticas por inversión; pestaña Reporte (PDF/CSV) |
| **3.0.0** | 2026-11-26 | Datos públicos de **Binance** con migración automática desde MEXC; variables v2 (flujo de órdenes); **competencia de 4 modelos**; red profunda en ensemble con dropout; importancia de variables; película de activaciones 3D; **rediseño profesional** del dashboard |
| **4.0.0** | 2026-11-26 | **Agente de IA** (protocolo, secciones 14–16): MEXC diario, pasarela Ollama con API key, riesgo determinista, simulador Paper, análisis de cualquier activo, replay comparativo, 9 errores probados; **interfaz React + TypeScript**; **práctica cap. 7–11** dentro del proyecto (MLP y LSTM en numpy); **15 activos** |
| 4.1.0 | 2026-11-26 | Arranque automático del agente, práctica automática de los activos sin modelo aprobado, respaldo sin LLM configurable, README completo |
| **4.2.0** | 2026-11-26 | Pestañas **Operaciones y PnL** y **MEXC vs Binance**; replay v2 con cada operación y PnL en USDT; práctica v2 (el cero solo como referencia); corrección de la cuenta Testnet (cantidad ejecutada, reintento de −2013, reanudación tras freno); `instalar_ollama.bat` e `iniciar_ollama.bat`; resultados reales de los 15 activos; presentación ejecutiva |
| **5.1.0** | 2026-11-26 | Vista **Universo de activos** (mapa de calor a 30 días, minigráficas, volatilidad, RSI, tendencia, correlación con BTC, peso); **Referencia de la API** dentro de la consola generada desde OpenAPI (`/api/openapi.json`, protegida por sesión) con categorías, búsqueda y descarga; 113 pruebas |
| **5.0.0** | 2026-11-26 | **Rúbrica de la App de Trading con IA:** estrategia única para backtest y Paper (`strategy.py`) con SL/TP por ATR, RR neto ≥ 1, ½ Kelly sobre Wilson y prioridad de salidas; **equipo de agentes** (técnico, cuantitativo, sentimiento, riesgo) con coordinador ponderado y pesos aprendidos con el PnL; el **LLM solo confirma o veta** (JSON con confianza, temperatura 0, tiempo máximo, prompt versionado y filtrado); kill switch, racha de pérdidas y rearmado; **bitácora con hash encadenado**; **WebSocket** con reconexión y sondeo de respaldo; gráfico de velas con indicadores; bloqueo del endpoint real; **evaluación walk-forward con embargo**, logística vs HistGB vs LSTM, calibración y prueba de suerte; CI de GitHub; 113 pruebas |
| **4.3.0** | 2026-11-26 | **Más información para el LLM** (20 indicadores, régimen de BTC, amplitud, miedo y codicia, historial del modelo); **cartera ampliable a 30 activos** desde la interfaz con práctica automática; **reparto por volatilidad**; LLM con **modelos alternativos** y botón de descarga; **conciliación** del Testnet; **nueva interfaz** con barra lateral, cartera e inteligencia de mercado; 102 pruebas |

El detalle de cada cambio está en `git log`.

## 12. Estado frente a las rúbricas

**Práctica (100 puntos):**

| Criterio | Estado |
|---|---|
| Datos (fuente, diccionario, auditoría, objetivo alineado) | Hecho |
| TR/VA/TE por fecha, transformaciones solo con TR, TE reservado | Hecho (hash de configuración congelada) |
| Referencias, MLP y LSTM documentadas | Hecho |
| **Uso efectivo de T4** | **Pendiente (0/10):** sin Google Colab por decisión del alumno |
| Validación y estudio técnico (curvas, 3 configuraciones × 3 semillas, 3 ventanas, con/sin indicadores, filtro) | Hecho |
| Estimaciones y predicciones (métricas, TE trazable, pronóstico fechado) | Hecho |
| Manejo de errores (controles, 4 fallos provocados, bitácora) | Hecho |
| Agente y simulación (estado, acciones, recompensa, transición, costos) | Hecho |
| Reproducibilidad | Hecho (`python -m pytest`, la práctica se repite desde la interfaz) |

**Proyecto final (100 puntos):**

| Criterio | Estado |
|---|---|
| Modelo y escalador versionados, UI React + TS | Hecho |
| Ollama realmente local | Hecho en código y pruebas; requiere tener Ollama instalado en el equipo |
| API privada con rechazo de claves inválidas; secretos solo en el servidor | Hecho |
| Datos MEXC válidos y fechados; Paper con saldo, costos y precisión; sin órdenes reales | Hecho |
| Ciclo del agente con propuesta estructurada, validación y programación | Hecho |
| Límites deterministas; iniciar, pausar y detener | Hecho |
| 9 escenarios, recuperación sin duplicados, bitácora | Hecho |
| Comparación sin LLM / con LLM / pasiva | Hecho (pestaña Comparación) |
| Entrega reproducible | Hecho (README, `config.example.toml`, `.env.example`) |

**Rentabilidad:** el protocolo menciona +20 % y que el modelo profundo supere a la regresión lineal. El
sistema **lo mide y lo reporta para cada activo**: indicadores "¿+20 %?" y "¿DL supera a la lineal?" en la
pestaña Práctica. No se ajusta nada con TE para forzarlo.

## 13. Estructura del repositorio

```
app/
  agent/        data.py (MEXC/Binance diario) · model.py (variables, partición, métricas, simulación) · context.py (contexto ampliado)
                lstm.py · practice.py (cap. 7–11) · llm.py (pasarela Ollama) · runner.py (ciclo, riesgo, Paper)
  agent_ui/     interfaz React compilada (servida en /agente)
  static/       dashboard principal
  *.py          servidor, recopilador, motor, modelos intradía, cuenta Binance Testnet, base de datos
frontend/       código fuente React + TypeScript (Vite)
tests/          113 pruebas automatizadas y demo visual con datos sintéticos
docs/           CUENTA_REAL.md, LIMITACIONES.md, PRUEBAS.md, ACCESO_MOVIL.md, presentación
config.example.toml · .env.example · iniciar.bat · iniciar.sh · requirements.txt · CONTINUAR.md
```

## 14. Limitaciones conocidas

- **Entrenamiento en CPU, sin evidencia de GPU T4** (ver la sección 5).
- **Agente diario:** con la frecuencia diaria, el agente toma como máximo una decisión por activo y por día. No
  se acelera la frecuencia para aparentar observaciones nuevas. El histórico se evalúa con el replay
  identificado como tal.
- **LLM en la PC del proyecto:** Ollama 0.40.18 está instalado, pero la descarga de `llama3.2:3b` falló por la red
  (tiempo de espera IPv6). Desde la 4.3.0 el agente prueba solo modelos alternativos. Mientras no haya ninguno,
  decide el modelo aprobado (`llm_obligatorio = false`) y el replay con LLM queda pendiente; se ejecuta solo
  cuando hay un modelo instalado.
- **Precios del testnet:** la cuenta Binance Testnet tiene precios y liquidez propios de la red de prueba.
- **Costos y deslizamiento:** son supuestos académicos documentados, no tarifas universales.
- Más detalle en `docs/LIMITACIONES.md`.

# CONTINUAR.md — cómo retomar el trabajo

## Estado al 2026-11-26 noche (v4.3.0, lo más reciente)

- v4.3.0: contexto ampliado para el LLM (`app/agent/context.py`), cartera editable (pestaña Cartera), reparto por
  volatilidad, modelos LLM alternativos con botón de descarga, conciliación del Testnet (`live.reconcile`) y nueva
  interfaz con barra lateral. 102 pruebas.
- Para ver la interfaz con datos reales sin tocar la PC: copiar `data/criptosim.db` y `data/agente_modelos/` a otra
  carpeta y arrancar con `CRIPTOSIM_PASSWORD=<una de prueba>`.

## Estado al 2026-11-26 noche (v4.2.0)

- Los 15 activos terminaron la práctica con datos reales de MEXC (resultados en README, sección 7 bis).
- Replay v2 de los 15 activos hecho; el agente en vivo (Paper) tiene 2 posiciones (BCH y XLM).
- Cuenta Binance Testnet en modo demo, con la corrección de −2013 y la reanudación tras freno. Dos ventas antiguas
  quedaron como `pendiente_manual`: revisarlas en el panel *Cuenta Binance*.
- Ollama 0.40.18 instalado en la PC; falta `llama3.2:3b` (la descarga falló por IPv6). Ejecutar
  `iniciar_ollama.bat`; al quedar instalado, el agente repite solo el replay de BTC con LLM.
- Presentación ejecutiva: `docs/PRESENTACION.md`.

## Estado al 2026-11-26 (v4.1.0)

- Entrega: presentación ejecutiva, git, README completo, bot con datos reales de MEXC, operaciones y PnL
  (vence 2026-11-27 10:00). Protocolo del profesor: `Protocolo_DL_Finanzas_Con_Agente_IA.pdf` (cap. 7–11 + agente).
- **Agente de IA** en `app/agent/` y UI React en `/agente/` (código en `frontend/`, compilado en `app/agent_ui/`).
  15 activos, datos públicos de MEXC, Paper 50,000, costo 0 %, LLM local Ollama (`llama3.2:3b`) tras pasarela con
  API key (`data/agente.env`).
- **Práctica cap. 7–11** en `app/agent/practice.py` (MLP y LSTM en numpy, CPU). Sin Google Colab por decisión del
  alumno → apartado T4 = 0/10. Resultados por activo en `data/practica/`; el modelo aprobado se exporta a
  `data/agente_modelos/<SIMBOLO>/` y el agente lo usa.
- `config.toml` del equipo del usuario: `[agent] autoarranque = true`, `practica_automatica = true`,
  `llm_obligatorio = false` (cambiar a `true` cuando Ollama esté instalado y probado).
- Pendiente del usuario: instalar Ollama y `ollama pull llama3.2:3b`.
- La contraseña del dashboard la cambió el usuario: para revisar resultados hay que pedirle que inicie sesión.
- Al cambiar el procedimiento de la práctica, sube `PRACTICE_VERSION` en `practice.py` y se repite sola al arrancar.


## Estado al 2026-11-25 (lo más reciente)

- **Para invertir solo usa Binance Spot Testnet** (dinero de práctica). MEXC solo es la fuente de
  precios públicos, porque no permite operar su demo por API.
- `config.toml` en la computadora del usuario:
  - `live.auto_activate_demo = true`: el puente se activa solo al detectar las claves en
    `data/binance_testnet_claves.env`.
  - `strategy.policy_spot` y `strategy.policy_futures = "neural"`, con respaldo de reglas mientras
    no haya modelo activo.
  - `model.auto_train_hours = 12` y `model.auto_promote = true`.
- **Pendiente del usuario:** crear la clave en https://testnet.binance.vision (inicio de sesión con
  GitHub) y pegarla en `data/binance_testnet_claves.env`. Sin eso el puente no puede operar.
- Para comprobar sin iniciar sesión: abre `http://127.0.0.1:8765/api/health`. Muestra si hay claves,
  el modo de la cuenta y cuántos modelos activos hay.
- **Pestañas nuevas:**
  - *Cuenta demo*: saldo del exchange, curva, estadísticas por activo y órdenes.
  - *Reporte*: resumen para entregar, con impresión/PDF y descargas CSV.
- **Al copiar archivos a la computadora del usuario**, verifica el tamaño de cada uno después
  (`device_list_dir`). En esta sesión, algunas copias quedaron con contenido viejo.

## Estado actual (2026-11-20, v1.0.0)

**Terminado y probado (60 pruebas automáticas pasan; ver docs/PRUEBAS.md):**

- Cliente de datos públicos de MEXC, spot v3 y futuros v1, con URL de respaldo. No tiene funciones
  de órdenes.
- Recopilación:
  - Solo velas cerradas, sin duplicados.
  - Origen de cada vela: histórico, en vivo o recuperado.
  - Huecos y datos caducados registrados como eventos; errores agrupados que se resuelven solos al
    recuperar la conexión.
- Simulador:
  - Presupuesto con comisión incluida; apalancamiento que solo reduce el margen; mínimos y
    precisión de MEXC.
  - Spread, deslizamiento, huecos de precio, liquidación aproximada y funding.
  - Stops, objetivos, salida por tiempo y por cambio de señal.
- Contabilidad: dos subcuentas con libro contable y comprobación de coherencia.
- Riesgo: límites de posiciones, exposición y riesgo por operación; límite de pérdida diaria
  opcional.
- Controles separados (iniciar, pausar entradas, detener la gestión, cerrar posiciones, reiniciar
  capital). La pausa manual persiste y prevalece sobre el inicio automático, que necesita
  autorización.
- Recuperación tras reinicio sin duplicar operaciones; reconstrucción de salidas tras una
  desconexión, marcada como tal.
- Estrategia de reglas de referencia.
- Red neuronal en numpy:
  - Variables sin filtración, separación cronológica con embargo y calibración Platt en validación.
  - Comparación con la tasa base y con una regresión logística; simulación con costos en prueba.
  - Versiones reproducibles, promoción manual con criterios C1–C4 y vuelta a versiones anteriores.
  - Predicciones en vivo resueltas con el resultado real.
- Simulación histórica retrospectiva.
- Trabajos en segundo plano y entrenamiento periódico opcional (nunca promueve solo).
- Dashboard: oscuro y adaptable, 8 vistas, vista 3D con activaciones reales, sesión con CSRF,
  validación de Host y origen, y CSP.
- Documentación: README, limitaciones, acceso móvil, pruebas, lanzadores y configuración de ejemplo.

**Verificado en la computadora del usuario (Windows, Anaconda, 2026-11-20):**
- Conexión real con MEXC correcta en spot y futuros: precios, velas cerradas, reglas de cada
  contrato y comisiones.
- Históricos de 30 días descargados (~8 300 velas por símbolo).
- La simulación está activa con la estrategia de reglas y el inicio automático está autorizado.
- Las decisiones en vivo se registran en cada vela.
- Un contrato de ETH_USDT vale ~17,5 USDT, más que el presupuesto de 10 USDT, así que esas
  entradas se descartan con su motivo. BTC_USDT (~6,2) y SOL_USDT (~7,1) sí caben.
- Red neuronal con datos reales: mejora a la tasa base (~4 % en log-loss), pero no a la regresión
  logística. Por eso se añadió el criterio C5 y ningún candidato es promovible. Con
  `p_enter = 0,55` no abrió ninguna operación en el periodo de prueba.
- La estrategia de reglas perdió ~4–5 USDT en el periodo de prueba (costos incluidos), peor que
  comprar y mantener.
- El servidor no arranca solo al encender Windows: hay que ejecutar `iniciar.bat`.

## Primeros pasos al retomar

1. `./iniciar.sh` (o `iniciar.bat`) → *Configuración → Probar conexión con MEXC*.
2. Si algo falla, revisa *Datos y errores*. Puntos frágiles en `app/mexc.py`:
   - Ruta de detalle de contrato: se intenta `/api/v1/contract/detail` y luego `/detail/country`.
   - Campos `baseSizePrecision` y `quoteAmountPrecisionMarket` de spot.
   - Base de futuros: `api.mexc.com` y, como respaldo, `contract.mexc.com`.
3. `python -m pytest -q` debe seguir dando 60 pruebas aprobadas.

## Ideas pendientes (no implementadas)

- Validación del modelo en varias ventanas móviles y pruebas estadísticas (Diebold-Mariano o
  bootstrap) para promover con más rigor.
- Calibrar el spread de las simulaciones históricas con la tabla `quotes` real acumulada.
- Usar el historial real de funding (`/api/v1/contract/funding_rate/history`) en las simulaciones
  históricas.
- WebSocket (protobuf en spot) si hace falta menor latencia.
- Política de retención para la tabla `quotes`.
- Más variables (libro de órdenes, interés abierto) solo si se recopilan en vivo; no hay
  históricos gratuitos de esos datos.

## Dónde está cada cosa

- Código: `app/`
- Pruebas: `tests/`
- Documentación: `docs/`
- Datos locales: `data/` (ignorado por git; contiene `criptosim.db`, `modelos/` y `auth.json`)
- Respaldo: repositorio git del proyecto. Además se entrega `cripto-sim.zip` y `cripto-sim.bundle`
  (se restaura con `git clone cripto-sim.bundle cripto-sim`).

## Decisiones de diseño a respetar

- Nunca añadir envío de órdenes reales, depósitos ni retiros.
- No inventar datos faltantes. No usar velas recuperadas para abrir posiciones.
- Los candidatos no reemplazan solos al modelo activo.
- Cualquier cifra retrospectiva se marca como tal.

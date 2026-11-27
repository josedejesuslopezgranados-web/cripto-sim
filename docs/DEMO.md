# Demo en vivo en Paper (10 minutos) con una decisión trazada de punta a punta

Preparación (antes de la clase): abrir `iniciar.bat` y `iniciar_ollama.bat`, entrar a `http://127.0.0.1:8765/agente/`
e iniciar sesión. Comprobar en el encabezado: **Tiempo real: WebSocket** y en la barra lateral el estado del LLM.

| Minuto | Qué mostrar | Dónde |
|---|---|---|
| 0–1 | Aviso de simulación, la cuenta es Paper y la del bot es la red de prueba; el servidor rechaza el endpoint real (`tests/test_live.py::test_real_endpoint_is_rejected`) | Barra superior · README §9 |
| 1–2 | Datos reales: velas cerradas de MEXC, gráfico con SMA20/50, Bollinger, VWAP y RSI; precios MEXC frente a Binance | Agente en vivo → Gráfico de velas · MEXC vs Binance |
| 2–5 | **Una decisión de punta a punta:** pulsar *Ejecutar ciclo ahora* y abrir *Traza de la decisión*: votos y evidencia de cada agente, pesos, fórmula, plan (SL, TP, RR neto, acierto de equilibrio, tamaño Kelly), revisión del LLM (confirmar/vetar, confianza, razón, versión del prompt) y vetos de riesgo | Agente en vivo |
| 5–6 | Reconstruir esa decisión desde la bitácora: *Exportar decisiones* y *Exportar auditoría*; mostrar «Bitácora encadenada: íntegra» | Control humano |
| 6–7 | Riesgo: límites, kill switch y *Rearmar*; el LLM no puede poner órdenes ni cambiar tamaños | Control humano · docs/ESTRATEGIA.md §6 |
| 7–9 | Evidencia: walk-forward con embargo, ML vs DL, calibración, líneas base y prueba de suerte | Evaluación y rúbrica · docs/MODELO.md |
| 9–10 | Operaciones y PnL: replay por activo, Paper en vivo y órdenes en Binance Testnet | Operaciones y PnL |

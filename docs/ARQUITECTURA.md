# Arquitectura y flujo de decisión

## Componentes y flujos

```mermaid
flowchart LR
  subgraph Navegador["FrontEnd (React + TypeScript, /agente/) · sin claves"]
    UI[Pestañas: Agente en vivo, Cartera, Operaciones y PnL, Evaluación, ...]
  end
  subgraph Servidor["BackEnd / gateway (FastAPI, 127.0.0.1:8765)"]
    API[API REST documentada<br/>sesión + CSRF + X-API-Key]
    WS[WebSocket /ws/agente<br/>resumen cada 5 s]
    AG[Agente: datos → agentes → coordinador<br/>→ LLM revisor → riesgo → Paper]
    ST[(SQLite WAL<br/>ciclos, órdenes, bitácora encadenada)]
    LV[Cuenta de práctica<br/>solo testnet.binance.vision]
  end
  subgraph Externos
    MEXC[(MEXC API pública<br/>velas diarias cerradas)]
    BN[(Binance API pública<br/>precios 24 h, velas 5 min)]
    TN[(Binance Spot Testnet<br/>dinero ficticio)]
    OL[Ollama local<br/>127.0.0.1:11434]
  end
  UI -- REST (fetch, cookie HttpOnly) --> API
  UI <-- WebSocket con reconexión; si cae: sondeo REST cada 10 s --> WS
  API --> AG
  AG --> ST
  AG -- REST con reintentos 1-2-4 s --> MEXC
  API -- REST --> BN
  AG -- JSON con esquema, temperatura 0, tiempo máximo --> OL
  LV -- REST firmado HMAC --> TN
```

El navegador nunca llama a un exchange ni a Ollama: todo pasa por el servidor. Las claves viven solo en `data/`
(fuera de git) y el servidor rechaza cualquier endpoint que no sea la red de prueba (`PRACTICE_HOSTS`).

## Flujo de una decisión

```mermaid
flowchart TD
  A[Vela diaria CERRADA de MEXC<br/>auditoría: duplicados, huecos, antigüedad ≤ 30 h] --> B[Indicadores: RSI Wilder, MACD, Bollinger, VWAP, ATR, SMA50/200]
  B --> C1[Agente técnico → p₁]
  B --> C2[Agente cuantitativo: LSTM aprobado<br/>Φ pronóstico/RMSE + Platt → p₂]
  B --> C3[Agente de sentimiento: régimen BTC,<br/>amplitud, miedo y codicia → p₃]
  C1 & C2 & C3 --> D[Coordinador: p = Σ wᵢ·pᵢ<br/>acuerdos y conflictos]
  D -->|posición abierta| E[Salidas: SL → TP → señal contraria → tiempo]
  D -->|sin posición y p ≥ umbral| F[Plan: SL = −k·ATR, TP = +m·ATR,<br/>RR neto ≥ 1, tamaño ½ Kelly sobre Wilson]
  F --> G{LLM revisor local<br/>confirmar / vetar}
  E -->|señal contraria| G
  E -->|SL / TP / tiempo| H
  G -->|veto, JSON inválido| X[mantener]
  G -->|confirma o cae → respaldo determinista| H{Riesgo determinista<br/>veto vinculante}
  H -->|bloqueo| X
  H -->|aprobado| I[Orden Paper con costos]
  I --> J[(Ciclo + decisión + hash encadenado)]
  X --> J
  J --> K[Pesos de agentes ajustados con el PnL real]
```

Cada decisión guarda los votos y la evidencia de cada agente, los pesos, la fórmula de la probabilidad, el plan, la
respuesta del LLM con la versión y el hash del prompt, y los vetos de riesgo. Se exporta en
`/api/agente/exportar/decisiones.csv` y `/api/agente/exportar/auditoria.csv`, y se verifica la integridad de la cadena
en `/api/agente/auditoria`.

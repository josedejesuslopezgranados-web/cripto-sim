# Presentación ejecutiva

Presentación en línea (16 diapositivas): https://claude.ai/artifact/YFRkjcKTxyWEXk5vZ7Rkxf

El enlace es privado hasta que el autor lo comparta (Compartir). Desde la misma presentación se descarga como
PowerPoint (.pptx) o PDF (Compartir › Exportar).

| # | Diapositiva | Contenido |
|---|---|---|
| 1 | Portada | Qué es Cripto-Sim: 15 activos, 1,700 días, 96 pruebas, v4.2 |
| 2 | Problema y objetivo | Pregunta del protocolo, agente que analiza cualquier activo, operaciones y PnL |
| 3 | Arquitectura | Datos → variables → modelo → LLM → riesgo → ejecución |
| 4 | Datos reales | MEXC (histórico) y Binance (precios en vivo y Testnet); auditoría |
| 5 | Metodología | Protocolo cap. 7–11: partición, líneas base, MLP/LSTM, ventanas, reglas C/D, configuración congelada |
| 6 | Resultados | 14/15 activos superan a comprar y mantener; −3.72 % frente a −26.21 %; menor drawdown en 15/15 |
| 7 | Resultados por activo | Tabla de los 15 activos |
| 8 | Operaciones y PnL | Simulación de prueba, replay, Paper en vivo y Binance Testnet |
| 9 | Binance Spot Testnet | Operaciones cerradas con su PnL y cómo funciona el bot intradía |
| 10 | El agente de IA | Ciclo de 5 pasos, análisis de cualquier activo, autoprotección |
| 11 | Más conocimiento | 20 indicadores, contexto de mercado, historial del modelo, cartera ampliable |
| 12 | Seguridad y riesgo | Los 9 escenarios de error |
| 13 | Interfaz | Capturas reales de la consola del agente |
| 14 | Versiones y avances | 1.0 → 4.3, commits y pruebas |
| 15 | Limitaciones | +20 % solo en DOGE, pronóstico cero, T4 0/10, descarga del modelo de Ollama |
| 16 | Próximos pasos | Activar el LLM, más señales, DQN/DDQN, más tiempo en vivo |

## Guion de exposición (6–7 minutos)

| Tiempo | Diapositivas | Qué decir |
|---|---|---|
| 0:00–0:45 | 1–2 | Qué es: un agente que analiza 15 criptoactivos con datos reales y opera solo con dinero de demostración. La pregunta: ¿una red neuronal supera a una regla simple? |
| 0:45–1:45 | 3–5 | Arquitectura de 6 piezas y por qué el LLM solo propone. Datos reales de MEXC y Binance auditados. El conjunto de prueba se miró una sola vez con la configuración congelada (hash). |
| 1:45–3:15 | 6–7 | Resultado principal: 14 de 15 activos superan a comprar y mantener y los 15 tienen menor caída máxima. Decir con claridad que el valor está en proteger el capital en un mercado bajista. |
| 3:15–4:30 | 8–9 | Operaciones y PnL en cuatro niveles; mostrar que hay órdenes reales en la red de prueba de Binance con su resultado. Si hay tiempo, abrir `/agente/` → Operaciones y PnL. |
| 4:30–5:30 | 10–13 | Ciclo del agente, la información que recibe, los 9 errores probados y la interfaz. |
| 5:30–6:30 | 14–16 | Versiones (historial de git), limitaciones honestas y próximos pasos. |

### Preguntas probables y respuesta corta

- **¿Por qué no llega al +20 %?** Porque no se ajustó nada mirando la prueba; hacerlo sería sobreajuste. En un
  periodo en que comprar y mantener perdió 26 %, perder 3.7 % en promedio es el resultado honesto.
- **¿Por qué no usaron Colab/T4?** Decisión del equipo: todo corre en la CPU local y es reproducible con
  `python -m pytest`. Se declara 0/10 en ese criterio.
- **¿El LLM puede hacer una orden peligrosa?** No: su respuesta se valida contra un esquema y las reglas de riesgo
  deterministas deciden. Además nunca ve claves.
- **¿Es dinero real?** No. Paper para el agente y Binance Spot Testnet para el bot; no hay código de órdenes reales.
- **¿Por qué el pronóstico cero tiene menor RMSE?** Los rendimientos diarios son casi ruido; por eso se evalúa
  también el resultado económico, no solo el error.

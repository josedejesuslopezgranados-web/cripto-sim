# Limitaciones del simulador y del modelo

## Diferencias entre el simulador local y una ejecución real

| Aspecto | En este simulador | En una ejecución real |
|---|---|---|
| Órdenes | Solo de mercado, simuladas en tu computadora. Nada sale a MEXC | Pasan por el motor de MEXC, con latencia, rechazos y límites de la API |
| Precio de ejecución | Ask (compra) o bid (venta) observado más un deslizamiento fijo (5 bps) | Depende de la profundidad del libro, de la cola y de la velocidad del mercado |
| Profundidad | Se supone que el primer nivel absorbe ~10 USDT | Las órdenes grandes recorren varios niveles |
| Frecuencia | Sondeo REST cada 15 s; los stops se revisan solo en cada cotización | El stop del exchange se activa con cada operación |
| Huecos de precio | Si el precio salta el stop, se ejecuta al precio observado (peor que el stop) | Igual o peor; en movimientos extremos puede no haber contrapartida |
| Comisiones | Las que informa MEXC por instrumento (taker); si falta el dato, el valor de respaldo de la configuración | Dependen de tu nivel, de MX, de promociones y de si eres maker o taker |
| Liquidación | Aproximación de margen aislado: entrada × (1 ∓ 1/apalancamiento ± margen de mantenimiento), contra el precio justo | MEXC usa niveles de riesgo, comisiones de liquidación y su fondo de seguro |
| Funding | En vivo: al pasar la hora de liquidación conocida, se aplica la última tasa recibida sobre el nominal al precio justo. En simulaciones históricas: costo fijo supuesto de 1 bp cada 8 h | La tasa real se fija en el momento de la liquidación |
| Margen | Aislado, por posición | Puede ser cruzado o aislado, con reglas propias de MEXC |
| Disponibilidad | Si no hay cotización reciente, no se abre ni se cierra nada «a ciegas» | El exchange sigue operando aunque tu programa esté apagado |
| Spot | Solo compras; no hay venta en corto ni margen | — |

Con la **gestión detenida**, las posiciones simuladas no tienen stops. Así se refleja lo que pasaría
si apagaras un bot que gestiona stops del lado del cliente.

## Datos

- Se usa sondeo REST, no WebSocket. Los WebSocket de spot de MEXC usan Protobuf, lo que añadiría
  complejidad sin un beneficio claro a 15 s.
- El bookTicker de spot no incluye la fecha del mercado; se registra solo la de recepción.
- **No hay historial de spread ni de profundidad.** Las simulaciones históricas suponen un spread
  fijo (4 bps por defecto). A partir de ahora puedes calibrarlo con los spreads reales que se van
  guardando en `quotes`.
- Las simulaciones históricas no usan el historial de precio justo, así que la liquidación se
  aproxima con el último precio.
- La reconstrucción tras una desconexión revisa solo las salidas, con velas OHLC (si en la misma
  vela se tocan el stop y el objetivo, se supone primero el stop). Se marca como
  **RECONSTRUCCIÓN SIMULADA**.

## Modelo

- Las variables son solo de precio y volumen de velas: no hay libro de órdenes, interés abierto,
  noticias ni datos entre mercados.
- Con pocos meses de datos y costos realistas, **lo más probable es que no supere con claridad a
  las referencias simples**. El sistema lo informa así; no lo oculta.
- Una mejor log-loss no implica rentabilidad. La evaluación económica es retrospectiva, depende de
  los costos supuestos y de un único periodo de prueba.
- Los criterios de promoción comparan sobre un periodo de prueba común. No incluyen pruebas
  estadísticas formales (por ejemplo, Diebold-Mariano) ni validación en múltiples ventanas: es una
  mejora pendiente.
- La calibración Platt usa el conjunto de validación, que también decide el early stopping; las
  métricas de validación son algo optimistas. Las de prueba no.
- Los modelos con ámbito por mercado mezclan símbolos con escalas normalizadas. El ámbito por
  símbolo está disponible, pero necesita más datos.

## Interfaz y operación

- **La verificación con datos reales de MEXC no pudo hacerse en el entorno donde se construyó**
  (la red bloqueaba el acceso a mexc.com). El cliente se probó con respuestas que copian los
  ejemplos de la documentación oficial. Haz la primera comprobación en tu computadora con
  *Configuración → Probar conexión*.
- Un solo usuario y una sola contraseña. Las sesiones viven en memoria: tras reiniciar hay que
  volver a entrar.
- Los trabajos (descargas, entrenamientos, simulaciones) se ejecutan uno a la vez. Si se reinicia
  la aplicación durante uno, queda marcado como «interrumpido» y no se repite solo.
- No se ha probado con decenas de símbolos ni con intervalos de 1 minuto durante meses. SQLite
  debería soportarlo, pero la tabla `quotes` crece unas 35 000 filas al día con 6 símbolos.

## Cuenta real (opcional)

- Solo spot y solo compras/ventas de mercado. MEXC no ofrece API demo y el API de futuros es
  institucional.
- La cuenta real copia las decisiones spot de la simulación. Su resultado puede diferir del simulado
  por el precio real de ejecución, la comisión real (que MEXC puede cobrar en la moneda comprada) y
  los mínimos de cada par.
- El investigador automático es retrospectivo. Aprobar un activo significa que **ganó en el pasado
  reciente fuera de muestra**, no que vaya a ganar.
- La conexión con MEXC real se probó contra un servidor falso. La firma coincide con el ejemplo
  oficial de la documentación. La primera prueba real debe hacerse en **modo ensayo**.

## Agente de IA y práctica (v4)

- **Frecuencia diaria:** el agente decide como máximo una vez por activo y por día (vela diaria cerrada en UTC).
  Las operaciones en vivo se acumulan día a día; la evaluación histórica se hace con el *replay*, identificado
  como tal.
- **Ejecución Paper:** al precio medio actual del libro con un deslizamiento supuesto de 5 pb, no a la apertura
  exacta de la vela siguiente. Costo 0 % por indicación del protocolo, sección 15.
- **Sin GPU T4:** MLP y LSTM se entrenan en la CPU local con numpy (decisión del alumno de no usar Colab).
- **Rendimientos diarios difíciles de predecir:** en muchos activos el pronóstico cero tiene un RMSE de VA igual
  o menor que el de los modelos. Se informa tal cual; el cero queda como referencia y se despliega el mejor modelo
  capaz de generar señales.
- **LLM pequeño local (3B):** sus justificaciones son breves y pueden ser genéricas. Nunca puede saltarse los
  controles de riesgo, y una respuesta inválida se convierte en *mantener*.

# Conectar una cuenta para que Cripto-Sim invierta solo

Por defecto la cuenta conectada es **Binance Spot Testnet**, la red de prueba oficial de Binance:
- Las órdenes se ejecutan de verdad en esa red, pero con **dinero de práctica**.
- No necesitas cuenta de Binance: entras con tu cuenta de GitHub.
- Cripto-Sim nunca pide recarga de fondos; usa el saldo de práctica que ya tengas.

MEXC no permite operar su cuenta demo por API, por eso no se usa para invertir. MEXC sigue siendo
solo la fuente de precios públicos que usa el modelo para decidir.

## 1. Crea tu clave de práctica (lo haces tú, 2 minutos)

1. Entra a <https://testnet.binance.vision/> y pulsa **Log In with GitHub**. Si no tienes cuenta de
   GitHub, créala gratis.
2. Autoriza a Binance.
3. Pulsa **Generate HMAC_SHA256 Key**, ponle un nombre (por ejemplo `cripto-sim`) y copia la
   **API Key** y la **Secret Key**. La Secret Key se muestra una sola vez.

**No pegues las claves en el chat.** Se quedan solo en tu computadora.

## 2. Ponlas en tu computadora

Abre con el Bloc de notas `Documentos\cripto-sim\data\binance_testnet_claves.env`, que se crea solo
al iniciar la app, y reemplaza los textos `PEGA_AQUI…`:

```
BINANCE_TESTNET_API_KEY=tu_api_key
BINANCE_TESTNET_API_SECRET=tu_secret_key
```

Guarda el archivo. No hace falta reiniciar la app.

## 3. Actívala

En el dashboard, abre **Cuenta demo**:

1. Pulsa **Verificar cuenta**: muestra tu saldo de práctica.
2. Opcional: pulsa **Modo ensayo**. Binance valida las órdenes sin ejecutarlas.
3. Pulsa **Activar inversión automática (demo)**.

Desde ese momento, cada vez que la simulación abre una posición spot de largo en un símbolo
permitido, Cripto-Sim compra en el testnet por `live.order_usdt` USDT (10 por defecto). Cuando la
cierra, vende lo que compró. Todo queda registrado en «Órdenes enviadas» y «Operaciones cerradas»,
con los precios reales de ejecución del testnet.

## Cómo decide (machine learning)

- Los precios públicos de MEXC se convierten en 16 variables, calculadas solo con información pasada.
- Se entrenan dos modelos: una red neuronal multicapa y una regresión logística. Con el conjunto de
  validación se elige el que mejor predice.
- También con validación se ajustan los umbrales de entrada, con simulación que incluye comisiones,
  spread y deslizamiento.
- El periodo de prueba queda reservado para medir, sin ajustar nada.
- Con `model.auto_train_hours` reentrena solo. Con `model.auto_promote` activa el nuevo modelo solo
  si cumple los criterios C1–C5.
- La política **spot** debe estar en «Red neuronal» (pestaña *Modelo*) para que decida el modelo.
  Si no hay modelo activo, decide la estrategia de reglas.

## Limitaciones honestas

- Los precios del testnet son los de esa red de prueba y pueden diferir del mercado real. Binance
  borra los datos del testnet aproximadamente una vez al mes; Cripto-Sim conserva su propio registro.
- Que el modelo invierta solo no significa que gane. Con costos, lo habitual es perder un poco.
  Los resultados que muestra son los que ocurrieron, sin retoques.

## Opción con dinero real (no recomendada)

El código para MEXC spot con dinero real sigue en `app/live.py` (`live.venue = "mexc"`), apagado y
con confirmación escrita, sin retiros y con topes. No está en el dashboard.

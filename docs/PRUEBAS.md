# Pruebas ejecutadas y resultados reales

Fecha: 2026-11-26 · Python 3.13.18 · fastapi 0.165.0 · uvicorn 0.54.0 · httpx 0.28.1 · numpy 2.5.3 · scikit-learn 1.9.1 · TypeScript 5.9 · Vite 7.3
Comando: `python -m pytest -v`

**Resultado (2026-11-26): 93 passed in 156.90s** · interfaz React: `npm run build` (tsc estricto + vite) sin errores

## Qué cubren

| Archivo | Cubre |
|---|---|
| test_sim_core.py | presupuesto con comisión, precisión y mínimos, nominal mínimo, apalancamiento que solo reduce el margen, contratos demasiado grandes, saldo insuficiente, spread y deslizamiento, stop con hueco, stop antes que objetivo en la misma vela, liquidación y tope de pérdida en el margen, movimiento del precio frente a USDT frente a margen |
| test_engine.py | capital sin duplicar, contabilidad coherente, órdenes duplicadas por vela, pausar frente a detener frente a cerrar, reinicio de capital con condiciones, datos caducados, errores bloqueantes, manipulación contable, límite diario opcional, límites de exposición, huecos sin rellenar, desconexión con velas recuperadas y salida marcada como reconstrucción, históricos que no pisan datos en vivo, inicio automático con autorización y pausa manual que prevalece, recuperación tras reinicio sin duplicar, funding cobrado una sola vez |
| test_model.py | gradiente del MLP comprobado numéricamente, competencia de 4 modelos con guardado y carga, vista 3D con película, variables sin filtración (alterar el futuro no cambia el pasado), huecos que invalidan ventanas, separación cronológica con embargo, estandarizador ajustado solo con entrenamiento, reproducibilidad, datos insuficientes explicados, criterios de promoción, falta de evidencia, solapamiento con el modelo vigente, vuelta a una versión anterior, modelo no preparado sin probabilidades, predicciones en vivo resueltas y activaciones reproducibles, simulación histórica que rechaza periodos ya vistos por el modelo |
| test_server.py | sesión obligatoria, encabezado Host, CSRF, origen, cabeceras de seguridad, hash de la contraseña, límite de intentos, controles distintos por la API, confirmaciones escritas, validación de ajustes, todas las vistas responden |
| test_e2e.py | recorrido completo por la API: históricos → entrenamiento → promoción → recopilación → señal o predicción → decisión → orden → ejecución → salida → contabilidad → reinicio sin entradas nuevas ni duplicados |
| test_agent.py | agente de IA: velas diarias de MEXC paginadas y solo cerradas, 4 fallos provocados (vacío, fecha duplicada, valor inválido, dimensiones), variables sin futuro y partición por fecha objetivo, simulación con costos y sin cortos, validación del JSON del LLM, ciclo completo e idempotencia, los 9 errores del protocolo (API caída y límite con reintentos, dato atrasado, Ollama detenido, JSON inválido, clave incorrecta, saldo insuficiente, evento duplicado, reinicio, detener), análisis de cualquier activo, replay comparativo, modelo exportado (LSTM con formato Keras), práctica cap. 7–11 de punta a punta, respaldo sin LLM y arranque automático |
| test_binance.py | cliente público de Binance con respuestas de la documentación oficial y migración única desde MEXC |
| test_live.py | firma contra el ejemplo oficial de Binance, claves nunca expuestas, cuenta de práctica (Binance Testnet) con topes; no existe modo de dinero real, ensayo, cortes de red y pausa automática, activación automática que respeta el apagado manual, saldo y estadísticas del exchange, investigador automático |
| test_config.py | la configuración de ejemplo coincide con los valores por defecto, no contiene claves secretas y cada valor editable es válido |

## Verificación manual adicional

- **Arranque real** (`python -m app`) en el entorno de construcción **sin acceso a MEXC** (el proxy
  bloqueaba mexc.com): la app inicia y muestra la contraseña generada una vez. Los errores de
  conexión se registran y se ven, las entradas quedan bloqueadas con su motivo («Sin cotización
  recibida», «Sin reglas de instrumento») y no se generó ningún dato.
- **Verificación visual** con Chrome sin interfaz (Playwright) en escritorio (1440×900) y celular
  (390×844), con datos **sintéticos** (`tests/visual_demo.py`): las 8 vistas cargan sin errores de
  JavaScript. También se probaron los flujos de detener la gestión (modal), la confirmación escrita
  (rechaza un texto incorrecto) y el detalle de una simulación histórica. Capturas en
  `docs/capturas/`.
- **No verificado:** conexión real con MEXC y comportamiento con sus datos en vivo. Debe probarse en
  tu computadora con *Configuración → Probar conexión*.

## Salida detallada

```
tests/test_config.py::test_example_config_matches_defaults PASSED        [  1%]
tests/test_config.py::test_no_secrets_in_example PASSED                  [  2%]
tests/test_config.py::test_every_editable_key_validates_its_default PASSED [  3%]
tests/test_e2e.py::test_full_pipeline_and_restart PASSED                 [  5%]
tests/test_engine.py::test_capital_split_not_duplicated PASSED           [  6%]
tests/test_engine.py::test_entry_and_exit_accounting_consistent PASSED   [  7%]
tests/test_engine.py::test_no_duplicate_order_for_same_bar PASSED        [  8%]
tests/test_engine.py::test_pause_blocks_entries_but_manages_exits PASSED [ 10%]
tests/test_engine.py::test_stop_management_keeps_positions_but_liquidation_still_simulated PASSED [ 11%]
tests/test_engine.py::test_close_all_does_not_change_state_or_capital PASSED [ 12%]
tests/test_engine.py::test_reset_capital_requires_stopped_and_flat PASSED [ 13%]
tests/test_engine.py::test_stale_data_blocks_entries PASSED              [ 15%]
tests/test_engine.py::test_blocking_error_and_accounting_inconsistency_block_entries PASSED [ 16%]
tests/test_engine.py::test_daily_loss_limit_optional PASSED              [ 17%]
tests/test_engine.py::test_exposure_and_position_limits PASSED           [ 18%]
tests/test_engine.py::test_gap_detected_not_filled_and_blocks_rule_signal PASSED [ 20%]
tests/test_engine.py::test_disconnection_backfill_marked_and_reconstructed_exit PASSED [ 21%]
tests/test_engine.py::test_duplicate_candles_ignored_and_history_does_not_overwrite_live PASSED [ 22%]
tests/test_engine.py::test_autostart_requires_authorization_and_manual_hold_prevails PASSED [ 24%]
tests/test_engine.py::test_restart_recovers_state_without_duplicates PASSED [ 25%]
tests/test_engine.py::test_restart_active_without_autostart_pauses_entries PASSED [ 26%]
tests/test_engine.py::test_funding_charged_once PASSED                   [ 27%]
tests/test_live.py::test_signature_matches_official_example PASSED       [ 29%]
tests/test_live.py::test_off_by_default_and_template_keys_ignored PASSED [ 30%]
tests/test_live.py::test_refuses_withdraw_permission_and_requires_confirmation PASSED [ 31%]
tests/test_live.py::test_ensayo_validates_without_executing PASSED       [ 32%]
tests/test_live.py::test_real_buy_then_sell_only_what_bot_bought PASSED  [ 34%]
tests/test_live.py::test_limits_and_research_gate PASSED                 [ 35%]
tests/test_live.py::test_timeout_is_confirmed_or_pauses PASSED           [ 36%]
tests/test_live.py::test_rejection_pauses_real_mode_and_sim_continues PASSED [ 37%]
tests/test_live.py::test_api_never_exposes_keys PASSED                   [ 39%]
tests/test_live.py::test_research_runs_and_gates PASSED                  [ 40%]
tests/test_live.py::test_binance_signature_matches_official_example PASSED [ 41%]
tests/test_live.py::test_binance_testnet_demo_trades_without_real_money_confirmation PASSED [ 43%]
tests/test_live.py::test_exchange_balance_and_stats PASSED               [ 44%]
tests/test_live.py::test_auto_activate_demo_respects_manual_off PASSED   [ 45%]
tests/test_live.py::test_neural_fallback_to_rules_when_model_missing PASSED [ 46%]
tests/test_mexc.py::test_spot_parsing PASSED                             [ 48%]
tests/test_mexc.py::test_futures_parsing_and_base_fallback PASSED        [ 49%]
tests/test_mexc.py::test_futures_error_flag_raises PASSED                [ 50%]
tests/test_mexc.py::test_no_order_endpoints_exist PASSED                 [ 51%]
tests/test_mexc.py::test_closed_only_drops_open_candle PASSED            [ 53%]
tests/test_model.py::test_features_use_only_past PASSED                  [ 54%]
tests/test_model.py::test_gap_invalidates_windows PASSED                 [ 55%]
tests/test_model.py::test_chronological_split_with_embargo PASSED        [ 56%]
tests/test_model.py::test_training_metrics_scaler_and_reproducibility PASSED [ 58%]
tests/test_model.py::test_insufficient_data_is_explained PASSED          [ 59%]
tests/test_model.py::test_promotion_criteria_rollback_and_no_silent_replacement PASSED [ 60%]
tests/test_model.py::test_overlap_with_active_fit_gives_no_evidence PASSED [ 62%]
tests/test_model.py::test_neural_policy_without_model_reports_not_ready PASSED [ 63%]
tests/test_model.py::test_live_predictions_logged_and_resolved PASSED    [ 64%]
tests/test_model.py::test_backtest_refuses_period_seen_by_model PASSED   [ 65%]
tests/test_model.py::test_not_promotable_if_logistic_reference_is_better PASSED [ 67%]
tests/test_model.py::test_architecture_and_thresholds_chosen_on_validation_only PASSED [ 68%]
tests/test_model.py::test_auto_promote_only_when_criteria_pass PASSED    [ 69%]
tests/test_server.py::test_requires_session_and_valid_host PASSED        [ 70%]
tests/test_server.py::test_csrf_and_origin_enforced PASSED               [ 72%]
tests/test_server.py::test_security_headers_and_no_secrets PASSED        [ 73%]
tests/test_server.py::test_login_rate_limited PASSED                     [ 74%]
tests/test_server.py::test_distinct_controls_via_api PASSED              [ 75%]
tests/test_server.py::test_settings_validation PASSED                    [ 77%]
tests/test_server.py::test_views_respond PASSED                          [ 78%]
tests/test_server.py::test_health_is_public_and_minimal PASSED           [ 79%]
tests/test_sim_core.py::test_spot_budget_includes_entry_fee PASSED       [ 81%]
tests/test_sim_core.py::test_spot_min_qty_rejects_with_reason PASSED     [ 82%]
tests/test_sim_core.py::test_spot_min_notional_rejects PASSED            [ 83%]
tests/test_sim_core.py::test_spot_no_short PASSED                        [ 84%]
tests/test_sim_core.py::test_futures_leverage_reduces_margin_not_notional PASSED [ 86%]
tests/test_sim_core.py::test_futures_contract_too_big_rejected PASSED    [ 87%]
tests/test_sim_core.py::test_futures_leverage_above_max_rejected PASSED  [ 88%]
tests/test_sim_core.py::test_insufficient_cash_rejected PASSED           [ 89%]
tests/test_sim_core.py::test_not_tradable_rejected PASSED                [ 91%]
tests/test_sim_core.py::test_entry_exit_fills_apply_spread_and_slippage PASSED [ 92%]
tests/test_sim_core.py::test_stop_gap_executes_worse_than_stop PASSED    [ 93%]
tests/test_sim_core.py::test_bar_stop_first_when_both_hit_and_gap_at_open PASSED [ 94%]
tests/test_sim_core.py::test_liquidation_precedes_and_loss_capped_at_margin PASSED [ 96%]
tests/test_sim_core.py::test_liquidation_price_formula PASSED            [ 97%]
tests/test_sim_core.py::test_price_move_vs_money_vs_margin PASSED        [ 98%]
tests/test_sim_core.py::test_short_pnl_sign PASSED                       [100%]
79 passed in 47.38s
```

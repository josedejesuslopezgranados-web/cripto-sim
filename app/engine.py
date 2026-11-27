"""Motor de operación SIMULADA. Recorrido: vela cerrada -> variables -> señal/predicción ->
decisión (con motivos) -> orden simulada -> ejecución simulada -> gestión de salida -> contabilidad.

Este módulo no envía órdenes: el espejo a la cuenta de práctica está en live.py.

Estados (ver state.py):
  active          entra y gestiona salidas
  entries_paused  NO abre nuevas posiciones; sigue gestionando stops/objetivos/tiempo/señal
  stopped         no entra ni gestiona stops. La liquidación y el funding se siguen simulando porque
                  en un exchange real ocurren aunque el bot esté apagado.
Cerrar posiciones y reiniciar capital son acciones separadas y explícitas.
"""
from __future__ import annotations

import json
import threading

from . import features as F
from . import portfolio as PF
from . import sim_core as S
from . import state as ST
from .instruments import get_instrument
from .strategy import NeuralPolicy, RulesPolicy
from .util import dumps, interval_ms, now_ms

HISTORY_BARS = 300


class Engine:
    def __init__(self, db, cfg, models_dir=None):
        self.db, self.cfg = db, cfg
        self.lock = threading.RLock()
        self.quotes: dict[tuple, dict] = {}          # última cotización por (market, symbol)
        self.funding: dict[tuple, dict] = {}         # tasa y próxima liquidación conocidas
        self._model_cache: dict[str, object] = {}
        self._last_snapshot = 0
        self.clock = now_ms
        self.live = None  # LiveBridge (cuenta real), conectado por core
        PF.ensure_accounts(db, cfg.get("capital.initial_usdt"), cfg.get("capital.spot_allocation"),
                           cfg.get("capital.futures_allocation"))
        if ST.get(db, "trading") is None:
            ST.set_(db, "trading", "stopped", "inicio")

    # ================================================================ controles
    def start(self, actor: str):
        ST.set_(self.db, "trading", "active", actor)
        ST.set_(self.db, "manual_hold", "0", actor)
        ST.audit(self.db, actor, "simulacion_iniciada")

    def pause_entries(self, actor: str):
        ST.set_(self.db, "trading", "entries_paused", actor)
        ST.set_(self.db, "manual_hold", "1", actor)
        ST.audit(self.db, actor, "entradas_pausadas")

    def stop_management(self, actor: str):
        ST.set_(self.db, "trading", "stopped", actor)
        ST.set_(self.db, "manual_hold", "1", actor)
        ST.audit(self.db, actor, "gestion_detenida")

    def maybe_autostart(self) -> str | None:
        """Se llama al conectar. Solo actúa con autorización explícita y sin pausa/detención manual."""
        if ST.get(self.db, "autostart", "0") != "1":
            return None
        if ST.get(self.db, "manual_hold", "0") == "1":
            return "manual_hold"
        if ST.trading_state(self.db) == "stopped":
            ST.set_(self.db, "trading", "active", "inicio_automatico")
            ST.audit(self.db, "inicio_automatico", "simulacion_iniciada", {"motivo": "autorizado por el usuario"})
            return "started"
        return None

    def reset_capital(self, actor: str, initial: float, spot_alloc: float):
        if self.db.scalar("SELECT COUNT(*) FROM positions WHERE status='open'"):
            raise ValueError("Hay posiciones abiertas. Ciérralas antes de reiniciar el capital virtual.")
        if ST.trading_state(self.db) != "stopped":
            raise ValueError("Detén la gestión antes de reiniciar el capital virtual.")
        epoch = (self.db.scalar("SELECT MAX(epoch) FROM accounts") or 1) + 1
        PF.init_accounts(self.db, float(initial), float(spot_alloc), 1 - float(spot_alloc), epoch, actor)
        ST.audit(self.db, actor, "capital_reiniciado", {"inicial": initial, "spot": spot_alloc, "epoch": epoch})

    # ================================================================ políticas
    def scope_for(self, market: str, symbol: str) -> str:
        return market if self.cfg.get("model.scope") == "market_type" else f"{market}:{symbol}"

    def active_model(self, scope: str):
        from .training import active_model_row, load_model
        row = active_model_row(self.db, scope)
        if not row:
            return None
        m = self._model_cache.get(scope)
        if m is None or m.version != row["id"]:
            try:
                m = load_model(row)
            except Exception as e:
                ST.record_error(self.db, f"model_load:{scope}", "modelo", f"No se pudo cargar el modelo v{row['id']}: {e}", blocking=False)
                return None
            self._model_cache[scope] = m
        if m.meta.get("interval") != self.cfg.get("collector.interval"):
            return None
        return m

    def policy_for(self, market: str, symbol: str):
        name = self.cfg.get(f"strategy.policy_{market}")
        if name == "neural":
            m = self.active_model(self.scope_for(market, symbol))
            if m is None and self.cfg.get("strategy.neural_fallback_rules"):
                pol = RulesPolicy(self.cfg.section("strategy"))
                pol.label = "Estrategia de reglas (respaldo: la red neuronal aún no está preparada)"
                return pol, None
            if m is None:
                return None, ("Política neuronal seleccionada pero el modelo no está preparado "
                              f"(no hay versión activa compatible para {self.scope_for(market, symbol)}). "
                              "Puedes seleccionar la estrategia de reglas.")
            return NeuralPolicy(m, self.cfg.section("strategy"), self.cfg.section("model")), None
        return RulesPolicy(self.cfg.section("strategy")), None

    # ================================================================ bloqueos
    def quote_age_ms(self, market, symbol) -> int | None:
        q = self.quotes.get((market, symbol))
        return None if not q else self.clock() - q["received_at"]

    def global_blockers(self, market: str | None = None) -> list[str]:
        r = []
        st = ST.trading_state(self.db)
        if st == "entries_paused":
            r.append("Nuevas entradas pausadas por el usuario (la gestión de salidas sigue activa)")
        elif st == "stopped":
            r.append("Simulación detenida: no se abren ni gestionan posiciones")
        for e in ST.blocking_errors(self.db):
            r.append(f"Error sin resolver ({e['component']}): {e['message'][:160]}")
        probs = PF.consistency(self.db)
        if probs:
            ST.record_error(self.db, "accounting", "contabilidad", "; ".join(probs), blocking=True)
            r.append("Estado contable incoherente: " + "; ".join(probs))
        if self.cfg.get("risk.daily_loss_limit_enabled"):
            day = PF.daily_realized(self.db, now=self.clock())
            lim = float(self.cfg.get("risk.daily_loss_limit_usdt"))
            if day <= -lim:
                r.append(f"Límite de pérdida diaria alcanzado: {day:.2f} USDT ≤ -{lim:.2f} (se reinicia a las 00:00 UTC)")
        return r

    def symbol_blockers(self, market: str, symbol: str) -> list[str]:
        r = []
        stale_ms = int(self.cfg.get("collector.stale_seconds")) * 1000
        age = self.quote_age_ms(market, symbol)
        if age is None:
            r.append("Sin cotización recibida en esta sesión")
        elif age > stale_ms:
            r.append(f"Datos caducados: última cotización hace {age/1000:.0f} s (> {stale_ms/1000:.0f} s)")
        iv = interval_ms(self.cfg.get("collector.interval"))
        last = self.db.scalar("SELECT MAX(open_time) FROM candles WHERE market=? AND symbol=? AND interval=?",
                              (market, symbol, self.cfg.get("collector.interval")))
        if last is None or self.clock() - (last + iv) > 2 * iv + stale_ms:
            r.append("Última vela cerrada demasiado antigua")
        inst = get_instrument(self.db, market, symbol)
        if not inst:
            r.append("Sin reglas de instrumento del exchange (mínimos y precisión)")
        elif not inst.get("tradable"):
            r.append("Instrumento no habilitado en Binance")
        q = self.quotes.get((market, symbol))
        if q:
            mid = (q["bid"] + q["ask"]) / 2
            spread_bps = (q["ask"] - q["bid"]) / mid * 10000
            if spread_bps > float(self.cfg.get("execution.max_spread_bps")):
                r.append(f"Spread {spread_bps:.1f} bps mayor al máximo {self.cfg.get('execution.max_spread_bps')} bps")
        return r

    # ================================================================ velas
    def load_bars(self, market, symbol, upto: int | None = None, n: int = HISTORY_BARS) -> dict:
        interval = self.cfg.get("collector.interval")
        q = "SELECT open_time,open,high,low,close,volume,trades,taker_buy FROM candles WHERE market=? AND symbol=? AND interval=?"
        p = [market, symbol, interval]
        if upto is not None:
            q += " AND open_time<=?"
            p.append(upto)
        rows = self.db.query(q + " ORDER BY open_time DESC LIMIT ?", (*p, n))
        rows.reverse()
        return F.rows_to_arrays(rows)

    def on_bar(self, market: str, symbol: str, bar_time: int, source: str):
        """Llamado al guardar una vela cerrada nueva."""
        with self.lock:
            self.resolve_predictions(market, symbol)
            if source != "live":
                return  # no se decide con velas que llegaron tarde (históricas o recuperadas)
            st = ST.trading_state(self.db)
            policy, why_not = self.policy_for(market, symbol)
            pname = self.cfg.get(f"strategy.policy_{market}")
            ctx = {"estado": st, "politica": pname}
            if policy is None:
                self._decision(market, symbol, bar_time, pname, "entry", "descartar", [why_not], ctx)
                return
            arr = self.load_bars(market, symbol, upto=bar_time)
            if len(arr["open_time"]) == 0 or int(arr["open_time"][-1]) != bar_time:
                self._decision(market, symbol, bar_time, pname, "entry", "descartar", ["La vela no está en disco"], ctx)
                return
            idx = len(arr["open_time"]) - 1
            sig = policy.evaluate(arr, idx, market)
            if sig is None:
                self._decision(market, symbol, bar_time, pname, "entry", "descartar",
                               [f"Datos insuficientes o hueco reciente (se requieren {policy.min_bars()} velas consecutivas)"], ctx)
                return
            self._store_signal(market, symbol, bar_time, sig)
            ctx.update({"senal": sig.direction, "fuerza": sig.strength, "detalles": sig.details})
            # --- salida por cambio de señal
            if st != "stopped" and self.cfg.get("strategy.exit_on_signal_change"):
                for p in self.open_positions(market, symbol):
                    if p["policy"] == sig.policy and sig.direction != p["side"]:
                        q = self.quotes.get((market, symbol))
                        age = self.quote_age_ms(market, symbol)
                        if q and age is not None and age <= int(self.cfg.get("collector.stale_seconds")) * 1000:
                            self._decision(market, symbol, bar_time, pname, "exit", "cerrar",
                                           [f"Cambio de señal: {p['side']} → {sig.direction}"], ctx)
                            self.close_position(p["id"], "cambio_de_senal", "motor")
                        else:
                            self._decision(market, symbol, bar_time, pname, "exit", "esperar",
                                           ["Cambio de señal, pero la cotización está caducada: no se cierra a ciegas"], ctx)
            # --- entrada
            if not sig.entry or sig.direction == "flat":
                why = "Sin señal de entrada" + (" (dirección neutral)" if sig.direction == "flat" else
                                                f" (la dirección {sig.direction} no es nueva)")
                self._decision(market, symbol, bar_time, pname, "entry", "sin_entrada", [why], ctx)
                return
            self.try_entry(market, symbol, bar_time, sig, ctx)

    # ================================================================ entrada
    def try_entry(self, market, symbol, bar_time, sig, ctx) -> int | None:
        pname = sig.policy
        reasons = self.global_blockers(market) + self.symbol_blockers(market, symbol)
        open_all = self.db.query("SELECT * FROM positions WHERE status='open'")
        if len(open_all) >= int(self.cfg.get("risk.max_open_positions")):
            reasons.append(f"Límite de posiciones abiertas alcanzado ({len(open_all)})")
        same = [p for p in open_all if p["market"] == market and p["symbol"] == symbol]
        if len(same) >= int(self.cfg.get("risk.max_positions_per_symbol")):
            reasons.append(f"Ya hay {len(same)} posición(es) abiertas en {symbol}")
        budget = float(self.cfg.get("risk.entry_budget_usdt"))
        expo = sum(p["notional"] for p in open_all)
        if expo + budget > float(self.cfg.get("risk.max_exposure_usdt")):
            reasons.append(f"La exposición nominal pasaría de {float(self.cfg.get('risk.max_exposure_usdt')):.2f} USDT (actual {expo:.2f})")
        if market == "spot" and sig.direction == "short":
            reasons.append("Spot no admite cortos")
        if reasons:
            self._decision(market, symbol, bar_time, pname, "entry", "descartar", reasons, ctx)
            return None
        q = self.quotes[(market, symbol)]
        inst = get_instrument(self.db, market, symbol)
        lev = float(self.cfg.get("risk.leverage")) if market == "futures" else 1.0
        slip = float(self.cfg.get("execution.slippage_bps"))
        px, sp_u, sl_u = S.entry_fill(sig.direction, q["bid"], q["ask"], slip)
        fee_fb = self.cfg.get(f"execution.{market}_fee_rate_fallback")
        fr = S.fee_rate_for(inst, fee_fb)
        acct = PF.account(self.db, market)
        sz = S.size_entry(inst, sig.direction, px, budget, lev, fr, acct["cash"])
        if not sz.ok:
            self._decision(market, symbol, bar_time, pname, "entry", "descartar", sz.reasons, {**ctx, "precio_estimado": px})
            return None
        units = sz.qty * inst["contract_size"]
        stop = px - sig.stop_dist if sig.direction == "long" else px + sig.stop_dist
        target = px + sig.target_dist if sig.direction == "long" else px - sig.target_dist
        liq = None
        if market == "futures":
            liq = S.liquidation_price(sig.direction, px, lev, inst.get("maint_margin_rate") or 0.005)
            if (sig.direction == "long" and stop <= liq) or (sig.direction == "short" and stop >= liq):
                self._decision(market, symbol, bar_time, pname, "entry", "descartar",
                               [f"El stop {stop:.6g} quedaría más allá del precio de liquidación aproximado {liq:.6g}"], ctx)
                return None
        # riesgo por operación: pérdida estimada en el stop + comisiones de entrada y salida
        est_loss = units * sig.stop_dist + sz.fee * 2 + units * px * slip / 10000
        acct_eq = PF.summary(self.db, self.quotes)["cuentas"][market]["patrimonio"]
        max_risk = acct_eq * float(self.cfg.get("risk.risk_per_trade_pct")) / 100
        if est_loss > max_risk:
            self._decision(market, symbol, bar_time, pname, "entry", "descartar",
                           [f"Pérdida estimada en el stop {est_loss:.4f} USDT > riesgo máximo por operación {max_risk:.4f} USDT "
                            "(el stop no es garantía: con huecos la pérdida puede ser mayor)"], ctx)
            return None
        iv = interval_ms(self.cfg.get("collector.interval"))
        hold_bars = sig.prediction["horizon_bars"] if sig.prediction else int(self.cfg.get("strategy.max_hold_bars"))
        now = self.clock()
        client_id = f"{market}:{symbol}:{bar_time}:{pname}:entrada"
        if self.db.scalar("SELECT 1 FROM orders WHERE client_id=?", (client_id,)):
            self._decision(market, symbol, bar_time, pname, "entry", "duplicado_ignorado",
                           ["Ya existe una orden para esta vela (recuperación tras reinicio)"], ctx)
            return None
        with self.db.transaction():
            cur = self.db.execute(
                "INSERT INTO orders(client_id,created_at,market,symbol,side,intent,qty,ref_price,status,reason) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (client_id, now, market, symbol, "buy" if sig.direction == "long" else "sell", "entrada", sz.qty,
                 q["ask"] if sig.direction == "long" else q["bid"], "ejecutada", f"señal {pname} {sig.direction}"))
            oid = cur.lastrowid
            self.db.execute(
                "INSERT INTO fills(order_id,ts,price,qty,notional,fee,slippage_cost,spread_cost,note) VALUES(?,?,?,?,?,?,?,?,?)",
                (oid, now, px, sz.qty, sz.notional, sz.fee, sl_u * units, sp_u * units, "ejecución simulada a mercado"))
            cur = self.db.execute(
                "INSERT INTO positions(market,symbol,side,qty,contract_size,entry_price,entry_ts,entry_bar_time,entry_fee,notional,margin,leverage,"
                "stop_price,target_price,liq_price,max_hold_until,policy,model_version,status,funding_paid,last_funding_ts,epoch) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (market, symbol, sig.direction, sz.qty, inst["contract_size"], px, now, bar_time, sz.fee, sz.notional,
                 sz.margin, lev, stop, target, liq, now + hold_bars * iv, pname, sig.model_version, "open", 0.0, now, acct["epoch"]))
            pid = cur.lastrowid
            self.db.execute("UPDATE orders SET position_id=? WHERE id=?", (pid, oid))
            ref = f"pos:{pid}"
            if market == "spot":
                PF.post(self.db, "spot", "compra", -sz.notional, ref, now)
            else:
                PF.post(self.db, "futures", "margen_bloqueado", -sz.margin, ref, now)
            PF.post(self.db, market, "comision", -sz.fee, ref, now)
        self._mirror("entry", pid, client_id)
        self._decision(market, symbol, bar_time, pname, "entry", "entrar",
                       [f"Señal {sig.direction} de {pname}; controles de riesgo superados"],
                       {**ctx, "posicion": pid, "precio": px, "cantidad": sz.qty, "nominal": sz.notional,
                        "comision": sz.fee, "margen": sz.margin, "presupuesto_usado": sz.budget_used,
                        "stop": stop, "objetivo": target, "liquidacion": liq, "perdida_estimada_stop": est_loss})
        return pid

    # ================================================================ salidas
    def open_positions(self, market=None, symbol=None) -> list[dict]:
        q, p = "SELECT * FROM positions WHERE status='open'", []
        if market:
            q += " AND market=?"; p.append(market)
        if symbol:
            q += " AND symbol=?"; p.append(symbol)
        return self.db.query(q, p)

    def on_quote(self, market: str, symbol: str, quote: dict):
        with self.lock:
            quote = {**quote, "received_at": quote.get("received_at") or self.clock()}
            self.quotes[(market, symbol)] = quote
            if market == "futures":
                self._apply_funding(symbol, quote)
            st = ST.trading_state(self.db)
            now = self.clock()
            for p in self.open_positions(market, symbol):
                ex = S.check_exit_quote(p, quote["bid"], quote["ask"], quote.get("mark"), now)
                if not ex:
                    continue
                reason, ref = ex
                if st == "stopped" and reason != "liquidacion":
                    continue  # gestión detenida: no se ejecutan stops ni objetivos
                self.close_position(p["id"], reason, "motor", ref_price=ref)
            if now - self._last_snapshot > 60_000:
                self.snapshot()

    def _apply_funding(self, symbol, quote):
        """Funding aproximado: al pasar la hora de liquidación conocida se cobra/abona la última tasa
        recibida antes de esa hora, sobre el nominal al precio justo. last_funding_ts evita cobros dobles."""
        key = ("futures", symbol)
        info = self.funding.get(key)
        if info and info.get("next_ts") and not info.get("applied") and self.clock() >= info["next_ts"]:
            self._charge_funding(symbol, info.get("rate"), info["next_ts"], quote)
            info["applied"] = True
        nxt = quote.get("next_funding_ts")
        if nxt and (info is None or nxt != info.get("next_ts")):
            self.funding[key] = {"rate": quote.get("funding_rate"), "next_ts": int(nxt), "applied": False}
        elif info and quote.get("funding_rate") is not None and not info.get("applied"):
            info["rate"] = quote["funding_rate"]

    def _charge_funding(self, symbol, rate, settle_ts, quote):
        if rate is None:
            return
        for p in self.open_positions("futures", symbol):
            if p["entry_ts"] >= settle_ts or (p["last_funding_ts"] or 0) >= settle_ts:
                continue
            mark = quote.get("mark") or quote["last"] or (quote["bid"] + quote["ask"]) / 2
            notional = p["qty"] * p["contract_size"] * mark
            pay = notional * rate * (1 if p["side"] == "long" else -1)  # positivo = el largo paga
            with self.db.transaction():
                self.db.execute("UPDATE positions SET funding_paid=funding_paid+?, last_funding_ts=? WHERE id=?",
                                (pay, settle_ts, p["id"]))
                PF.post(self.db, "futures", "funding", -pay, f"pos:{p['id']}", self.clock())

    def close_position(self, pos_id: int, reason: str, actor: str, ref_price: float | None = None,
                       reconstructed: bool = False, bar: dict | None = None) -> dict:
        with self.lock:
            p = self.db.one("SELECT * FROM positions WHERE id=?", (pos_id,))
            if not p or p["status"] != "open":
                raise ValueError("La posición no existe o ya está cerrada")
            market = p["market"]
            slip = float(self.cfg.get("execution.slippage_bps"))
            if bar is not None:  # reconstrucción con velas: spread supuesto
                hs = float(self.cfg.get("execution.fallback_spread_bps")) / 20000
                bid, ask = ref_price * (1 - hs), ref_price * (1 + hs)
                ts = bar["open_time"]
            else:
                q = self.quotes.get((market, p["symbol"]))
                age = self.quote_age_ms(market, p["symbol"])
                if not q or age is None or age > int(self.cfg.get("collector.stale_seconds")) * 1000:
                    raise ValueError("No hay cotización reciente: no se puede simular el cierre con un precio fiable")
                bid, ask = q["bid"], q["ask"]
                ts = self.clock()
            if reason == "liquidacion":
                px, sp_u, sl_u = p["liq_price"], 0.0, 0.0
            else:
                px, sp_u, sl_u = S.exit_fill(p["side"], bid, ask, slip)
            inst = get_instrument(self.db, market, p["symbol"]) or {}
            fr = S.fee_rate_for(inst, self.cfg.get(f"execution.{market}_fee_rate_fallback"))
            units = p["qty"] * p["contract_size"]
            notional = units * px
            fee = notional * fr
            m = S.outcome_metrics(p, px, fee)
            realized = m["pnl_net_usdt"]
            client_id = f"pos:{pos_id}:salida"
            with self.db.transaction():
                cur = self.db.execute(
                    "INSERT INTO orders(client_id,created_at,market,symbol,side,intent,qty,ref_price,status,reason,position_id,reconstructed) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (client_id, ts, market, p["symbol"], "sell" if p["side"] == "long" else "buy", "salida", p["qty"],
                     ref_price if ref_price is not None else (bid if p["side"] == "long" else ask),
                     "ejecutada", reason, pos_id, int(reconstructed)))
                oid = cur.lastrowid
                note = "RECONSTRUCCIÓN SIMULADA tras desconexión" if reconstructed else "ejecución simulada a mercado"
                if reason == "stop_con_hueco":
                    note += f"; hueco de precio: ejecutado a {px:.8g}, peor que el stop {p['stop_price']:.8g}"
                self.db.execute(
                    "INSERT INTO fills(order_id,ts,price,qty,notional,fee,slippage_cost,spread_cost,reconstructed,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (oid, ts, px, p["qty"], notional, fee, sl_u * units, sp_u * units, int(reconstructed), note))
                self.db.execute(
                    "UPDATE positions SET status='closed', exit_price=?, exit_ts=?, exit_fee=?, exit_reason=?, realized_pnl=?, reconstructed_exit=? WHERE id=?",
                    (px, ts, fee, reason, realized, int(reconstructed), pos_id))
                ref = f"pos:{pos_id}"
                if market == "spot":
                    PF.post(self.db, "spot", "venta", notional, ref, ts)
                else:
                    PF.post(self.db, "futures", "margen_liberado", p["margin"], ref, ts)
                    PF.post(self.db, "futures", "resultado_precio", m["pnl_price_usdt"], ref, ts)
                PF.post(self.db, market, "comision", -fee, ref, ts)
            if actor != "motor":
                ST.audit(self.db, actor, "posicion_cerrada_manual", {"posicion": pos_id, "motivo": reason})
            self._mirror("exit", pos_id, reason)  # también tras reconstrucción: la cuenta real se pone al día ahora
            return {"posicion": pos_id, "precio": px, "motivo": reason, **m}

    def _mirror(self, kind: str, pos_id: int, ref: str):
        """Refleja en la cuenta real (si está activada). Un fallo allí nunca rompe la simulación."""
        if self.live is None:
            return
        try:
            pos = self.db.one("SELECT * FROM positions WHERE id=?", (pos_id,))
            if kind == "entry":
                self.live.on_sim_entry(pos, ref)
            else:
                self.live.on_sim_exit(pos, ref)
        except Exception as e:
            ST.record_error(self.db, "live:espejo", "cuenta_real", f"Fallo al reflejar en la cuenta real: {e!r}")

    def close_all(self, actor: str, market: str | None = None) -> dict:
        done, failed = [], []
        for p in self.open_positions(market):
            try:
                done.append(self.close_position(p["id"], "cierre_manual", actor))
            except ValueError as e:
                failed.append({"posicion": p["id"], "motivo": str(e)})
        ST.audit(self.db, actor, "cerrar_todas", {"mercado": market, "cerradas": len(done), "fallidas": failed})
        return {"cerradas": done, "fallidas": failed}

    # ================================================================ reconstrucción
    def reconstruct_gap(self, market: str, symbol: str, bars: list[dict]):
        """Con velas recuperadas tras una desconexión, revisa si las posiciones abiertas habrían
        salido. Toda salida así queda marcada como RECONSTRUCCIÓN SIMULADA. Nunca abre posiciones."""
        st = ST.trading_state(self.db)
        for b in sorted(bars, key=lambda x: x["open_time"]):
            for p in self.open_positions(market, symbol):
                if b["open_time"] < p["entry_bar_time"] + interval_ms(self.cfg.get("collector.interval")):
                    continue
                ex = S.check_exit_bar(p, b["open"], b["high"], b["low"], b["close"])
                if ex is None and p["max_hold_until"] and b["open_time"] >= p["max_hold_until"]:
                    ex = ("tiempo", b["open"])
                if not ex or (st == "stopped" and ex[0] != "liquidacion"):
                    continue
                self.close_position(p["id"], ex[0], "motor", ref_price=ex[1], reconstructed=True, bar=b)
                self._decision(market, symbol, b["open_time"], p["policy"], "exit", "cerrar",
                               [f"RECONSTRUCCIÓN SIMULADA: {ex[0]} dentro de una vela recuperada tras desconexión"],
                               {"posicion": p["id"]}, reconstructed=True)

    # ================================================================ registros
    def _store_signal(self, market, symbol, bar_time, sig):
        now = self.clock()
        self.db.execute("INSERT OR IGNORE INTO signals(created_at,market,symbol,bar_time,policy,model_version,direction,strength,details) "
                        "VALUES(?,?,?,?,?,?,?,?,?)",
                        (now, market, symbol, bar_time, sig.policy, sig.model_version, sig.direction, sig.strength, dumps(sig.details)))
        if sig.prediction:
            pr = sig.prediction
            self.db.execute("INSERT OR IGNORE INTO predictions(created_at,market,symbol,bar_time,model_version,horizon_bars,threshold,p_up,p_down,features) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (now, market, symbol, bar_time, sig.model_version, pr["horizon_bars"], pr["threshold"],
                             pr["p_up"], pr["p_down"], dumps(pr["features"])))

    def _decision(self, market, symbol, bar_time, policy, kind, action, reasons, ctx, reconstructed=False):
        self.db.execute("INSERT OR IGNORE INTO decisions(created_at,market,symbol,bar_time,policy,kind,action,reasons,context,reconstructed) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (self.clock(), market, symbol, bar_time, policy, kind, action, dumps(reasons), dumps(ctx), int(reconstructed)))

    def resolve_predictions(self, market, symbol):
        """Completa el resultado real de predicciones registradas EN VIVO cuyo horizonte ya pasó."""
        interval = self.cfg.get("collector.interval")
        iv = interval_ms(interval)
        pend = self.db.query("SELECT id,bar_time,horizon_bars,threshold FROM predictions WHERE market=? AND symbol=? AND resolved_at IS NULL",
                             (market, symbol))
        for pr in pend:
            end_t = pr["bar_time"] + pr["horizon_bars"] * iv
            c0 = self.db.scalar("SELECT close FROM candles WHERE market=? AND symbol=? AND interval=? AND open_time=?",
                                (market, symbol, interval, pr["bar_time"]))
            c1 = self.db.scalar("SELECT close FROM candles WHERE market=? AND symbol=? AND interval=? AND open_time=?",
                                (market, symbol, interval, end_t))
            latest = self.db.scalar("SELECT MAX(open_time) FROM candles WHERE market=? AND symbol=? AND interval=?", (market, symbol, interval))
            if latest is None or latest < end_t:
                continue
            if c0 is None or c1 is None:
                self.db.execute("UPDATE predictions SET outcome_up=-1, outcome_down=-1, resolved_at=? WHERE id=?", (self.clock(), pr["id"]))
                continue
            r = c1 / c0 - 1
            self.db.execute("UPDATE predictions SET outcome_up=?, outcome_down=?, resolved_at=? WHERE id=?",
                            (int(r > pr["threshold"]), int(r < -pr["threshold"]), self.clock(), pr["id"]))

    def snapshot(self):
        self._last_snapshot = self.clock()
        if self.live is not None:
            try:
                self.live.snapshot_balance()
                self.live.reconcile()
            except Exception:
                pass
        s = PF.summary(self.db, self.quotes)
        for name, a in s["cuentas"].items():
            self.db.execute("INSERT OR REPLACE INTO equity(ts,account,cash,margin_used,unrealized,equity) VALUES(?,?,?,?,?,?)",
                            (self._last_snapshot, name, a["saldo_disponible"], a["margen_usado"], a["no_realizado"], a["patrimonio"]))

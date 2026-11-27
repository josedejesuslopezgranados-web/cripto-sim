"""Agente de IA financiero: observa → modelo → LLM local → riesgo → Paper → registro.

Ciclo (sección 15 del protocolo), una vez por vela diaria cerrada y por símbolo:
 1. Velas cerradas de MEXC (o Binance) validadas: activo, frecuencia, orden y antigüedad.
 2. Variables con la misma definición del entrenamiento (contrato v1) y pronóstico del modelo.
 3. Propuesta del LLM local (Ollama) a partir de datos estructurados y herramientas de solo lectura.
 4. Respuesta JSON validada (acción, símbolo, fecha de vela, justificación); lo no permitido se rechaza.
 5. Controles de riesgo deterministas (la propuesta nunca los sustituye).
 6. Ejecución en el simulador Paper propio; nunca se envía una orden real. Una vela se procesa una sola vez.
 7. Registro (SQLite) y panel; espera a la siguiente vela o a la intervención del usuario.
Estados: 'detenido' (por defecto; sin ciclos ni órdenes), 'activo', 'pausado' (sin nuevas decisiones).
Detener NO liquida: la liquidación es una acción separada y explícita.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import traceback
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

import numpy as np

from .. import state as ST
from ..config import DEFAULTS
from ..util import dumps, now_ms
from . import agents as AG
from . import context as CX
from . import llm as LL
from . import strategy as SG
from . import ta as TA
from . import model as M
from .data import DAY_MS, SOURCES, AgentDataError, DailySource, RateLimited, day_str
from .llm import AuthError, Gateway, LLMError, validate_proposal

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_candles(source TEXT, symbol TEXT, fecha TEXT, open_time INTEGER, open REAL, high REAL, low REAL,
  close REAL, volume REAL, received_at INTEGER, PRIMARY KEY(source, symbol, fecha));
CREATE TABLE IF NOT EXISTS agent_cycles(id INTEGER PRIMARY KEY, run_id TEXT, source TEXT, symbol TEXT, fecha TEXT, created_at INTEGER,
  status TEXT, pronostico REAL, delta REAL, filtro_sma INTEGER, indicadores TEXT, propuesta_modelo TEXT, llm TEXT, propuesta_llm TEXT,
  rechazo TEXT, riesgo TEXT, accion_final TEXT, orden_id INTEGER, patrimonio REAL, latencia_ms REAL, error TEXT, modelo TEXT,
  UNIQUE(run_id, source, symbol, fecha));
CREATE TABLE IF NOT EXISTS agent_orders(id INTEGER PRIMARY KEY, cycle_id INTEGER, run_id TEXT, symbol TEXT, side TEXT, qty REAL,
  price REAL, notional REAL, fee REAL, status TEXT, motivo TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS agent_account(run_id TEXT PRIMARY KEY, cash REAL, positions TEXT, day TEXT, day_start_equity REAL,
  initial REAL, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS agent_equity(run_id TEXT, ts INTEGER, fecha TEXT, equity REAL, cash REAL, PRIMARY KEY(run_id, ts));
CREATE TABLE IF NOT EXISTS agent_log(id INTEGER PRIMARY KEY, ts INTEGER, etapa TEXT, error TEXT, causa TEXT, accion TEXT, verificacion TEXT);
CREATE TABLE IF NOT EXISTS agent_audit(id INTEGER PRIMARY KEY, ts INTEGER, tipo TEXT, ref TEXT, payload TEXT, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS agent_weights(id INTEGER PRIMARY KEY, ts INTEGER, simbolo TEXT, resultado REAL, votos TEXT, pesos TEXT);
CREATE TABLE IF NOT EXISTS agent_reports(id INTEGER PRIMARY KEY, kind TEXT, symbol TEXT, source TEXT, created_at INTEGER, data TEXT);
"""
LIVE = "live"
DEFAULT_SYMBOLS = list(DEFAULTS["agent"]["simbolos"])


def _clean(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def _fl(x):
    return round(float(x), 8) if x is not None and math.isfinite(float(x)) else None


class AgentError(Exception):
    pass


def floor_step(q: float, step: float) -> float:
    s = Decimal(str(step))
    return float((Decimal(str(q)) / s).to_integral_value(rounding=ROUND_DOWN) * s)


def indicators(fb: dict, i: int) -> dict:
    """Indicadores del catálogo calculados SOLO con historia hasta i (para mostrar y para el LLM)."""
    c = fb["close"][: i + 1]
    out = {"cierre": float(c[-1]), "sma20": float(fb["sma20"][i]), "dist_sma20": float(fb["dist"][i]), "vol20": float(fb["vol"][i])}
    d = np.diff(c[-15:])
    if len(d) == 14:
        g, l_ = d[d > 0].sum() / 14, -d[d < 0].sum() / 14
        out["rsi14"] = 50.0 if g == 0 and l_ == 0 else 100.0 if l_ == 0 else float(100 - 100 / (1 + g / l_))  # suavizado: media simple
    if len(c) >= 35:
        def ema(x, n):
            a, e = 2 / (n + 1), x[0]
            out_ = []
            for v in x:
                e = a * v + (1 - a) * e
                out_.append(e)
            return np.array(out_)
        tail = c[-200:]
        macd = ema(tail, 12) - ema(tail, 26)
        out["macd"] = float(macd[-1])
        out["macd_senal"] = float(ema(macd, 9)[-1])
    w = c[-20:]
    out["bollinger_sup"] = float(w.mean() + 2 * w.std())
    out["bollinger_inf"] = float(w.mean() - 2 * w.std())
    return {k: (round(v, 8) if isinstance(v, float) and math.isfinite(v) else None) for k, v in out.items()}


class Agent:
    def __init__(self, db, cfg, data_dir: Path, source_factory=None, gateway: Gateway | None = None, clock=now_ms, sleep=time.sleep):
        self.db, self.cfg, self.data_dir, self.clock, self.sleep = db, cfg, Path(data_dir), clock, sleep
        for stmt in SCHEMA.strip().split(";"):
            if stmt.strip():
                db.execute(stmt)
        if "decision" not in {r["name"] for r in db.query("PRAGMA table_info(agent_cycles)")}:
            db.execute("ALTER TABLE agent_cycles ADD COLUMN decision TEXT")
        self.source_factory = source_factory or (lambda src: DailySource(src, sleep=sleep))
        self.gw = gateway or Gateway(self.data_dir, base=self.c("ollama_url"), model=self.c("llm_model"),
                                     alternatives=self.c("llm_modelos_alternativos"))
        self.lock = threading.RLock()
        self.models: dict[str, dict] = {}
        self._thread = None
        self._stop_evt = threading.Event()
        self.last_tick = None
        self._replay = {"estado": "sin ejecutar"}
        self.fng = CX.FearGreed()
        self._practice = {"estado": "sin ejecutar"}
        if ST.get(db, "agente_estado") is None:
            ST.set_(db, "agente_estado", "detenido", "inicio")
        if not db.one("SELECT 1 FROM agent_account WHERE run_id=?", (LIVE,)):
            self._new_account(LIVE)
        self.log("arranque", "—", "—", "estado recuperado de SQLite", f"estado={self.state()}, ciclos previos={db.scalar('SELECT COUNT(*) FROM agent_cycles WHERE run_id=?', (LIVE,))}")

    # ------------------------------------------------------------ config / estado
    def c(self, key):
        return self.cfg.get(f"agent.{key}")

    def state(self) -> str:
        return ST.get(self.db, "agente_estado", "detenido")

    def set_state(self, s: str, actor: str, motivo: str = ""):
        if s not in ("activo", "pausado", "detenido"):
            raise AgentError(f"Estado inválido: {s}")
        ST.set_(self.db, "agente_estado", s, actor)
        if actor in ("usuario", "api"):
            ST.set_(self.db, "agente_detencion_manual", "1" if s == "detenido" else "0", actor)
        ST.audit(self.db, actor, "agente_" + s, {"motivo": motivo})
        if s == "activo":
            ST.set_(self.db, "agente_fallos", "0", actor)

    def log(self, etapa, error, causa, accion, verificacion):
        lid = self.db.execute("INSERT INTO agent_log(ts,etapa,error,causa,accion,verificacion) VALUES(?,?,?,?,?,?)",
                              (self.clock(), etapa, str(error)[:500], str(causa)[:500], str(accion)[:500], str(verificacion)[:500])).lastrowid
        try:
            self.audit_append("bitacora", f"log:{lid}", {"etapa": etapa, "error": str(error)[:200], "causa": str(causa)[:300], "accion": str(accion)[:200]})
        except Exception:  # noqa: BLE001
            pass

    def fail(self, etapa, err, causa, accion="ciclo omitido, sin operar"):
        n = int(ST.get(self.db, "agente_fallos", "0") or 0) + 1
        ST.set_(self.db, "agente_fallos", str(n), "agente")
        ST.record_error(self.db, f"agente:{etapa}", "agente", f"{err}")
        verif = "sin órdenes en este ciclo"
        if n >= int(self.c("max_fallos_seguidos")) and self.state() == "activo":
            self.set_state("pausado", "freno_automatico", f"{n} fallos seguidos: {err}")
            verif += f"; agente PAUSADO tras {n} fallos seguidos"
        self.log(etapa, err, causa, accion, verif)

    # ------------------------------------------------------------ cuenta Paper
    def _new_account(self, run_id, capital=None):
        cap = float(capital if capital is not None else self.c("capital"))
        self.db.execute("INSERT OR REPLACE INTO agent_account(run_id,cash,positions,day,day_start_equity,initial,updated_at) VALUES(?,?,?,?,?,?,?)",
                        (run_id, cap, "{}", day_str(self.clock()), cap, cap, self.clock()))

    def account(self, run_id=LIVE) -> dict:
        a = self.db.one("SELECT * FROM agent_account WHERE run_id=?", (run_id,))
        a["positions"] = json.loads(a["positions"] or "{}")
        return a

    def equity(self, a: dict, prices: dict) -> float:
        return a["cash"] + sum(p["qty"] * prices.get(s, p["entry_price"]) for s, p in a["positions"].items())

    # ------------------------------------------------------------ datos y modelo
    def get_data(self, symbol: str, source: str) -> dict:
        src = self.source_factory(source)
        try:
            d = src.daily(symbol, int(self.c("dias_historia")))
            rules = src.rules(symbol)
        finally:
            try:
                src.close()
            except Exception:
                pass
        now = self.clock()
        self.db.executemany("INSERT OR IGNORE INTO agent_candles(source,symbol,fecha,open_time,open,high,low,close,volume,received_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            [(source, symbol, v["fecha"], v["open_time"], v["open"], v["high"], v["low"], v["close"], v["volume"], now) for v in d["velas"]])
        d["reglas"] = rules
        return d

    def get_model(self, symbol: str, fb: dict, force: bool = False) -> dict:
        exp = M.load_exported(self.data_dir, symbol)
        if exp:
            contract, em = exp
            return {"tipo": em.kind, "modelo": em, "contrato": contract, "delta": float(contract.get("umbral", M.DELTAS[0])),
                    "filtro_sma": bool(contract.get("filtro_sma20", True)), "origen": f"modelo aprobado en la práctica ({contract.get('dispositivo', '')})",
                    "version": contract.get("version_modelo"), "metricas": contract.get("metricas")}
        cached = self.models.get(symbol)
        if cached and not force and self.clock() - cached["creado"] < 7 * DAY_MS and cached["n"] <= len(fb["close"]):
            return cached
        r = M.train_local(fb, seed=42)
        out = {"tipo": r["elegido"], "modelo": r["modelo"], "escalador": r["escalador"], "delta": r["delta"]["delta"], "filtro_sma": True,
               "origen": r["origen"], "version": f"local-{day_str(self.clock())}", "creado": self.clock(), "n": len(fb["close"]),
               "metricas": {"experimentos": [{k: v for k, v in e.items() if k != "historial"} for e in r["experimentos"]], "particion": r["particion"],
                            "umbral": r["delta"], "TE": r["TE"]}}
        self.models[symbol] = out
        return out

    def forecast(self, mi: dict, fb: dict, i: int) -> float:
        if mi["tipo"] == "cero" or mi["modelo"] is None:
            return 0.0
        return float(M.predict_rows(mi["modelo"], mi.get("escalador"), fb, np.array([i]), mi.get("contrato"))[0])

    # ------------------------------------------------------------ riesgo
    def risk(self, a: dict, symbol: str, action: str, price: float, rules: dict, data_age_h: float, prices: dict) -> list[str]:
        r = []
        st = self.state()
        if action in ("comprar", "vender") and st != "activo":
            r.append(f"agente {st}: nuevas órdenes bloqueadas")
        if action == "comprar":
            if data_age_h > float(self.c("antiguedad_max_horas")):
                r.append(f"dato atrasado: {data_age_h:.1f} h > {self.c('antiguedad_max_horas')} h")
            eq = self.equity(a, prices)
            if a["day_start_equity"] and (eq / a["day_start_equity"] - 1) * 100 <= -float(self.c("perdida_diaria_max_pct")):
                r.append(f"pérdida diaria máxima alcanzada ({self.c('perdida_diaria_max_pct')} %)")
            if not rules.get("operable", True):
                r.append(f"{symbol} no está operable en la fuente")
        if action == "vender" and symbol not in a["positions"]:
            r.append("no hay posición que vender (sin ventas en corto)")
        return r

    def weight(self, symbol: str) -> float:
        """Fracción del límite de exposición asignada a un activo: inversa a su volatilidad (o reparto igual)."""
        syms = list(self.c("simbolos"))
        if symbol not in syms:
            syms.append(symbol)
        if self.c("dimensionado") == "volatilidad":
            try:
                return CX.vol_weights(self.db, self.c("fuente"), syms).get(symbol, 1 / len(syms))
            except Exception:  # noqa: BLE001
                pass
        return 1 / len(syms)

    def knowledge(self, symbol: str, source: str, velas: list[dict]) -> dict:
        """Información adicional para el LLM y la interfaz (solo historia cerrada)."""
        out = {"indicadores_ampliados": CX.extended(velas)}
        if self.c("contexto_mercado"):
            out["contexto_mercado"] = CX.market(self.db, source, list(self.c("simbolos")), self.fng.get())
            out["historial_modelo"] = CX.track_record(self.db, symbol)
        out["peso_cartera"] = round(self.weight(symbol), 4)
        return out

    def paper_fill(self, a: dict, symbol: str, action: str, price: float, rules: dict, prices: dict) -> dict:
        """Simulador Paper: respeta saldo, tamaño mínimo, precisión, costo y deslizamiento supuesto.
        Deslizamiento: slippage_bps en contra sobre el precio de referencia (supuesto documentado)."""
        fee_rate, slip = float(self.c("costo")), float(self.c("deslizamiento_bps")) / 10000
        if action == "comprar":
            px = price * (1 + slip)
            eq = self.equity(a, prices)
            share = self.weight(symbol)  # el límite de exposición se reparte entre los símbolos vigilados
            invested = sum(p["qty"] * prices.get(s, p["entry_price"]) for s, p in a["positions"].items())
            budget = min(a["cash"], eq * float(self.c("exposicion_max")) * share, eq * float(self.c("exposicion_max")) - invested)
            qty = floor_step(max(budget, 0) / (px * (1 + fee_rate)), rules["qty_step"])
            notional = qty * px
            if qty < rules["min_qty"] or notional < rules["min_notional"]:
                return {"status": "rechazada", "motivo": f"saldo insuficiente o por debajo del mínimo: {qty} < {rules['min_qty']} o {notional:.4f} < {rules['min_notional']} USDT",
                        "qty": qty, "price": px, "notional": notional, "fee": 0.0}
            fee = notional * fee_rate
            a["cash"] -= notional + fee
            a["positions"][symbol] = {"qty": qty, "entry_price": px, "entry_cost": notional + fee, "fecha": day_str(self.clock())}
            return {"status": "ejecutada", "motivo": "compra Paper", "qty": qty, "price": px, "notional": notional, "fee": fee}
        if action == "vender":
            p = a["positions"].pop(symbol)
            px = price * (1 - slip)
            notional = p["qty"] * px
            fee = notional * fee_rate
            a["cash"] += notional - fee
            return {"status": "ejecutada", "motivo": f"venta Paper · resultado {notional - fee - p['entry_cost']:+.4f}", "qty": p["qty"], "price": px,
                    "notional": notional, "fee": fee, "resultado": notional - fee - p["entry_cost"]}
        return {"status": "sin_orden", "motivo": "mantener"}

    # ------------------------------------------------------------ ciclo en vivo
    def cycle(self, symbol: str, source: str | None = None, actor: str = "programado", api_key: str | None = None) -> dict:
        source = source or self.c("fuente")
        symbol = symbol.upper().strip()
        with self.lock:
            if self.state() == "pausado" and actor == "programado":
                return {"estado": "pausado", "mensaje": "Agente en pausa: no toma nuevas decisiones"}
            try:
                d = self.get_data(symbol, source)
            except RateLimited as e:
                self.fail("datos", e, "límite de solicitudes de la API tras reintentos con espera creciente")
                return {"error": str(e)}
            except AgentDataError as e:
                self.fail("datos", e, "API sin respuesta o datos inválidos")
                return {"error": str(e)}
            velas, aud = d["velas"], d["auditoria"]
            fecha = velas[-1]["fecha"]
            prev = self.db.one("SELECT * FROM agent_cycles WHERE run_id=? AND source=? AND symbol=? AND fecha=?", (LIVE, source, symbol, fecha))
            if prev and prev["status"] in ("completado", "rechazado"):  # 'en_curso', 'error' o 'sin_llm' se reintentan (no hubo orden)
                if actor != "programado":
                    self.log("ciclo", "evento duplicado", f"{symbol} {fecha} ya procesado (ciclo #{prev['id']})", "no se vuelve a procesar", "sin órdenes nuevas")
                return {"duplicado": True, "ciclo": prev["id"], "mensaje": f"La vela {fecha} de {symbol} ya se procesó (ciclo #{prev['id']})"}
            if aud["antiguedad_horas"] > float(self.c("antiguedad_max_horas")):
                self.fail("datos", f"dato atrasado: la última vela cerrada de {symbol} tiene {aud['antiguedad_horas']} h", "la fuente no publica velas nuevas")
                return {"error": "dato atrasado"}
            cid = prev["id"] if prev else self.db.execute(
                "INSERT INTO agent_cycles(run_id,source,symbol,fecha,created_at,status) VALUES(?,?,?,?,?,?)",
                (LIVE, source, symbol, fecha, self.clock(), "en_curso")).lastrowid
            try:
                fb = M.build_features(velas)
                i = len(velas) - 1
                if not fb["valid_x"][i]:
                    raise M.ModelError(f"la última vela de {symbol} no tiene ventana completa (hueco o historia corta)")
                mi = self.get_model(symbol, fb)
                f = self.forecast(mi, fb, i)
                if not math.isfinite(f):
                    raise M.ModelError("pronóstico no finito")
            except M.ModelError as e:
                self.db.execute("UPDATE agent_cycles SET status='error', error=? WHERE id=?", (str(e), cid))
                self.fail("modelo", e, "ventanas insuficientes o formas incorrectas")
                return {"error": str(e)}
            ind = indicators(fb, i)
            P = TA.panel(velas)
            ind.update({"rsi_wilder": _fl(P["rsi"][i]), "macd_hist": _fl(P["macd_hist"][i]), "vwap20": _fl(P["vwap"][i]), "atr14": _fl(P["atr"][i])})
            try:
                ind.update(CX.extended(velas))
            except Exception:  # noqa: BLE001
                pass
            sma_ok = bool(fb["close"][i] > fb["sma20"][i])
            a = self.account()
            has = symbol in a["positions"]
            spread = None
            try:
                q = self.source_factory(source).price(symbol)
                ref = q["mid"]
                if q.get("bid") and q.get("ask"):
                    spread = (q["ask"] - q["bid"]) / ref
            except AgentDataError:
                ref = velas[-1]["close"]
            prices = {s: (ref if s == symbol else p["entry_price"]) for s, p in a["positions"].items()}
            prices[symbol] = ref
            prm = self.strategy_params()
            acfg = self.agent_cfg(symbol)
            sigma = acfg.get("sigma") or (float(fb["vol"][i]) if math.isfinite(fb["vol"][i]) else 0.03)
            know = {}
            try:
                know = self.knowledge(symbol, source, velas)
            except Exception as e:  # noqa: BLE001  (la información extra nunca bloquea el ciclo)
                self.log("contexto", type(e).__name__, str(e)[:200], "ciclo sin contexto ampliado", "sin efecto en el riesgo")
            votes = {"tecnico": AG.technical(P, i), "cuantitativo": AG.quantitative(f, sigma, acfg.get("calibracion")),
                     "sentimiento": AG.sentiment(know.get("contexto_mercado"))}
            wst = self.weights()
            thr_b, thr_s = acfg.get("umbral_compra", prm.umbral_compra), acfg.get("umbral_venta", prm.umbral_venta)
            coord = AG.coordinate(votes, wst["pesos"], has, thr_b, thr_s)
            eq0 = self.equity(a, prices)
            plan, exit_info, notes = None, None, []
            model_action = "mantener"
            if has:
                pos = a["positions"][symbol]
                self._ensure_bracket(pos, P, prm, velas)
                after = [v for v in velas if v["fecha"] >= pos["fecha"]]
                held = len(after)
                for k, v in enumerate(after):  # cada vela cerrada desde la entrada, en orden
                    last = k == len(after) - 1
                    ex = SG.check_exit(pos, v["open"], v["high"], v["low"], v["close"], last and coord["accion"] == "vender", k + 1 if last else 0, prm)
                    if ex and (ex[1] is not None or last):
                        exit_info = {"motivo": ex[0], "precio_ref": ex[1] if ex[1] is not None else ref, "vela": v["fecha"]}
                        break
                if exit_info:
                    model_action = "vender"
            elif coord["accion"] == "comprar":
                rsi = P["rsi"][i]
                if math.isfinite(rsi) and rsi >= prm.rsi_max:
                    notes.append(f"confirmación fallida: RSI {rsi:.1f} ≥ {prm.rsi_max}")
                else:
                    cap = eq0 * float(self.c("exposicion_max")) * self.weight(symbol)
                    plan = SG.plan_entry(ref, float(P["atr"][i]), eq0, a["cash"], cap, self.trade_history(), prm, qty_step=d["reglas"]["qty_step"])
                    if plan["ok"] or plan.get("motivo") == "sin efectivo o presupuesto para la orden":
                        model_action = "comprar"  # sin efectivo: la orden se registra como RECHAZADA por saldo
                    else:
                        notes.append(plan["motivo"])
            llm_info, prop, rej = None, None, None
            needs_review = model_action == "comprar" or (model_action == "vender" and exit_info and exit_info["motivo"] == "señal contraria")
            if self.c("usar_llm") and needs_review:
                ctx = {"simbolo": symbol, "fecha_vela": fecha, "fuente": SOURCES[source]["nombre"], "propuesta_del_coordinador": model_action,
                       "probabilidad_combinada": round(coord["p"], 4), "formula": coord["formula"], "acuerdos": coord["acuerdos"], "conflictos": coord["conflictos"],
                       "votos": {k: {"p": round(v["p"], 4), "evidencia": v["evidencia"]} for k, v in votes.items()},
                       "plan": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in (plan or {}).items() if k in ("precio_entrada", "sl", "tp", "rr_neto", "acierto_equilibrio", "riesgo_frac", "notional")},
                       "salida": exit_info, "hay_posicion": has, "indicadores": ind,
                       **{k: v for k, v in know.items() if k in ("contexto_mercado", "historial_modelo")}}
                try:
                    llm_info = LL.review(self.gw, api_key if api_key is not None else self.gw.key, ctx, timeout=float(self.c("llm_timeout_s") or 60))
                except AuthError as e:
                    self.db.execute("UPDATE agent_cycles SET status='error', error=? WHERE id=?", (str(e), cid))
                    self.log("llm", "clave incorrecta", str(e), "consulta rechazada por la pasarela", "sin consulta ni órdenes")
                    return {"error": str(e)}
                except LLMError as e:
                    if self.c("llm_obligatorio") and model_action == "comprar":
                        self.db.execute("UPDATE agent_cycles SET status='sin_llm', error=?, pronostico=?, delta=?, propuesta_modelo=? WHERE id=?",
                                        (str(e), f, mi["delta"], model_action, cid))
                        self.fail("llm", e, "Ollama detenido o sin respuesta: abstención (sin entrada)")
                        return {"error": str(e)}
                    llm_info = {"error": str(e), "respaldo": "decisión determinista del coordinador"}
                    ST.record_error(self.db, "agente:llm", "agente", f"{e} — respaldo determinista del coordinador")
                    self.log("llm", "Ollama no disponible", str(e), "respaldo determinista: decide el coordinador", f"ciclo #{cid}")
                if llm_info and "crudo" in llm_info:
                    prop, rej = LL.validate_review(llm_info["crudo"], symbol, fecha)
                    if rej:
                        self.log("llm", "respuesta rechazada", rej, "se toma como VETO (sin orden)", f"respuesta cruda guardada en el ciclo #{cid}")
                    if llm_info.get("filtrados"):
                        self.log("llm", "datos filtrados", f"{len(llm_info['filtrados'])} texto(s) con forma de instrucción", "reemplazados antes de enviar al LLM", f"ciclo #{cid}")
            llm_ok = bool(llm_info and "crudo" in llm_info)
            action = model_action
            if needs_review and llm_ok and (rej or (prop and prop["decision"] == "vetar")):
                action = "mantener"
                notes.append("vetado por el LLM" if prop else f"respuesta del LLM inválida: {rej}")
            blocks = self.risk(a, symbol, action, ref, d["reglas"], aud["antiguedad_horas"], prices)
            if action == "comprar":
                blocks += self.portfolio_limits(a, eq0)
            final = "mantener" if blocks else action
            fill = {"status": "sin_orden", "motivo": "; ".join(blocks + notes) or "mantener"}
            if final == "comprar":
                fill = self.paper_buy(a, symbol, plan, prm, votes, d["reglas"])
                if fill["status"] == "rechazada":
                    blocks.append(fill["motivo"])
                    self.log("paper", "orden rechazada", fill["motivo"], "no se compra", "efectivo sin cambios")
            elif final == "vender":
                fill = self.paper_sell(a, symbol, exit_info["precio_ref"], exit_info["motivo"], prm)
            eq = self.equity(a, prices)
            today = day_str(self.clock())
            if a["day"] != today:
                a["day"], a["day_start_equity"] = today, eq
            a["peak"] = max(float(ST.get(self.db, "agente_pico", "") or a["initial"]), eq)
            decision = {"version": 5, "votos": votes, "coordinador": coord, "pesos": wst, "plan": plan, "salida": exit_info, "notas": notes,
                        "llm": {"prompt_version": LL.PROMPT_VERSION, "prompt_hash": LL.PROMPT_HASH, "revision": prop, "rechazo": rej,
                                "consultado": needs_review and bool(self.c("usar_llm"))},
                        "riesgo": blocks, "spread_medido": spread, "deslizamiento_supuesto": prm.medio_spread + prm.deslizamiento,
                        "parametros": {k: getattr(prm, k) for k in ("atr_sl", "atr_tp", "max_dias", "comision", "umbral_compra", "umbral_venta")}}
            with self.db.transaction():
                oid = None
                if fill["status"] in ("ejecutada", "rechazada"):
                    oid = self.db.execute("INSERT INTO agent_orders(cycle_id,run_id,symbol,side,qty,price,notional,fee,status,motivo,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                          (cid, LIVE, symbol, "BUY" if final == "comprar" else "SELL", fill.get("qty"), fill.get("price"), fill.get("notional"),
                                           fill.get("fee"), fill["status"], fill["motivo"], self.clock())).lastrowid
                self.db.execute("UPDATE agent_account SET cash=?, positions=?, day=?, day_start_equity=?, updated_at=? WHERE run_id=?",
                                (a["cash"], dumps(a["positions"]), a["day"], a["day_start_equity"], self.clock(), LIVE))
                ST.set_(self.db, "agente_pico", str(a["peak"]), "agente")
                self.db.execute("INSERT OR REPLACE INTO agent_equity(run_id,ts,fecha,equity,cash) VALUES(?,?,?,?,?)", (LIVE, self.clock(), fecha, eq, a["cash"]))
                legacy = {"accion": prop["decision"], "justificacion": prop["razon"], "confianza": prop["confianza"]} if prop else None
                self.db.execute("UPDATE agent_cycles SET status=?, pronostico=?, delta=?, filtro_sma=?, indicadores=?, propuesta_modelo=?, llm=?, propuesta_llm=?, rechazo=?, "
                                "riesgo=?, accion_final=?, orden_id=?, patrimonio=?, latencia_ms=?, modelo=?, decision=?, error=NULL WHERE id=?",
                                ("completado" if fill["status"] != "rechazada" else "rechazado", f, mi["delta"], int(sma_ok), dumps(ind), model_action,
                                 dumps(llm_info) if llm_info else None, dumps(legacy) if legacy else None, rej, dumps(blocks + notes),
                                 final if fill["status"] != "rechazada" else "mantener", oid, eq, (llm_info or {}).get("latencia_ms"),
                                 dumps({"tipo": mi["tipo"], "origen": mi["origen"], "version": mi.get("version")}), dumps(decision), cid))
                self.audit_append("decision", f"ciclo:{cid}", {"simbolo": symbol, "vela": fecha, "p": coord["p"], "propuesta": model_action, "llm": prop, "rechazo": rej,
                                                               "riesgo": blocks, "final": final, "orden": oid, "plan": plan and {k: plan.get(k) for k in ("sl", "tp", "qty", "precio_entrada")},
                                                               "salida": exit_info})
            ST.set_(self.db, "agente_fallos", "0", "agente")
            ST.auto_resolve(self.db, "agente:datos")
            if llm_ok:
                ST.auto_resolve(self.db, "agente:llm")
            return {"ciclo": cid, "fecha": fecha, "pronostico": f, "probabilidad": coord["p"], "propuesta_modelo": model_action, "propuesta_llm": prop, "rechazo": rej,
                    "riesgo": blocks, "accion": final if fill["status"] != "rechazada" else "mantener", "orden": fill, "patrimonio": eq, "plan": plan, "salida": exit_info}

    # ------------------------------------------------------------ v5: estrategia, agentes, pesos, límites y bitácora encadenada
    def strategy_params(self) -> SG.Params:
        f = self.data_dir / "agente_estrategia.json"
        base = SG.Params()
        try:
            d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            base = SG.Params(**{k: v for k, v in (d.get("parametros") or {}).items() if k in base.dict()})
        except Exception:  # noqa: BLE001
            pass
        return base

    def agent_cfg(self, symbol: str) -> dict:
        f = M.models_dir(self.data_dir, symbol) / "agentes.json"
        try:
            return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except Exception:  # noqa: BLE001
            return {}

    def weights(self) -> dict:
        raw = ST.get(self.db, "agente_pesos", "")
        if raw:
            try:
                return json.loads(raw)
            except ValueError:
                pass
        ws = [self.agent_cfg(s).get("pesos") for s in self.c("simbolos")]
        ws = [w for w in ws if w]
        if ws:
            avg = {a: float(np.mean([w.get(a, 1 / 3) for w in ws])) for a in AG.AGENTS}
            tot = sum(avg.values())
            return {"pesos": {a: v / tot for a, v in avg.items()}, "acierto": {a: 0.5 for a in AG.AGENTS}, "operaciones": 0, "origen": "promedio de la calibración en VA"}
        return {"pesos": dict(AG.DEFAULT_WEIGHTS), "acierto": {a: 0.5 for a in AG.AGENTS}, "operaciones": 0, "origen": "iguales"}

    def trade_history(self) -> dict:
        rows = self.db.query("SELECT motivo FROM agent_orders WHERE run_id=? AND side='SELL' AND status='ejecutada'", (LIVE,))
        return {"n": len(rows), "ganadoras": sum(1 for r in rows if "resultado +" in (r["motivo"] or ""))}

    def _ensure_bracket(self, pos: dict, P: dict, prm: SG.Params, velas: list[dict]):
        """Posiciones abiertas antes de la v5 reciben su SL/TP con el ATR del día de entrada."""
        if pos.get("sl") and pos.get("tp"):
            return
        k = next((j for j, v in enumerate(velas) if v["fecha"] >= pos["fecha"]), len(velas) - 1)
        atr = P["atr"][max(0, k - 1)]
        if not math.isfinite(atr):
            atr = pos["entry_price"] * 0.05
        pos.update(sl=pos["entry_price"] - prm.atr_sl * atr, tp=pos["entry_price"] + prm.atr_tp * atr, max_dias=prm.max_dias, precio_entrada=pos["entry_price"],
                   precio_ref=pos["entry_price"], riesgo_usdt=pos["qty"] * prm.atr_sl * atr, bracket="asignado al migrar a la v5")

    def portfolio_limits(self, a: dict, eq: float) -> list[str]:
        r = []
        if len(a["positions"]) >= int(self.c("max_posiciones") or 6):
            r.append(f"máximo de posiciones abiertas ({self.c('max_posiciones')})")
        sells = self.db.query("SELECT motivo FROM agent_orders WHERE run_id=? AND side='SELL' AND status='ejecutada' ORDER BY id DESC LIMIT ?",
                              (LIVE, int(self.c("racha_perdidas_max") or 3)))
        if len(sells) >= int(self.c("racha_perdidas_max") or 3) and all("resultado -" in (s["motivo"] or "") for s in sells) \
                and ST.get(self.db, "agente_racha_rearmada", "0") != str(len(self.db.query("SELECT id FROM agent_orders WHERE run_id=? AND side='SELL'", (LIVE,)))):
            r.append(f"racha de {self.c('racha_perdidas_max')} pérdidas seguidas: entradas bloqueadas hasta rearmar")
        pk = ST.get(self.db, "agente_pico", "")  # el máximo se registra desde el primer ciclo con la v5
        peak = float(pk) if pk else 0.0
        dd = (eq / peak - 1) * 100 if peak else 0
        if dd <= -float(self.c("drawdown_max_pct") or 10):
            r.append(f"drawdown {dd:.1f} % ≤ −{self.c('drawdown_max_pct')} %: kill switch")
            if self.state() == "activo":
                self.set_state("detenido", "riesgo", f"kill switch automático por drawdown {dd:.1f} %")
                ST.set_(self.db, "agente_kill_switch", "1", "riesgo")
        return r

    def rearm(self, actor: str, confirmation: str) -> dict:
        if confirmation != "REARMAR":
            raise AgentError("Escribe REARMAR para rearmar el agente tras el kill switch o la racha de pérdidas")
        n = len(self.db.query("SELECT id FROM agent_orders WHERE run_id=? AND side='SELL'", (LIVE,)))
        ST.set_(self.db, "agente_racha_rearmada", str(n), actor)
        ST.set_(self.db, "agente_kill_switch", "0", actor)
        a = self.account()
        ST.set_(self.db, "agente_pico", str(self.equity(a, {})), actor)
        self.set_state("activo", actor, "rearmado manualmente")
        self.audit_append("rearmar", actor, {"operaciones_cerradas": n})
        return {"ok": True, "estado": self.state()}

    def paper_buy(self, a: dict, symbol: str, plan: dict, prm: SG.Params, votes: dict, rules: dict | None = None) -> dict:
        qty, px = plan.get("qty") or 0.0, plan["precio_entrada"]
        notional = qty * px
        fee = notional * prm.comision
        rules = rules or {}
        if qty <= 0 or notional + fee > a["cash"] + 1e-9 or qty < rules.get("min_qty", 0) or notional < rules.get("min_notional", 0):
            return {"status": "rechazada", "motivo": f"saldo insuficiente o por debajo del mínimo: {notional:.4f} USDT (mínimo {rules.get('min_notional', 0)}), efectivo {a['cash']:.2f}",
                    "qty": qty, "price": px, "notional": notional, "fee": 0.0}
        a["cash"] -= notional + fee
        a["positions"][symbol] = {"qty": qty, "entry_price": px, "entry_cost": notional + fee, "fecha": day_str(self.clock()), "sl": plan["sl"], "tp": plan["tp"],
                                  "max_dias": plan["max_dias"], "precio_entrada": px, "precio_ref": plan["precio_ref"], "riesgo_usdt": plan["riesgo_usdt"],
                                  "votos": {k: v["p"] for k, v in votes.items()}}
        return {"status": "ejecutada", "motivo": f"compra Paper · SL {plan['sl']:.6g} · TP {plan['tp']:.6g} · riesgo {plan['riesgo_frac'] * 100:.2f} %",
                "qty": qty, "price": px, "notional": notional, "fee": fee}

    def paper_sell(self, a: dict, symbol: str, ref_px: float, motivo: str, prm: SG.Params) -> dict:
        p = a["positions"].pop(symbol)
        px = SG.fill_price(ref_px, "SELL", prm)
        notional = p["qty"] * px
        fee = notional * prm.comision
        a["cash"] += notional - fee
        res = notional - fee - p["entry_cost"]
        if p.get("votos"):
            ws = AG.update_weights(self.weights(), p["votos"], res)
            ws["origen"] = "ajustados con el PnL real de la cuenta Paper"
            ST.set_(self.db, "agente_pesos", dumps(ws), "agente")
            self.db.execute("INSERT INTO agent_weights(ts,simbolo,resultado,votos,pesos) VALUES(?,?,?,?,?)", (self.clock(), symbol, res, dumps(p["votos"]), dumps(ws)))
        return {"status": "ejecutada", "motivo": f"venta Paper ({motivo}) · resultado {res:+.4f}", "qty": p["qty"], "price": px, "notional": notional, "fee": fee, "resultado": res}

    def audit_append(self, tipo: str, ref: str, payload: dict):
        """Bitácora inmutable: cada registro guarda el hash del anterior (cadena SHA-256)."""
        prev = self.db.one("SELECT hash FROM agent_audit ORDER BY id DESC LIMIT 1")
        ph = prev["hash"] if prev else "0" * 64
        ts = self.clock()
        body = dumps(payload)
        h = hashlib.sha256(f"{ph}|{ts}|{tipo}|{ref}|{body}".encode()).hexdigest()
        self.db.execute("INSERT INTO agent_audit(ts,tipo,ref,payload,prev_hash,hash) VALUES(?,?,?,?,?,?)", (ts, tipo, ref, body, ph, h))

    def audit_verify(self) -> dict:
        ph, n = "0" * 64, 0
        for r in self.db.query("SELECT * FROM agent_audit ORDER BY id"):
            h = hashlib.sha256(f"{ph}|{r['ts']}|{r['tipo']}|{r['ref']}|{r['payload']}".encode()).hexdigest()
            if r["prev_hash"] != ph or r["hash"] != h:
                return {"ok": False, "registros": n, "roto_en": r["id"], "mensaje": f"La cadena se rompe en el registro #{r['id']}: fue modificado o borrado"}
            ph, n = h, n + 1
        return {"ok": True, "registros": n, "ultimo_hash": ph, "mensaje": f"Cadena íntegra: {n} registros verificados"}

    def liquidate(self, actor: str) -> dict:
        """Acción EXPLÍCITA y separada de 'detener': vende en Paper todas las posiciones al precio actual."""
        with self.lock:
            a = self.account()
            done = []
            for sym in list(a["positions"]):
                src = self.source_factory(self.c("fuente"))
                try:
                    px = src.price(sym)["mid"]
                    rules = src.rules(sym)
                except AgentDataError as e:
                    self.log("liquidar", e, "sin precio", "posición no liquidada", sym)
                    continue
                fill = self.paper_fill(a, sym, "vender", px, rules, {sym: px})
                self.db.execute("INSERT INTO agent_orders(cycle_id,run_id,symbol,side,qty,price,notional,fee,status,motivo,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                (None, LIVE, sym, "SELL", fill["qty"], fill["price"], fill["notional"], fill["fee"], fill["status"], "liquidación manual", self.clock()))
                done.append(sym)
            self.db.execute("UPDATE agent_account SET cash=?, positions=?, updated_at=? WHERE run_id=?", (a["cash"], dumps(a["positions"]), self.clock(), LIVE))
            ST.audit(self.db, actor, "agente_liquidar", {"simbolos": done})
            return {"liquidadas": done, "efectivo": a["cash"]}

    # ------------------------------------------------------------ bucle programado
    def tick(self):
        self.last_tick = self.clock()
        if self.state() != "activo":
            return
        expected = day_str(self.clock() - DAY_MS)  # última vela diaria que ya debería estar cerrada (UTC)
        for sym in self.c("simbolos"):
            done = self.db.one("SELECT 1 FROM agent_cycles WHERE run_id=? AND source=? AND symbol=? AND fecha>=? AND status IN ('completado','rechazado')",
                               (LIVE, self.c("fuente"), sym, expected))
            if done:
                continue  # esa vela ya se procesó: no se vuelve a descargar ni a decidir
            pr = self._practice
            if pr.get("estado") == "en curso" and sym in pr.get("simbolos", []) and sym not in pr.get("hechos", []) \
                    and sym not in [x["simbolo"] for x in pr.get("fallidos", [])]:
                continue  # se espera a que la práctica apruebe el modelo de este activo
            try:
                self.cycle(sym)
            except Exception as e:  # noqa: BLE001 - se registra y se pausa; nunca se oculta
                self.fail("ciclo", f"{type(e).__name__}: {e}", traceback.format_exc(limit=2)[-300:])

    def ensure_llm_model(self):
        """Si Ollama está instalado pero falta el modelo configurado, lo descarga una vez en segundo plano."""
        if not (self.c("usar_llm") and self.c("descargar_modelo_llm")) or getattr(self, "_pulling", False):
            return
        if time.time() < getattr(self, "_pull_retry_at", 0):
            return
        st = self.gw.status()
        if not st.get("disponible") or st.get("modelo_instalado"):
            return
        self._pulling = True

        def run():
            try:
                self.log("llm", "—", f"falta el modelo {self.gw.model} en Ollama", "descargándolo en el Ollama local", "esperando")
                out = self.gw.pull_model()
                self.log("llm", "—", f"modelo {out.get('modelo')} descargado", "el agente ya puede consultar al LLM local", "ok")
                self.write_report()
            except Exception as e:  # noqa: BLE001
                self.log("llm", type(e).__name__, str(e), "no se pudo descargar el modelo", "se reintentará en 30 minutos")
                self._pull_retry_at = time.time() + 1800
            finally:
                self._pulling = False
        threading.Thread(target=run, daemon=True, name="agente-ollama-pull").start()

    def write_report(self):
        """Resumen en disco (data/reportes/estado_agente.json) para revisar resultados sin abrir el navegador."""
        try:
            s = self.summary()
            prac = {}
            for r in self.db.query("SELECT id, symbol, created_at, data FROM agent_reports WHERE kind='practica' ORDER BY id"):
                d = json.loads(r["data"])
                prac[r["symbol"]] = {"informe": r["id"], "fecha": r["created_at"], "particion": d.get("particion"),
                                     "configuracion_congelada": d.get("configuracion_congelada"), "metricas_finales": d.get("metricas_finales"),
                                     "simulacion_TE": {k: v for k, v in (d.get("simulacion_TE") or {}).items() if k != "curvas"},
                                     "pronostico_futuro": d.get("pronostico_futuro"), "respuesta": d.get("respuesta_pregunta"),
                                     "mejor_en_va_incluyendo_cero": (d.get("cap11") or {}).get("mejor_en_va_incluyendo_cero"),
                                     "cap8": {k: {kk: vv for kk, vv in v.items() if kk != "configuraciones"} for k, v in ((d.get("cap8") or {}).get("mejores") or {}).items()},
                                     "auditoria": {k: (d.get("auditoria") or {}).get(k) for k in ("fuente", "filas_validas", "desde", "hasta", "duplicadas_eliminadas", "dias_faltantes", "antiguedad_horas")},
                                     "segundos": d.get("segundos")}
            rep = {}
            for r in self.db.query("SELECT id, symbol, created_at, data FROM agent_reports WHERE kind='replay' ORDER BY id"):
                d = json.loads(r["data"])
                for k in ("sin_llm", "con_llm", "comprar_y_mantener"):
                    if isinstance(d.get(k), dict):
                        d[k].pop("curva", None)
                rep[r["symbol"]] = {"informe": r["id"], "fecha": r["created_at"], **d}
            out = {"generado": self.clock(), "agente": {k: v for k, v in s.items() if k not in ("curva",)}, "curva": s["curva"][-500:],
                   "llm": self.gw.status(), "practica": prac, "replay": rep}
            d = self.data_dir / "reportes"
            d.mkdir(exist_ok=True)
            tmp = d / "estado_agente.json.tmp"
            tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            tmp.replace(d / "estado_agente.json")
        except Exception as e:  # noqa: BLE001
            self.log("reporte", type(e).__name__, str(e), "no se escribió el resumen en disco", "—")

    def maybe_replays(self):
        """Lanza (en segundo plano) las comparaciones que falten: activos sin replay, o con replay sin LLM
        cuando el LLM ya está disponible para los activos de `replay_llm_simbolos`."""
        if not self.c("replay_automatico") or self._replay.get("estado") == "en curso" or self._practice.get("estado") == "en curso":
            return
        llm_ok = bool(self.c("usar_llm") and self.gw.status().get("modelo_instalado"))
        latest = {}
        for r in self.db.query("SELECT symbol, data FROM agent_reports WHERE kind='replay' ORDER BY id"):
            latest[r["symbol"]] = json.loads(r["data"])
        need = [s for s in self.c("simbolos") if s not in latest or int(latest[s].get("version_replay", 1)) < 2 or
                (llm_ok and s in (self.c("replay_llm_simbolos") or []) and "error" in (latest[s].get("con_llm") or {"error": 1}))]
        if not need:
            return
        self._replay = {"estado": "en curso", "progreso": "preparando", "inicio": self.clock()}

        def run():
            for s in need:
                try:
                    self._replay.update(progreso=s)
                    self.replay(s, with_llm=llm_ok and s in (self.c("replay_llm_simbolos") or []),
                                progress=lambda m, s=s: self._replay.update(progreso=f"{s}: {m}"))
                except Exception as e:  # noqa: BLE001
                    self.log("replay", type(e).__name__, f"{s}: {e}", "replay omitido", "sin efecto en la cuenta en vivo")
            self._replay = {"estado": "terminado", "fin": self.clock()}
            self.write_report()
        threading.Thread(target=run, daemon=True, name="agente-replays").start()

    def auto_replays(self):
        """Comparación histórica de cada activo: sin LLM para todos; con LLM para los de `replay_llm_simbolos`."""
        llm_ok = bool(self.c("usar_llm") and self.gw.status().get("modelo_instalado"))
        for s in self.c("simbolos"):
            try:
                self._replay = {"estado": "en curso", "progreso": f"{s}", "inicio": self.clock()}
                self.replay(s, with_llm=llm_ok and s in (self.c("replay_llm_simbolos") or []),
                            progress=lambda m, s=s: self._replay.update(progreso=f"{s}: {m}"))
            except Exception as e:  # noqa: BLE001
                self.log("replay", type(e).__name__, f"{s}: {e}", "replay omitido", "sin efecto en la cuenta en vivo")
        self._replay = {"estado": "terminado", "fin": self.clock()}
        self.write_report()

    def start_thread(self):
        if self._thread and self._thread.is_alive():
            return
        if self.c("autoarranque") and self.state() == "detenido" and ST.get(self.db, "agente_detencion_manual", "0") != "1":
            self.set_state("activo", "autoarranque", "agent.autoarranque = true en la configuración")
        if self.c("practica_automatica"):
            from .practice import PRACTICE_VERSION

            def needs(s):
                f = M.models_dir(self.data_dir, s) / "contrato.json"
                try:
                    return int(json.loads(f.read_text(encoding="utf-8")).get("version_practica", 1)) < PRACTICE_VERSION
                except (OSError, ValueError):
                    return True
            pending = [s for s in self.c("simbolos") if needs(s)]
            if pending:
                self.practice_async(pending)

        def loop():
            while not self._stop_evt.is_set():
                try:
                    self.tick()
                except Exception as e:  # noqa: BLE001
                    self.log("bucle", e, "excepción no prevista", "se reintenta en el siguiente ciclo", "—")
                try:
                    self.ensure_llm_model()
                    self.maybe_replays()
                except Exception:  # noqa: BLE001
                    pass
                self.write_report()
                self._stop_evt.wait(max(60, int(self.c("minutos_entre_revisiones")) * 60))

        self._thread = threading.Thread(target=loop, name="agente", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------ análisis de cualquier activo
    def analyze(self, symbol: str, source: str | None = None, with_llm: bool = True) -> dict:
        source = source or self.c("fuente")
        symbol = symbol.upper().strip().replace("/", "").replace("_", "").replace("-", "")
        if not symbol.isalnum() or len(symbol) > 20:
            raise AgentError("Símbolo inválido")
        d = self.get_data(symbol, source)
        velas = d["velas"]
        fb = M.build_features(velas)
        i = len(velas) - 1
        mi = self.get_model(symbol, fb, force=True)
        f = self.forecast(mi, fb, i) if fb["valid_x"][i] else None
        ind = indicators(fb, i)
        sma_ok = bool(fb["close"][i] > fb["sma20"][i])
        sig = f is not None and f > mi["delta"] and (sma_ok or not mi["filtro_sma"])
        r = fb["close"][1:] / fb["close"][:-1] - 1
        rep = {"simbolo": symbol, "fuente": SOURCES[source]["nombre"], "generado": self.clock(), "auditoria": d["auditoria"], "reglas": d["reglas"],
               "modelo": {"tipo": mi["tipo"], "origen": mi["origen"], "version": mi.get("version"), "umbral": mi["delta"], "metricas": mi.get("metricas")},
               "pronostico": {"fecha_corte": velas[-1]["fecha"], "proximo_periodo": day_str(velas[-1]["open_time"] + DAY_MS), "rendimiento_estimado": f,
                              "senal": "comprar" if sig else "efectivo", "real": None},
               "indicadores": ind, "cierre_sobre_sma20": sma_ok,
               "estadisticas": {"observaciones": len(velas), "rend_medio_diario_pct": float(r.mean() * 100), "vol_diaria_pct": float(r.std(ddof=1) * 100),
                                "max_caida_historica_pct": float(((fb["close"] / np.maximum.accumulate(fb["close"])) - 1).min() * 100),
                                "rend_30d_pct": float((fb["close"][-1] / fb["close"][-31] - 1) * 100) if len(velas) > 31 else None,
                                "rend_365d_pct": float((fb["close"][-1] / fb["close"][-366] - 1) * 100) if len(velas) > 366 else None},
               "serie": [{"fecha": v["fecha"], "cierre": v["close"]} for v in velas[-365:]], "llm": None}
        try:
            rep["conocimiento"] = self.knowledge(symbol, source, velas)
        except Exception as e:  # noqa: BLE001
            rep["conocimiento"] = {"error": str(e)[:200]}
        if with_llm and self.c("usar_llm"):
            ctx = {"simbolo": symbol, "fecha_vela": velas[-1]["fecha"], "pronostico_rendimiento_dia_siguiente": f, "umbral_delta": mi["delta"],
                   "cierre_sobre_sma20": sma_ok, "propuesta_del_modelo_sin_llm": "comprar" if sig else "mantener", "hay_posicion": False, "indicadores": ind,
                   **{k: v for k, v in rep["conocimiento"].items() if k != "error"}}
            try:
                out = self.gw.propose(self.gw.key, ctx)
                prop, rej = validate_proposal(out["crudo"], symbol, velas[-1]["fecha"], False)
                rep["llm"] = {"propuesta": prop, "rechazo": rej, "latencia_ms": out["latencia_ms"], "modelo": out["modelo"]}
            except LLMError as e:
                rep["llm"] = {"error": str(e)}
        self.db.execute("INSERT INTO agent_reports(kind,symbol,source,created_at,data) VALUES(?,?,?,?,?)", ("analisis", symbol, source, self.clock(), dumps(rep)))
        return rep

    # ------------------------------------------------------------ comparación (replay)
    def replay(self, symbol: str | None = None, source: str | None = None, days: int | None = None, with_llm: bool = True, progress=None) -> dict:
        """REPLAY histórico (identificado como tal, separado de la conexión actual): mismo periodo y costos para
        modelo sin LLM, agente con LLM y comprar y mantener. Periodo = TE del modelo local (o los últimos N días)."""
        symbol = (symbol or self.c("simbolos")[0]).upper()
        source = source or self.c("fuente")
        d = self.get_data(symbol, source)
        fb = M.build_features(d["velas"])
        mi = self.get_model(symbol, fb)
        sp = M.split_by_target(fb)
        idx = sp["idx"]["TE"] if not days else np.where(fb["valid_x"] & fb["valid_y"])[0][-int(days):]
        fc = np.array([self.forecast(mi, fb, int(i)) for i in idx])
        cap, cost = float(self.c("capital")), float(self.c("costo"))
        sin = M.simulate(fb, idx, fc, mi["delta"], cap, cost, use_filter=mi["filtro_sma"])
        bh = M.buy_and_hold(fb, idx, cap, cost)
        res = {"version_replay": 2, "tipo": "REPLAY histórico (no son decisiones en vivo)", "simbolo": symbol, "fuente": SOURCES[source]["nombre"],
               "periodo": {"desde": fb["fechas"][idx[0] + 1], "hasta": fb["fechas"][idx[-1] + 1], "dias": int(len(idx))}, "costo": cost, "capital": cap,
               "modelo": {"tipo": mi["tipo"], "origen": mi["origen"], "umbral": mi["delta"]}}
        strip = lambda s: {k: v for k, v in s.items() if k not in ("filas",)}
        res["sin_llm"], res["comprar_y_mantener"] = strip(sin), strip(bh)
        res["sin_llm"]["pnl_usdt"] = sin["patrimonio_final"] - cap
        res["comprar_y_mantener"]["pnl_usdt"] = bh["patrimonio_final"] - cap
        if with_llm and self.c("usar_llm"):
            pos, lat, rejected, actions = False, [], 0, []
            for k, i in enumerate(idx):
                sma_ok = bool(fb["close"][i] > fb["sma20"][i])
                sig = fc[k] > mi["delta"] and (sma_ok or not mi["filtro_sma"])
                mact = "comprar" if sig and not pos else "vender" if pos and not sig else "mantener"
                ctx = {"simbolo": symbol, "fecha_vela": fb["fechas"][i], "pronostico_rendimiento_dia_siguiente": round(float(fc[k]), 6),
                       "umbral_delta": mi["delta"], "cierre_sobre_sma20": sma_ok, "propuesta_del_modelo_sin_llm": mact, "hay_posicion": pos,
                       "indicadores": indicators(fb, int(i))}
                try:
                    out = self.gw.propose(self.gw.key, ctx)
                except LLMError as e:
                    res["con_llm"] = {"error": f"Replay con LLM interrumpido en {fb['fechas'][i]}: {e}"}
                    break
                lat.append(out["latencia_ms"])
                prop, rej = validate_proposal(out["crudo"], symbol, fb["fechas"][i], pos)
                a = prop["accion"] if prop else "mantener"
                rejected += bool(rej)
                pos = True if a == "comprar" else False if a == "vender" else pos
                actions.append(1.0 if pos else -1.0)
                if progress:
                    progress(f"replay con LLM {k + 1}/{len(idx)}")
            else:
                s = M.simulate(fb, idx, np.array(actions), 0.0, cap, cost, use_filter=False)
                res["con_llm"] = {**strip(s), "pnl_usdt": s["patrimonio_final"] - cap, "latencia_media_ms": float(np.mean(lat)) if lat else None, "acciones_rechazadas": rejected,
                                  "modelo_llm": self.gw.model}
        elif not self.c("usar_llm"):
            res["con_llm"] = {"error": "LLM desactivado en la configuración (usar_llm = false)"}
        elif symbol not in (self.c("replay_llm_simbolos") or []) and not with_llm:
            res["con_llm"] = {"error": "Replay con LLM no solicitado para este activo (ver replay_llm_simbolos)"}
        else:
            st = self.gw.status()
            why = st.get("motivo") or ("Ollama no responde" if not st.get("disponible") else "el modelo del LLM no está listo")
            res["con_llm"] = {"error": f"Pendiente: {why}. Se repetirá solo cuando el modelo esté instalado"}
        self.db.execute("INSERT INTO agent_reports(kind,symbol,source,created_at,data) VALUES(?,?,?,?,?)", ("replay", symbol, source, self.clock(), dumps(res)))
        return res

    def replay_async(self, **kw):
        if self._replay.get("estado") == "en curso":
            raise AgentError("Ya hay un replay en curso")
        self._replay = {"estado": "en curso", "progreso": "iniciando", "inicio": self.clock()}

        def run():
            try:
                r = self.replay(progress=lambda m: self._replay.update(progreso=m), **kw)
                self._replay = {"estado": "terminado", "resultado_id": self.db.scalar("SELECT MAX(id) FROM agent_reports WHERE kind='replay'"), "fin": self.clock()}
            except Exception as e:  # noqa: BLE001
                self._replay = {"estado": "fallido", "error": f"{type(e).__name__}: {e}"}
                self.log("replay", e, "fallo durante el replay", "replay detenido", "sin efecto en la cuenta en vivo")
        threading.Thread(target=run, daemon=True, name="agente-replay").start()
        return self._replay

    # ------------------------------------------------------------ práctica (capítulos 7–11)
    def practice(self, symbol: str, source: str | None = None, progress=None, quick: bool = False) -> dict:
        from .practice import Practice
        source = source or self.c("fuente")
        symbol = symbol.upper().strip()
        src = self.source_factory(source)
        try:
            d = src.daily(symbol, int(self.c("dias_historia")))
        finally:
            src.close()
        res = Practice(d["velas"], d["auditoria"], symbol, source, self.data_dir / "practica", progress=progress, quick=quick).run()
        self.models.pop(symbol, None)  # el agente pasa a usar el modelo aprobado y exportado
        rid = self.db.execute("INSERT INTO agent_reports(kind,symbol,source,created_at,data) VALUES(?,?,?,?,?)",
                              ("practica", symbol, source, self.clock(), dumps(res))).lastrowid
        ST.audit(self.db, "agente", "practica_terminada", {"simbolo": symbol, "informe": rid})
        return {**res, "informe_id": rid}

    def practice_async(self, symbols: list[str], source: str | None = None):
        if self._practice.get("estado") == "en curso":
            raise AgentError("Ya hay una práctica en curso")
        self._practice = {"estado": "en curso", "simbolos": symbols, "hechos": [], "fallidos": [], "progreso": "iniciando", "inicio": self.clock()}

        def run():
            queue, k = list(symbols), -1
            while queue:
                s = queue.pop(0)
                k += 1
                try:
                    self.practice(s, source, progress=lambda m, s=s, k=k: self._practice.update(progreso=f"{s} ({k + 1}/{len(self._practice['simbolos'])}): {m}"))
                    self._practice["hechos"].append(s)
                    self.write_report()
                except Exception as e:  # noqa: BLE001 - se registra en la bitácora y se sigue con el siguiente activo
                    self._practice["fallidos"].append({"simbolo": s, "error": f"{type(e).__name__}: {e}"})
                    self.log("práctica", type(e).__name__, f"{s}: {e}", "activo omitido; se continúa con el siguiente", "sin modelo nuevo para ese activo")
                if not queue:  # activos agregados a la cartera mientras corría la práctica
                    done = set(self._practice["hechos"]) | {f["simbolo"] for f in self._practice["fallidos"]}
                    queue = [x for x in self.c("simbolos") if x not in done and not M.load_exported(self.data_dir, x)]
                    if queue:
                        self._practice["simbolos"] = list(self._practice["simbolos"]) + queue
            self._practice.update(estado="terminado", progreso="terminado", fin=self.clock())
            self.write_report()
            self.maybe_replays()
            try:
                self.tick()  # procesa enseguida los activos que esperaban su modelo aprobado
                self.write_report()
            except Exception as e:  # noqa: BLE001
                self.log("bucle", e, "excepción tras la práctica", "se reintenta en el siguiente ciclo", "—")
        threading.Thread(target=run, daemon=True, name="agente-practica").start()
        return self._practice

    # ------------------------------------------------------------ evaluación completa (rúbrica)
    def evaluate_async(self) -> dict:
        if getattr(self, "_eval", {}).get("estado") == "en curso":
            raise AgentError("Ya hay una evaluación en curso")
        self._eval = {"estado": "en curso", "progreso": "iniciando", "inicio": self.clock()}

        def run():
            from . import evaluation as EV
            try:
                sig = {}
                for s in self.c("simbolos"):
                    r = self.db.one("SELECT data FROM agent_reports WHERE kind='practica' AND symbol=? ORDER BY id DESC LIMIT 1", (s,))
                    if r:
                        mf = json.loads(r["data"]).get("metricas_finales") or {}
                        ch = next((v for k, v in mf.items() if "elegido" in k and isinstance(v, dict)), None)
                        sig[s] = ((ch or {}).get("VA") or {}).get("rmse")
                syms = [s for s in self.c("simbolos") if M.load_exported(self.data_dir, s)]
                EV._PREP.clear()
                res = EV.run_all(self.db, self.data_dir, self.c("fuente"), syms, self.data_dir / "evaluacion_tmp", sig,
                                 progress=lambda m: self._eval.update(progreso=m))
                (self.data_dir / "agente_evaluacion.json").write_text((self.data_dir / "evaluacion_tmp" / "evaluacion.json").read_text(encoding="utf-8"), encoding="utf-8")
                (self.data_dir / "agente_estrategia.json").write_text(dumps({"parametros": res["parametros"], "origen": "seleccion en VA", "fecha": res["fecha"]}), encoding="utf-8")
                self._eval = {"estado": "terminado", "fin": self.clock()}
                self.log("evaluación", "—", f"{len(syms)} activos evaluados", "parámetros y umbrales guardados", "agente_evaluacion.json")
            except Exception as e:  # noqa: BLE001
                self._eval = {"estado": "fallido", "error": f"{type(e).__name__}: {e}"}
                self.log("evaluación", type(e).__name__, str(e)[:300], "evaluación omitida", "—")
        threading.Thread(target=run, daemon=True, name="agente-evaluacion").start()
        return self._eval

    # ------------------------------------------------------------ universo de activos
    def universe(self) -> dict:
        src = self.c("fuente")
        syms = list(self.c("simbolos"))
        acc = self.account()
        btc = CX.closes(self.db, src, "BTCUSDT", 120)
        rb = np.diff(np.log(btc)) if len(btc) > 2 else np.zeros(0)
        try:
            w = CX.vol_weights(self.db, src, syms)
        except Exception:  # noqa: BLE001
            w = {s: 1 / len(syms) for s in syms}
        rows = []
        for s in syms:
            v = self.db.query("SELECT fecha, open, high, low, close, volume FROM agent_candles WHERE source=? AND symbol=? ORDER BY fecha DESC LIMIT 260", (src, s))[::-1]
            if len(v) < 30:
                rows.append({"simbolo": s, "sin_datos": True})
                continue
            P = TA.panel(v)
            c = P["close"]
            r = np.diff(np.log(c))
            ret = lambda n: float(c[-1] / c[-1 - n] - 1) if len(c) > n else None  # noqa: E731
            corr = None
            if s != "BTCUSDT" and len(rb) >= 60 and len(r) >= 60:
                n = min(90, len(rb), len(r))
                corr = float(np.corrcoef(r[-n:], rb[-n:])[0, 1])
            tr = "alcista" if np.isfinite(P["sma200"][-1]) and c[-1] > P["sma200"][-1] and P["sma50"][-1] > P["sma200"][-1] else \
                 "bajista" if np.isfinite(P["sma200"][-1]) and c[-1] < P["sma200"][-1] and P["sma50"][-1] < P["sma200"][-1] else "lateral"
            rows.append({"simbolo": s, "fecha": v[-1]["fecha"], "precio": float(c[-1]), "rend_1d": ret(1), "rend_7d": ret(7), "rend_30d": ret(30), "rend_90d": ret(90),
                         "vol_anual": float(r[-20:].std(ddof=1) * math.sqrt(365)) if len(r) >= 20 else None, "rsi": _fl(P["rsi"][-1]),
                         "dist_sma200": _fl(c[-1] / P["sma200"][-1] - 1) if np.isfinite(P["sma200"][-1]) else None, "tendencia": tr,
                         "caida_max_90d": float(c[-1] / c[-90:].max() - 1), "volumen_usdt_24h": float(v[-1]["volume"] * c[-1]),
                         "corr_btc_90d": corr, "peso": round(w.get(s, 0), 4), "modelo_aprobado": bool(M.load_exported(self.data_dir, s)),
                         "en_posicion": s in acc["positions"], "serie": [round(float(x), 10) for x in c[-60:]]})
        for x in rows:
            for k, val in list(x.items()):
                if isinstance(val, float) and not math.isfinite(val):
                    x[k] = None
        ok = [x for x in rows if not x.get("sin_datos")]
        r30 = [x["rend_30d"] for x in ok if x["rend_30d"] is not None]
        return _clean({"fuente": SOURCES[src]["nombre"], "activos": rows, "resumen": {
            "n": len(ok), "alcistas": sum(x["tendencia"] == "alcista" for x in ok), "bajistas": sum(x["tendencia"] == "bajista" for x in ok),
            "rend_30d_medio": float(np.mean(r30)) if r30 else None, "vol_media": float(np.mean([x["vol_anual"] for x in ok if x["vol_anual"]])) if ok else None,
            "corr_btc_media": float(np.mean([x["corr_btc_90d"] for x in ok if x["corr_btc_90d"] is not None])) if ok else None,
            "mejor": max(ok, key=lambda x: x["rend_30d"] or -9)["simbolo"] if ok else None, "peor": min(ok, key=lambda x: x["rend_30d"] or 9)["simbolo"] if ok else None},
            "contexto": self._context_safe()})

    # ------------------------------------------------------------ cartera: invertir en más activos
    SUGERIDOS = ["NEARUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "FILUSDT", "ICPUSDT", "APTUSDT", "ARBUSDT", "SUIUSDT",
                 "INJUSDT", "OPUSDT", "SHIBUSDT", "PEPEUSDT", "TONUSDT", "HBARUSDT"]
    MIN_DIAS_NUEVO = 700

    def portfolio(self) -> dict:
        syms = list(self.c("simbolos"))
        a = self.account()
        pos = a["positions"]
        try:
            w = CX.vol_weights(self.db, self.c("fuente"), syms) if self.c("dimensionado") == "volatilidad" else {s: 1 / len(syms) for s in syms}
        except Exception:  # noqa: BLE001
            w = {s: 1 / len(syms) for s in syms}
        approved = {s for s in syms if M.load_exported(self.data_dir, s)}
        rows = []
        for s in syms:
            v = CX.daily_vol(self.db, self.c("fuente"), s)
            rows.append({"simbolo": s, "peso": round(w.get(s, 0), 4), "presupuesto_max_usdt": round(self.equity(a, {}) * float(self.c("exposicion_max")) * w.get(s, 0), 2),
                         "vol_diaria_pct": round(v * 100, 2) if v else None, "modelo_aprobado": s in approved,
                         "en_posicion": s in pos, "base": s in DEFAULT_SYMBOLS})
        return {"simbolos": rows, "dimensionado": self.c("dimensionado"), "exposicion_max": self.c("exposicion_max"),
                "sugeridos": [s for s in self.SUGERIDOS if s not in syms], "maximo": 30, "practica": self._practice}

    def portfolio_change(self, action: str, symbol: str, actor: str = "usuario") -> dict:
        symbol = str(symbol or "").upper().strip().replace("/", "").replace("_", "").replace("-", "")
        if not symbol.isalnum() or not symbol.endswith("USDT") or len(symbol) > 20:
            raise AgentError("Símbolo inválido: usa el par contra USDT, p. ej. NEARUSDT")
        syms = list(self.c("simbolos"))
        if action == "agregar":
            if symbol in syms:
                raise AgentError(f"{symbol} ya está en la cartera")
            if len(syms) >= 30:
                raise AgentError("La cartera admite como máximo 30 activos")
            d = self.get_data(symbol, self.c("fuente"))  # valida que exista en la fuente y guarda su historia
            if not d["reglas"].get("operable", True):
                raise AgentError(f"{symbol} no está operable en {SOURCES[self.c('fuente')]['nombre']}")
            n = len(d["velas"])
            if n < self.MIN_DIAS_NUEVO:
                raise AgentError(f"{symbol} tiene {n} días de historia; se necesitan al menos {self.MIN_DIAS_NUEVO} para entrenar y probar su modelo")
            self.cfg.set("agent.simbolos", syms + [symbol])
            self.log("cartera", "—", f"{actor} agregó {symbol} ({n} días de historia)", "se entrena su modelo con la práctica cap. 7–11",
                     "no opera hasta tener modelo aprobado")
            started = False
            if self._practice.get("estado") != "en curso":
                self.practice_async([symbol])
                started = True
            return {"ok": True, "simbolo": symbol, "dias": n, "practica_iniciada": started,
                    "mensaje": f"{symbol} agregado. " + ("Entrenando su modelo (≈1–2 min)." if started else "Se entrenará al terminar la práctica en curso.")}
        if action == "quitar":
            if symbol not in syms:
                raise AgentError(f"{symbol} no está en la cartera")
            if len(syms) <= 1:
                raise AgentError("La cartera necesita al menos un activo")
            if symbol in self.account()["positions"]:
                raise AgentError(f"{symbol} tiene una posición abierta: el agente debe venderla antes de quitarlo")
            self.cfg.set("agent.simbolos", [s for s in syms if s != symbol])
            self.log("cartera", "—", f"{actor} quitó {symbol}", "deja de analizarse en el ciclo", "historial conservado")
            return {"ok": True, "simbolo": symbol, "mensaje": f"{symbol} quitado de la cartera"}
        raise AgentError("Acción inválida: agregar o quitar")

    # ------------------------------------------------------------ mercado en vivo: MEXC y Binance
    def market_compare(self) -> dict:
        """Precio actual (bid/ask) y variación 24 h de los activos vigilados en MEXC y en Binance (datos públicos)."""
        out = {"generado": self.clock(), "simbolos": self.c("simbolos"), "fuentes": {}}
        for src in ("mexc", "binance"):
            ds = self.source_factory(src)
            try:
                book = {b["symbol"]: b for b in ds._get("/api/v3/ticker/bookTicker")}
                day = {d["symbol"]: d for d in ds._get("/api/v3/ticker/24hr")}
                out["fuentes"][src] = {"nombre": SOURCES[src]["nombre"], "ok": True, "datos": {s: {
                    "bid": float(book[s]["bidPrice"]) if s in book else None, "ask": float(book[s]["askPrice"]) if s in book else None,
                    "cambio_24h_pct": ((float(day[s]["lastPrice"]) / float(day[s]["openPrice"]) - 1) * 100) if s in day and float(day[s].get("openPrice") or 0) > 0 else None,
                    "ultimo": float(day[s]["lastPrice"]) if s in day else None,
                    "volumen_24h_usdt": float(day[s].get("quoteVolume") or 0) if s in day else None,
                    "maximo_24h": float(day[s]["highPrice"]) if s in day else None, "minimo_24h": float(day[s]["lowPrice"]) if s in day else None}
                    for s in self.c("simbolos")}}
            except Exception as e:  # noqa: BLE001
                out["fuentes"][src] = {"nombre": SOURCES[src]["nombre"], "ok": False, "error": f"{type(e).__name__}: {e}"}
            finally:
                ds.close()
        return out

    def pnl_summary(self) -> dict:
        """Operaciones y PnL de todas las fuentes del agente: Paper en vivo y replays históricos por activo."""
        a = self.account()
        orders = self.db.query("SELECT * FROM agent_orders WHERE run_id=? ORDER BY id", (LIVE,))
        reps = {}
        for r in self.db.query("SELECT id, symbol, created_at, data FROM agent_reports WHERE kind='replay' ORDER BY id"):
            reps[r["symbol"]] = {"informe": r["id"], "fecha": r["created_at"], **json.loads(r["data"])}
        rows = []
        for s, d in reps.items():
            sl, bh, cl = d.get("sin_llm") or {}, d.get("comprar_y_mantener") or {}, d.get("con_llm") or {}
            rows.append({"simbolo": s, "periodo": d.get("periodo"), "modelo": (d.get("modelo") or {}).get("tipo"),
                         "pnl_usdt": sl.get("pnl_usdt", (sl.get("patrimonio_final") or 0) - (d.get("capital") or 0)),
                         "rendimiento_pct": sl.get("rendimiento_neto_pct"), "operaciones": sl.get("operaciones"), "win_rate": sl.get("win_rate"),
                         "max_drawdown_pct": sl.get("max_drawdown_pct"), "bh_pct": bh.get("rendimiento_neto_pct"),
                         "con_llm_pct": cl.get("rendimiento_neto_pct"), "con_llm_ops": cl.get("operaciones"), "con_llm_error": cl.get("error"),
                         "operaciones_detalle": [x for x in (sl.get("operaciones_detalle") or []) if "neto" in x]})
        tot = sum(r["pnl_usdt"] or 0 for r in rows)
        ops = sum(r["operaciones"] or 0 for r in rows)
        wins = sum(sum(1 for x in r["operaciones_detalle"] if x["neto"] > 0) for r in rows)
        return {"capital_por_activo": float(self.c("capital")), "costo": float(self.c("costo")),
                "replay": {"activos": rows, "pnl_total_usdt": tot, "operaciones": ops, "ganadoras": wins,
                           "win_rate": wins / ops if ops else None, "capital_total": float(self.c("capital")) * len(rows),
                           "nota": "REPLAY histórico del periodo de prueba de cada activo, con el modelo aprobado y la misma regla del agente (sin LLM)."},
                "paper_en_vivo": {"ordenes": orders, "efectivo": a["cash"], "posiciones": a["positions"], "inicial": a["initial"]}}

    # ------------------------------------------------------------ resumen para la UI
    def summary(self) -> dict:
        a = self.account()
        cycles = self.db.query("SELECT * FROM agent_cycles WHERE run_id=? ORDER BY id DESC LIMIT 60", (LIVE,))
        for cy in cycles:
            for k in ("indicadores", "llm", "propuesta_llm", "riesgo", "modelo", "decision"):
                cy[k] = ST.parse(cy[k]) if cy[k] else None
        last_px = {}
        for s, p in a["positions"].items():
            r = self.db.one("SELECT close FROM agent_candles WHERE symbol=? ORDER BY fecha DESC LIMIT 1", (s,))
            last_px[s] = r["close"] if r else p["entry_price"]
        eq = self.equity(a, last_px)
        orders = self.db.query("SELECT * FROM agent_orders WHERE run_id=? ORDER BY id DESC LIMIT 100", (LIVE,))
        sells = [o for o in orders if o["side"] == "SELL" and o["status"] == "ejecutada"]
        wins = sum(1 for o in sells if "resultado +" in (o["motivo"] or ""))
        return {"estado": self.state(), "fallos_seguidos": int(ST.get(self.db, "agente_fallos", "0") or 0),
                "config": {k: self.c(k) for k in ("fuente", "simbolos", "capital", "costo", "deslizamiento_bps", "exposicion_max", "perdida_diaria_max_pct",
                                                  "antiguedad_max_horas", "minutos_entre_revisiones", "usar_llm", "llm_model", "max_fallos_seguidos",
                                                  "dimensionado", "contexto_mercado", "llm_obligatorio")},
                "fuentes": {k: v["nombre"] for k, v in SOURCES.items()},
                "cuenta": {"efectivo": a["cash"], "posiciones": a["positions"], "patrimonio": eq, "inicial": a["initial"],
                           "rendimiento_pct": (eq / a["initial"] - 1) * 100 if a["initial"] else None, "precios": last_px},
                "operaciones_cerradas": len(sells), "ganadoras": wins,
                "ciclos": cycles, "ordenes": orders,
                "curva": self.db.query("SELECT ts, fecha, equity FROM agent_equity WHERE run_id=? ORDER BY ts", (LIVE,)),
                "bitacora": self.db.query("SELECT * FROM agent_log ORDER BY id DESC LIMIT 80"),
                "ultima_revision": self.last_tick, "replay": self._replay, "practica": self._practice,
                "modelos_aprobados": sorted(p.name for p in (self.data_dir / "agente_modelos").glob("*") if (p / "contrato.json").exists()),
                "contexto": self._context_safe(),
                "pesos": self.weights(), "estrategia": self.strategy_params().dict(), "kill_switch": ST.get(self.db, "agente_kill_switch", "0") == "1",
                "auditoria": self.audit_verify(), "historial_operaciones": self.trade_history(),
                "aviso": "SIMULACIÓN Paper: dinero virtual. El agente nunca envía órdenes reales a ningún exchange."}

    def _context_safe(self) -> dict:
        try:
            return CX.market(self.db, self.c("fuente"), list(self.c("simbolos")), self.fng.get() if self.c("contexto_mercado") else None)
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)[:200]}

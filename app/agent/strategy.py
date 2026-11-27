"""Reglas de trading ÚNICAS para el backtest y para la cuenta Paper (criterios 2 y 5 de la rúbrica).

Tesis: seguimiento de tendencia de corto plazo con confirmación. En cripto los rendimientos diarios tienen una
autocorrelación débil y la volatilidad se agrupa; la estrategia entra solo cuando el equipo de agentes estima una
probabilidad de subida suficiente Y el riesgo por operación está acotado por el ATR. Funciona en régimen
alcista o lateral con volatilidad normal; NO funciona en caídas fuertes y continuas (por eso el filtro de
régimen y el stop) ni en mercados sin dirección con mucha volatilidad (los stops se activan seguido).

Reglas (solo LONG):
- Entrada: al cierre de la vela t, probabilidad combinada p ≥ umbral de compra (elegido con la curva de
  calibración), RSI de Wilder < 70 y relación ganancia/pérdida NETA ≥ 1. Orden a MERCADO en la apertura de t+1
  (en Paper: al precio actual, que es la apertura de la vela nueva). Se usa mercado y no límite porque la
  decisión es diaria: una orden límite podría no llenarse y dejaría la señal sin ejecutar; el costo extra se
  paga como comisión taker + medio spread + deslizamiento y está incluido en todos los cálculos.
  Una señal vence si no se ejecuta en la vela siguiente (no se arrastran entradas viejas).
- Stop loss: entrada − 2·ATR14 (invalidador: el movimiento contrario supera dos rangos medios diarios).
- Take profit: entrada + 3·ATR14 (RR bruto 1.5; se exige RR neto de costos ≥ 1).
- Tiempo máximo: 10 velas.
- Salidas y prioridad: 1) stop (también si la apertura abre por debajo: se sale a la apertura), 2) take profit,
  3) señal contraria (p < umbral de venta) al cierre → salida en la apertura siguiente, 4) tiempo máximo.
  Si en la misma vela se tocan SL y TP, se asume el SL (supuesto conservador).
- Tamaño: riesgo fijo de 0.5 % del patrimonio mientras haya menos de 30 operaciones de historia; después,
  ½ Kelly sobre la COTA INFERIOR de Wilson del acierto, entre 0.25 % y 1 % de riesgo. Topes por orden: el
  presupuesto del activo en la cartera y 20 % del patrimonio.
- Short: no se opera. MEXC y Binance spot no permiten ventas en corto sin cuenta de margen, el protocolo del
  curso prohíbe apalancamiento y el préstamo de cripto tiene costo variable y riesgo de squeeze. La estrategia
  es solo long y queda en efectivo cuando no hay señal.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from . import metrics as MT


@dataclass
class Params:
    atr_sl: float = 2.0
    atr_tp: float = 3.0
    max_dias: int = 10
    comision: float = 0.001        # 0.10 % taker por lado (Binance spot, nivel base)
    medio_spread: float = 0.0002   # 2 pb: mitad del spread típico de pares grandes (se mide en vivo)
    deslizamiento: float = 0.0005  # 5 pb supuestos; la cuenta de práctica mide el real
    riesgo_base: float = 0.005
    riesgo_min: float = 0.0025
    riesgo_max: float = 0.01
    kelly_frac: float = 0.5
    min_ops_kelly: int = 30
    tope_orden: float = 0.20
    rsi_max: float = 70.0
    rr_min: float = 1.0
    umbral_compra: float = 0.55
    umbral_venta: float = 0.45

    def dict(self):
        return asdict(self)


def fill_price(ref: float, side: str, p: Params) -> float:
    adv = p.medio_spread + p.deslizamiento
    return ref * (1 + adv) if side == "BUY" else ref * (1 - adv)


def rr_net(entry_fill: float, sl: float, tp: float, p: Params) -> tuple[float, float, float]:
    """(ganancia neta si toca TP, pérdida neta si toca SL, RR neto) por unidad, con comisiones y deslizamiento."""
    cost_in = entry_fill * (1 + p.comision)
    win = fill_price(tp, "SELL", p) * (1 - p.comision) - cost_in
    loss = cost_in - fill_price(sl, "SELL", p) * (1 - p.comision)
    return win, loss, (win / loss if loss > 0 else 0.0)


def risk_fraction(hist: dict | None, rr: float, p: Params) -> tuple[float, dict]:
    """Fracción del patrimonio a arriesgar: fija hasta tener historia; luego ½ Kelly sobre Wilson inferior."""
    n, k = (hist or {}).get("n", 0), (hist or {}).get("ganadoras", 0)
    if n < p.min_ops_kelly:
        return p.riesgo_base, {"metodo": f"riesgo fijo ({n} de {p.min_ops_kelly} operaciones para usar Kelly)", "kelly": None, "p_inferior": None}
    lo, _ = MT.wilson(k, n)
    f = MT.kelly(lo, rr)
    frac = min(p.riesgo_max, max(p.riesgo_min, p.kelly_frac * f)) if f > 0 else p.riesgo_min
    return frac, {"metodo": "½ Kelly sobre la cota inferior de Wilson" if f > 0 else "Kelly ≤ 0: tamaño mínimo de exploración",
                  "kelly": f, "p_inferior": lo}


def plan_entry(ref: float, atr: float, equity: float, cash: float, cap_notional: float, hist: dict | None, p: Params,
               qty_step: float = 0.0, tick: float = 0.0) -> dict:
    """Plan completo ANTES de entrar: precio, SL, TP, RR neto, tamaño. Si no cumple, 'ok' = False con el motivo."""
    if not (atr and math.isfinite(atr) and atr > 0):
        return {"ok": False, "motivo": "ATR no disponible: no se puede fijar el stop"}
    e = fill_price(ref, "BUY", p)
    sl, tp = e - p.atr_sl * atr, e + p.atr_tp * atr
    if tick:
        sl, tp = math.floor(sl / tick) * tick, math.ceil(tp / tick) * tick  # redondeo al tick, a favor del riesgo
    if sl <= 0:
        return {"ok": False, "motivo": "stop por debajo de cero (ATR demasiado grande)"}
    win, loss, rr = rr_net(e, sl, tp, p)
    plan = {"precio_ref": ref, "precio_entrada": e, "sl": sl, "tp": tp, "atr": atr, "rr_bruto": (tp - e) / (e - sl), "rr_neto": rr,
            "acierto_equilibrio": MT.breakeven_winrate(rr), "max_dias": p.max_dias}
    if rr < p.rr_min:
        return {**plan, "ok": False, "motivo": f"RR neto {rr:.2f} < {p.rr_min}: los costos se comen la ganancia"}
    frac, info = risk_fraction(hist, rr, p)
    qty = equity * frac / loss
    cap = min(cap_notional, equity * p.tope_orden, cash / (1 + p.comision))
    if qty * e > cap:
        qty = cap / e
    if qty_step:
        qty = math.floor(qty / qty_step) * qty_step
    plan.update(ok=qty > 0, qty=qty, notional=qty * e, riesgo_frac=frac, riesgo_usdt=qty * loss, tamano=info,
                motivo="plan válido" if qty > 0 else "sin efectivo o presupuesto para la orden")
    return plan


def check_exit(pos: dict, o: float, h: float, lo: float, c: float, contrary: bool, days_held: int, p: Params) -> tuple[str, float] | None:
    """Salida en una vela YA CERRADA con la prioridad definida. Devuelve (motivo, precio de referencia) o None.
    'contrary' y el tiempo máximo se ejecutan en la apertura siguiente: aquí se devuelven con precio None."""
    sl, tp = pos["sl"], pos["tp"]
    if o <= sl:
        return "stop (apertura bajo el SL)", o
    if lo <= sl:
        return "stop loss", sl
    if o >= tp:
        return "take profit (apertura sobre el TP)", o
    if h >= tp:
        return "take profit", tp
    if contrary:
        return "señal contraria", None
    if days_held >= p.max_dias:
        return "tiempo máximo", None
    return None


def close_trade(pos: dict, ref: float, motivo: str, p: Params, fecha: str, days: int) -> dict:
    px = fill_price(ref, "SELL", p)
    proceeds = pos["qty"] * px * (1 - p.comision)
    cost = pos["qty"] * pos["precio_entrada"] * (1 + p.comision)
    pnl = proceeds - cost
    costs = pos["qty"] * (pos["precio_entrada"] * p.comision + px * p.comision) + pos["qty"] * (pos["precio_ref"] + ref) * (p.medio_spread + p.deslizamiento)
    return {"entrada": pos["fecha"], "salida": fecha, "precio_entrada": pos["precio_entrada"], "precio_salida": px, "qty": pos["qty"],
            "sl": pos["sl"], "tp": pos["tp"], "motivo": motivo, "pnl": pnl, "ret": pnl / cost, "r": pnl / pos["riesgo_usdt"] if pos.get("riesgo_usdt") else None,
            "costos": costs, "dias": days, "evidencia": pos.get("evidencia")}


def backtest(P: dict, prob: np.ndarray, start: int, end: int, p: Params, capital: float = 50000.0, cap_frac: float = 1.0,
             hist: dict | None = None, evidence=None) -> dict:
    """Simula las MISMAS reglas que la cuenta Paper sobre las velas [start, end]. prob[i] es la probabilidad
    combinada calculada al cierre de i (solo con datos ≤ i). La ejecución ocurre en la apertura de i+1."""
    o, h, lo, c, atr, rsi = P["open"], P["high"], P["low"], P["close"], P["atr"], P["rsi"]
    f = P["fechas"]
    cash, pos, trades, curve = capital, None, [], []
    pend_in, pend_out = None, None
    h_run = dict(hist or {"n": 0, "ganadoras": 0})
    for i in range(start, end + 1):
        if pend_out and pos:
            t = close_trade(pos, o[i], pend_out, p, f[i], i - pos["i"])
            cash += pos["qty"] * fill_price(o[i], "SELL", p) * (1 - p.comision)
            trades.append(t)
            h_run["n"] += 1
            h_run["ganadoras"] += t["pnl"] > 0
            pos = None
        pend_out = None
        if pend_in and pos is None:
            eq = cash
            plan = plan_entry(o[i], pend_in["atr"], eq, cash, eq * cap_frac, h_run, p)
            if plan["ok"]:
                pos = {**plan, "i": i, "fecha": f[i], "evidencia": pend_in.get("evidencia")}
                cash -= plan["qty"] * plan["precio_entrada"] * (1 + p.comision)
        pend_in = None
        if pos:
            ex = check_exit(pos, o[i] if i > pos["i"] else max(o[i], pos["precio_entrada"]), h[i], lo[i], c[i], False, i - pos["i"], p)
            if ex and ex[1] is not None:
                t = close_trade(pos, ex[1], ex[0], p, f[i], i - pos["i"])
                cash += pos["qty"] * fill_price(ex[1], "SELL", p) * (1 - p.comision)
                trades.append(t)
                h_run["n"] += 1
                h_run["ganadoras"] += t["pnl"] > 0
                pos = None
        if i < end:
            if pos is None and prob[i] >= p.umbral_compra and (not np.isfinite(rsi[i]) or rsi[i] < p.rsi_max):
                pend_in = {"atr": atr[i], "evidencia": evidence(i) if evidence else None}
            elif pos is not None:
                held = i - pos["i"] + 1
                if prob[i] < p.umbral_venta:
                    pend_out = "señal contraria"
                elif held >= p.max_dias:
                    pend_out = "tiempo máximo"
        curve.append(cash + (pos["qty"] * c[i] if pos else 0.0))
    if pos:  # liquidación final al último cierre, con costos
        t = close_trade(pos, c[end], "fin del periodo", p, f[end], end - pos["i"])
        cash += pos["qty"] * fill_price(c[end], "SELL", p) * (1 - p.comision)
        trades.append(t)
        curve[-1] = cash
    m = MT.trade_metrics(trades, curve, capital)
    return {"operaciones": trades, "curva": curve, "metricas": m, "parametros": p.dict(), "desde": f[start], "hasta": f[end]}


def buy_and_hold(P: dict, start: int, end: int, p: Params, capital: float = 50000.0) -> dict:
    o, c = P["open"], P["close"]
    e = fill_price(o[start], "BUY", p)
    qty = capital / (e * (1 + p.comision))
    curve = [qty * x for x in c[start:end + 1]]
    final = qty * fill_price(c[end], "SELL", p) * (1 - p.comision)
    curve[-1] = final
    return {"curva": curve, "metricas": {"rendimiento_neto_pct": (final / capital - 1) * 100, "max_drawdown_pct": MT.max_drawdown(curve),
                                         "sharpe_anual": MT.sharpe(curve), "operaciones": 1}}

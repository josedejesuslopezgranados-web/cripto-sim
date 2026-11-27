"""Simulación histórica (retrospectiva). Reutiliza las reglas de sim_core.

Supuestos:
- La decisión se toma al CIERRE de la vela t con información hasta t, y se ejecuta en la APERTURA
  de la vela t+1 (no se opera con el mismo precio que generó la señal).
- Spread: no existe en las velas históricas; se supone fallback_spread_bps alrededor del precio.
- Deslizamiento: slippage_bps adicional en cada ejecución.
- Stops/objetivos dentro de la vela: si se tocan ambos, se asume primero el stop. Si la vela abre
  más allá del stop, se ejecuta a la apertura (hueco).
- Funding en futuros: costo fijo backtest_funding_bps_per_8h prorrateado y cobrado a largos y cortos
  (supuesto conservador: no se usa el historial real de funding).
- Liquidación aproximada con el último precio (no hay historial de precio justo/mark).
Resultado marcado SIEMPRE como retrospectivo: no son predicciones ni operaciones registradas en vivo.
"""
from __future__ import annotations

import numpy as np

from . import features as F
from . import sim_core as S


def _assumptions(cfg_exec: dict, cfg_risk: dict, market: str, policy_label: str) -> dict:
    return {
        "tipo": "simulación histórica retrospectiva",
        "politica": policy_label,
        "mercado": market,
        "ejecucion": "decisión al cierre de la vela, ejecución a la apertura de la siguiente",
        "spread_supuesto_bps": cfg_exec["fallback_spread_bps"],
        "deslizamiento_bps": cfg_exec["slippage_bps"],
        "funding_supuesto_bps_8h": cfg_exec["backtest_funding_bps_per_8h"] if market == "futures" else None,
        "presupuesto_por_entrada_usdt": cfg_risk["entry_budget_usdt"],
        "apalancamiento": cfg_risk["leverage"] if market == "futures" else None,
        "stop_y_objetivo_misma_vela": "se asume primero el stop",
        "liquidacion": "aproximada con último precio, margen aislado" if market == "futures" else None,
    }


def run(arrs: dict[str, dict], insts: dict[str, dict], market: str, policy, cfg_exec: dict,
        cfg_risk: dict, cfg_strategy: dict, capital: float, start_ms: int, end_ms: int,
        iv_ms: int, precomputed: dict | None = None, progress=None) -> dict:
    slip = cfg_exec["slippage_bps"]
    half_spread = cfg_exec["fallback_spread_bps"] / 2 / 10000
    fund_bps = cfg_exec.get("backtest_funding_bps_per_8h", 0.0) if market == "futures" else 0.0
    lev = cfg_risk["leverage"] if market == "futures" else 1.0
    budget = cfg_risk["entry_budget_usdt"]
    max_hold = int(cfg_strategy.get("max_hold_bars", 24))
    exit_on_change = bool(cfg_strategy.get("exit_on_signal_change", True))
    fee_fb = cfg_exec["spot_fee_rate_fallback"] if market == "spot" else cfg_exec["futures_fee_rate_fallback"]

    cash = float(capital)
    open_pos: dict[str, dict] = {}
    pending_entry: dict[str, dict] = {}
    pending_exit: dict[str, str] = {}
    trades, equity_curve, skipped = [], [], {}
    costs = {"comisiones": 0.0, "spread": 0.0, "deslizamiento": 0.0, "funding": 0.0}

    idx_maps = {s: {int(t): i for i, t in enumerate(a["open_time"])} for s, a in arrs.items()}
    times = sorted({int(t) for a in arrs.values() for t in a["open_time"] if start_ms <= t <= end_ms})
    pre = precomputed or {}
    last_close = {}

    def book(px):
        return px * (1 - half_spread), px * (1 + half_spread)

    def close_pos(sym, reason, ref_px, t, gap=False):
        nonlocal cash
        p = open_pos.pop(sym)
        bid, ask = book(ref_px)
        if reason == "liquidacion":
            px, sp_u, sl_u = ref_px, 0.0, 0.0
        else:
            px, sp_u, sl_u = S.exit_fill(p["side"], bid, ask, slip)
        units = p["qty"] * p["contract_size"]
        notional = units * px
        fee = notional * p["fee_rate"]
        m = S.outcome_metrics(p, px, fee)
        if market == "spot":
            cash += notional - fee
        else:
            cash += p["margin"] + m["pnl_price_usdt"] - fee
        costs["comisiones"] += fee
        costs["spread"] += sp_u * units
        costs["deslizamiento"] += sl_u * units
        trades.append({"simbolo": sym, "lado": p["side"], "entrada_t": p["entry_ts"], "salida_t": t,
                       "precio_entrada": p["entry_price"], "precio_salida": px, "motivo": reason,
                       "cantidad": p["qty"], "nominal": p["notional"], "margen": p["margin"],
                       "comisiones": p["entry_fee"] + fee, "funding": p["funding_paid"], **m})

    for k, t in enumerate(times):
        if progress and k % 2000 == 0:
            progress(f"vela {k}/{len(times)}")
        for sym, arr in arrs.items():
            i = idx_maps[sym].get(t)
            if i is None:
                continue
            o, h, l, c = (float(arr[x][i]) for x in ("open", "high", "low", "close"))
            last_close[sym] = c
            # 1) salida pendiente por cambio de señal, a la apertura
            if sym in open_pos and sym in pending_exit:
                close_pos(sym, pending_exit.pop(sym), o, t)
            pending_exit.pop(sym, None)
            # 2) entrada pendiente, a la apertura
            if sym in pending_entry and sym not in open_pos:
                pe = pending_entry.pop(sym)
                bid, ask = book(o)
                px, sp_u, sl_u = S.entry_fill(pe["side"], bid, ask, slip)
                inst = insts[sym]
                fr = S.fee_rate_for(inst, fee_fb)
                sz = S.size_entry(inst, pe["side"], px, budget, lev, fr, cash)
                if sz.ok:
                    stop = px - pe["stop_dist"] if pe["side"] == "long" else px + pe["stop_dist"]
                    target = px + pe["target_dist"] if pe["side"] == "long" else px - pe["target_dist"]
                    liq = S.liquidation_price(pe["side"], px, lev, inst.get("maint_margin_rate", 0.005)) if market == "futures" else None
                    if market == "spot":
                        cash -= sz.notional + sz.fee
                    else:
                        cash -= sz.margin + sz.fee
                    units = sz.qty * inst["contract_size"]
                    costs["comisiones"] += sz.fee
                    costs["spread"] += sp_u * units
                    costs["deslizamiento"] += sl_u * units
                    open_pos[sym] = {"market": market, "side": pe["side"], "qty": sz.qty,
                                     "contract_size": inst["contract_size"], "entry_price": px,
                                     "entry_ts": t, "entry_fee": sz.fee, "notional": sz.notional,
                                     "margin": sz.margin if market == "futures" else 0.0,
                                     "stop_price": stop, "target_price": target, "liq_price": liq,
                                     "fee_rate": fr, "funding_paid": 0.0, "bars": 0}
                else:
                    for r in sz.reasons:
                        skipped[r] = skipped.get(r, 0) + 1
            pending_entry.pop(sym, None)
            # 3) gestión dentro de la vela
            if sym in open_pos:
                p = open_pos[sym]
                if fund_bps:
                    f = p["notional"] * fund_bps / 10000 * (iv_ms / 28_800_000)
                    p["funding_paid"] += f
                    cash -= f
                    costs["funding"] += f
                ex = S.check_exit_bar(p, o, h, l, c)
                if ex:
                    close_pos(sym, ex[0], ex[1], t)
                else:
                    p["bars"] += 1
                    if p["bars"] >= max_hold:
                        close_pos(sym, "tiempo", c, t)
            # 4) decisión al cierre
            pr = pre.get(sym)
            sig = policy.evaluate(arr, i, market, *(pr if pr else ()))
            if sig is None:
                continue
            if sym in open_pos:
                if exit_on_change and sig.direction != open_pos[sym]["side"]:
                    pending_exit[sym] = "cambio_de_senal"
                continue
            if sig.entry and sig.direction != "flat":
                if len(open_pos) + len(pending_entry) >= cfg_risk["max_open_positions"]:
                    skipped["límite de posiciones"] = skipped.get("límite de posiciones", 0) + 1
                    continue
                expo = sum(p["notional"] for p in open_pos.values())
                if expo + budget > cfg_risk["max_exposure_usdt"]:
                    skipped["límite de exposición"] = skipped.get("límite de exposición", 0) + 1
                    continue
                pending_entry[sym] = {"side": sig.direction, "stop_dist": sig.stop_dist,
                                      "target_dist": sig.target_dist}
        # valor de la cartera al final del paso
        val = cash
        for sym, p in open_pos.items():
            px = last_close.get(sym, p["entry_price"])
            val += (p["qty"] * p["contract_size"] * px) if market == "spot" else p["margin"] + S.price_pnl(p, px)
        equity_curve.append((t, val))

    # cierre final a precio de cierre para valorar (marcado como 'fin_de_periodo')
    for sym in list(open_pos):
        close_pos(sym, "fin_de_periodo", last_close[sym], times[-1] if times else end_ms)
    if equity_curve:
        equity_curve[-1] = (equity_curve[-1][0], cash)

    return {"summary": summarize(trades, equity_curve, capital, costs, arrs, start_ms, end_ms, skipped),
            "trades": trades, "equity_curve": equity_curve,
            "assumptions": _assumptions(cfg_exec, cfg_risk, market, getattr(policy, "label", policy.name))}


def summarize(trades, curve, capital, costs, arrs, start_ms, end_ms, skipped) -> dict:
    eq = np.array([v for _, v in curve]) if curve else np.array([capital])
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak)
    pnl = [t["pnl_net_usdt"] for t in trades]
    wins = [x for x in pnl if x > 0]
    losses = [x for x in pnl if x <= 0]
    bh = []
    for a in arrs.values():
        m = (a["open_time"] >= start_ms) & (a["open_time"] <= end_ms)
        if m.sum() > 1:
            cc = a["close"][m]
            bh.append(cc[-1] / cc[0] - 1)
    reasons = {}
    for t in trades:
        reasons[t["motivo"]] = reasons.get(t["motivo"], 0) + 1
    return {
        "retrospectiva": True,
        "aviso": "Simulación histórica: no son operaciones ni predicciones registradas en vivo.",
        "capital_inicial": capital, "capital_final": float(eq[-1]),
        "resultado_neto_usdt": float(eq[-1] - capital),
        "rentabilidad_pct": float((eq[-1] / capital - 1) * 100) if capital else None,
        "operaciones": len(trades),
        "aciertos_pct": (len(wins) / len(trades) * 100) if trades else None,
        "factor_beneficio": (sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else None,
        "resultado_medio_usdt": float(np.mean(pnl)) if pnl else None,
        "max_drawdown_usdt": float(dd.min()) if len(dd) else 0.0,
        "max_drawdown_pct": float((dd / peak).min() * 100) if len(dd) else 0.0,
        "costos_usdt": {k: round(v, 6) for k, v in costs.items()},
        "salidas_por_motivo": reasons,
        "entradas_descartadas": skipped,
        "referencia_comprar_y_mantener_pct": float(np.mean(bh) * 100) if bh else None,
        "velas": len(curve),
    }


def precompute_features(arrs: dict[str, dict], iv_ms: int) -> dict:
    return {s: F.compute(a, iv_ms) for s, a in arrs.items()}

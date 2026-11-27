"""Reglas puras del simulador, compartidas por la simulación en vivo y la histórica.

Supuestos (documentados también en docs/LIMITACIONES.md):
- Solo órdenes de mercado (taker). Compra al ask y vende al bid, más un deslizamiento fijo en bps.
- Sin profundidad de libro: un tamaño de 10 USDT se supone absorbido por el primer nivel.
- Un stop NO garantiza la pérdida máxima: si el precio salta por encima del stop, se ejecuta al
  precio observado (peor que el stop) más deslizamiento.
- Futuros: margen aislado, precio de liquidación aproximado con el margen de mantenimiento del
  contrato. La pérdida por precio se limita al margen (como en margen aislado); las comisiones
  y el funding se cobran aparte.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .util import floor_decimals, floor_step


@dataclass
class SizeResult:
    ok: bool
    qty: float = 0.0
    notional: float = 0.0
    fee: float = 0.0
    margin: float = 0.0
    cash_required: float = 0.0
    budget_used: float = 0.0
    fee_rate: float = 0.0
    reasons: list[str] = field(default_factory=list)


def fee_rate_for(inst: dict, fallback: float) -> float:
    fr = inst.get("taker_fee")
    return float(fr) if fr is not None else float(fallback)


def size_entry(inst: dict, side: str, est_price: float, budget: float, leverage: float,
               fee_rate: float, cash_available: float) -> SizeResult:
    """Calcula la cantidad para que nominal + comisión estimada de entrada <= presupuesto.

    En futuros el apalancamiento solo reduce el margen requerido; NO aumenta el nominal.
    """
    market = inst["market"]
    reasons: list[str] = []
    if not inst.get("tradable", False):
        return SizeResult(False, reasons=[f"{inst['symbol']} no está habilitado para operar en Binance (estado {inst.get('status_raw')})"])
    if est_price <= 0:
        return SizeResult(False, reasons=["Precio de referencia inválido"])
    if market == "spot":
        if side != "long":
            return SizeResult(False, reasons=["En spot solo se simulan compras (no hay venta en corto)"])
        qty = floor_decimals(budget / (est_price * (1 + fee_rate)), inst.get("qty_decimals", 8))
        min_qty = inst.get("min_qty") or 0.0
        if min_qty and qty < min_qty:
            need = min_qty * est_price * (1 + fee_rate)
            return SizeResult(False, reasons=[f"La cantidad mínima ({min_qty}) costaría {need:.4f} USDT con comisión y supera el presupuesto de {budget:.2f} USDT"])
        if qty <= 0:
            return SizeResult(False, reasons=[f"El presupuesto de {budget:.2f} USDT no alcanza para la precisión mínima de {inst['symbol']}"])
        notional = qty * est_price
        min_notional = inst.get("min_notional") or 0.0
        if notional < min_notional:
            return SizeResult(False, reasons=[f"El nominal {notional:.4f} USDT es menor al mínimo de Binance ({min_notional} USDT)"])
        fee = notional * fee_rate
        cash_req = notional + fee
        margin = 0.0
    else:
        max_lev = inst.get("max_leverage") or 1
        if leverage > max_lev:
            return SizeResult(False, reasons=[f"Apalancamiento {leverage}x mayor al máximo del contrato ({max_lev}x)"])
        if leverage < (inst.get("min_leverage") or 1):
            return SizeResult(False, reasons=[f"Apalancamiento {leverage}x menor al mínimo del contrato"])
        cs = inst["contract_size"]
        per_contract = est_price * cs
        vol = floor_step(budget / (per_contract * (1 + fee_rate)), inst.get("qty_step") or 1)
        min_vol = inst.get("min_qty") or 1
        if vol < min_vol:
            need = min_vol * per_contract * (1 + fee_rate)
            return SizeResult(False, reasons=[f"El mínimo de {min_vol} contrato(s) de {cs} vale {need:.4f} USDT con comisión y supera el presupuesto de {budget:.2f} USDT"])
        max_vol = inst.get("max_qty")
        if max_vol and vol > max_vol:
            vol = floor_step(max_vol, inst.get("qty_step") or 1)
        qty = vol
        notional = vol * per_contract
        min_notional = inst.get("min_notional") or 0.0
        if notional < min_notional:
            return SizeResult(False, reasons=[f"El nominal {notional:.4f} USDT es menor al mínimo del contrato en el exchange ({min_notional} USDT)"])
        fee = notional * fee_rate
        margin = notional / leverage
        cash_req = margin + fee
    budget_used = notional + fee
    if budget_used > budget + 1e-9:
        reasons.append(f"Nominal + comisión {budget_used:.4f} > presupuesto {budget:.2f}")
    if cash_req > cash_available + 1e-9:
        reasons.append(f"Saldo virtual insuficiente en {market}: requiere {cash_req:.4f} USDT, disponible {cash_available:.4f}")
    return SizeResult(not reasons, qty, notional, fee, margin, cash_req, budget_used, fee_rate, reasons)


def liquidation_price(side: str, entry: float, leverage: float, mmr: float) -> float:
    """Aproximación de margen aislado lineal (USDT). No incluye niveles de riesgo ni comisiones."""
    if side == "long":
        return max(0.0, entry * (1 - 1 / leverage + mmr))
    return entry * (1 + 1 / leverage - mmr)


def entry_fill(side: str, bid: float, ask: float, slippage_bps: float) -> tuple[float, float, float]:
    """Devuelve (precio, costo_spread_por_unidad, costo_deslizamiento_por_unidad)."""
    mid = (bid + ask) / 2
    slip = slippage_bps / 10000
    if side == "long":
        px = ask * (1 + slip)
        return px, ask - mid, px - ask
    px = bid * (1 - slip)
    return px, mid - bid, bid - px


def exit_fill(side: str, bid: float, ask: float, slippage_bps: float) -> tuple[float, float, float]:
    """Cerrar un largo = vender al bid; cerrar un corto = comprar al ask."""
    return entry_fill("short" if side == "long" else "long", bid, ask, slippage_bps)


def check_exit_quote(pos: dict, bid: float, ask: float, mark: float | None, now: int) -> tuple[str, float] | None:
    """Revisa salidas con la cotización actual. Devuelve (motivo, precio_de_referencia) o None.

    El precio de referencia es el precio de mercado observado (bid para largos, ask para cortos),
    no el nivel del stop: si hubo un hueco, la ejecución es peor que el stop.
    """
    side = pos["side"]
    px = bid if side == "long" else ask
    liq = pos.get("liq_price")
    if pos["market"] == "futures" and liq:
        m = mark or px
        if (side == "long" and m <= liq) or (side == "short" and m >= liq):
            return "liquidacion", liq
    stop, target = pos.get("stop_price"), pos.get("target_price")
    if stop is not None and ((side == "long" and px <= stop) or (side == "short" and px >= stop)):
        return ("stop_con_hueco" if px != stop else "stop"), px
    if target is not None and ((side == "long" and px >= target) or (side == "short" and px <= target)):
        return "objetivo", px
    if pos.get("max_hold_until") and now >= pos["max_hold_until"]:
        return "tiempo", px
    return None


def check_exit_bar(pos: dict, o: float, h: float, l: float, c: float) -> tuple[str, float] | None:
    """Salida dentro de una vela OHLC (simulación histórica). Supuesto conservador: si en la misma
    vela se tocan stop y objetivo, se asume que primero se tocó el stop."""
    side = pos["side"]
    stop, target, liq = pos.get("stop_price"), pos.get("target_price"), pos.get("liq_price")
    if side == "long":
        if stop is not None and o <= stop:
            return "stop_con_hueco", o
        if pos["market"] == "futures" and liq and l <= liq and (stop is None or liq >= stop):
            return "liquidacion", liq
        if stop is not None and l <= stop:
            return "stop", stop
        if pos["market"] == "futures" and liq and l <= liq:
            return "liquidacion", liq
        if target is not None and o >= target:
            return "objetivo", o
        if target is not None and h >= target:
            return "objetivo", target
    else:
        if stop is not None and o >= stop:
            return "stop_con_hueco", o
        if pos["market"] == "futures" and liq and h >= liq and (stop is None or liq <= stop):
            return "liquidacion", liq
        if stop is not None and h >= stop:
            return "stop", stop
        if pos["market"] == "futures" and liq and h >= liq:
            return "liquidacion", liq
        if target is not None and o <= target:
            return "objetivo", o
        if target is not None and l <= target:
            return "objetivo", target
    return None


def price_pnl(pos: dict, exit_price: float) -> float:
    """Resultado por movimiento de precio (antes de comisiones y funding)."""
    units = pos["qty"] * (pos.get("contract_size") or 1.0)
    diff = (exit_price - pos["entry_price"]) if pos["side"] == "long" else (pos["entry_price"] - exit_price)
    pnl = diff * units
    if pos["market"] == "futures":
        pnl = max(pnl, -pos["margin"])  # margen aislado: la pérdida por precio no excede el margen
    return pnl


def outcome_metrics(pos: dict, exit_price: float, exit_fee: float) -> dict:
    """Distingue movimiento del precio, resultado monetario y resultado sobre el margen."""
    sign = 1 if pos["side"] == "long" else -1
    move_pct = (exit_price / pos["entry_price"] - 1) * 100 * sign
    gross = price_pnl(pos, exit_price)
    net = gross - pos.get("entry_fee", 0) - exit_fee - pos.get("funding_paid", 0)
    capital_base = pos["margin"] if pos["market"] == "futures" else pos["notional"] + pos.get("entry_fee", 0)
    return {
        "price_move_pct": move_pct,
        "pnl_price_usdt": gross,
        "pnl_net_usdt": net,
        "pnl_on_margin_pct": (net / capital_base * 100) if capital_base else None,
        "capital_base": capital_base,
    }


def unrealized(pos: dict, bid: float, ask: float) -> float:
    px = bid if pos["side"] == "long" else ask
    return price_pnl(pos, px)

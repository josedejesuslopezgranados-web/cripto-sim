"""Métricas de desempeño con costos e incertidumbre (criterio 2 de la rúbrica)."""
from __future__ import annotations

import math

import numpy as np


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None]:
    """Intervalo de confianza de Wilson (95 %) para la tasa de acierto k/n."""
    if n <= 0:
        return None, None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def kelly(p: float, b: float) -> float:
    """Fracción de Kelly para acierto p y relación ganancia/pérdida neta b: f* = p − (1 − p)/b."""
    if b <= 0:
        return 0.0
    return p - (1 - p) / b


def breakeven_winrate(rr_net: float) -> float | None:
    """Acierto mínimo para no perder con una relación ganancia/pérdida neta rr_net: 1/(1 + RR)."""
    return 1 / (1 + rr_net) if rr_net and rr_net > 0 else None


def max_drawdown(equity) -> float:
    e = np.asarray(equity, float)
    if len(e) == 0:
        return 0.0
    peak = np.maximum.accumulate(e)
    return float(((e / peak) - 1).min() * 100)


def sharpe(equity, periods_per_year: int = 365) -> float | None:
    e = np.asarray(equity, float)
    if len(e) < 3:
        return None
    r = np.diff(e) / e[:-1]
    s = r.std(ddof=1)
    return float(r.mean() / s * math.sqrt(periods_per_year)) if s > 0 else None


def trade_metrics(trades: list[dict], equity=None, capital: float | None = None) -> dict:
    """trades: dicts con 'pnl' (neto de costos), 'ret' (rendimiento neto), opcional 'r' (múltiplo de riesgo) y 'costos'."""
    n = len(trades)
    pnl = np.array([t["pnl"] for t in trades], float) if n else np.zeros(0)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    k = int((pnl > 0).sum())
    lo, hi = wilson(k, n)
    avg_w = float(wins.mean()) if len(wins) else 0.0
    avg_l = float(-losses.mean()) if len(losses) else 0.0
    rr = avg_w / avg_l if avg_l > 0 else None
    pf = float(wins.sum() / -losses.sum()) if len(losses) and losses.sum() < 0 else (None if not len(wins) else math.inf)
    out = {"operaciones": n, "ganadoras": k, "win_rate": k / n if n else None, "win_rate_ic95": [lo, hi],
           "expectativa_usdt": float(pnl.mean()) if n else None,
           "expectativa_pct": float(np.mean([t["ret"] for t in trades]) * 100) if n else None,
           "expectativa_r": float(np.mean([t["r"] for t in trades if t.get("r") is not None])) if n and any(t.get("r") is not None for t in trades) else None,
           "profit_factor": pf if pf is None or math.isfinite(pf) else None, "rr_neto": rr,
           "acierto_equilibrio": breakeven_winrate(rr) if rr else None,
           "pnl_total": float(pnl.sum()), "costos_totales": float(sum(t.get("costos", 0.0) for t in trades)),
           "duracion_media_dias": float(np.mean([t["dias"] for t in trades])) if n and all("dias" in t for t in trades) else None}
    if equity is not None and len(equity):
        out["max_drawdown_pct"] = max_drawdown(equity)
        out["sharpe_anual"] = sharpe(equity)
        if capital:
            out["rendimiento_neto_pct"] = float((equity[-1] / capital - 1) * 100)
    out["supera_equilibrio"] = (lo is not None and out["acierto_equilibrio"] is not None and lo > out["acierto_equilibrio"])
    return out

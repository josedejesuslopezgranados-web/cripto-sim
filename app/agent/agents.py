"""Equipo de agentes con un rol cada uno y un coordinador que combina sus probabilidades con pesos (criterio 4).

- Agente técnico: RSI de Wilder, MACD, tendencia (SMA50/SMA200), posición frente al VWAP y bandas de Bollinger.
- Agente cuantitativo: el modelo aprobado en la práctica (LSTM/MLP/lineal). Su pronóstico de rendimiento se
  convierte en probabilidad de subida con P = Φ(pronóstico / RMSE de validación) y se recalibra con Platt si hay
  calibración guardada.
- Agente de sentimiento: régimen de BTC, amplitud del mercado e índice de miedo y codicia.
- Agente de riesgo: reglas deterministas; no vota, VETA. Su veto es vinculante.
- Coordinador: p = Σ wᵢ·pᵢ / Σ wᵢ. Con p ≥ umbral de compra propone comprar; con p < umbral de venta y posición
  propone vender (señal contraria). El LLM solo CONFIRMA o VETA esa propuesta; nunca la crea ni pone órdenes.
- Pesos: se auditan contra el PnL real de cada operación cerrada. Regla: acierto_i ← 0.9·acierto_i + 0.1·[el
  agente apuntó en la dirección del resultado]; peso_i = max(0.10, acierto_i − 0.40), normalizado. El piso 0.10
  evita que un agente desaparezca por una mala racha.
"""
from __future__ import annotations

import math

import numpy as np

AGENTS = ("tecnico", "cuantitativo", "sentimiento")
DEFAULT_WEIGHTS = {"tecnico": 1 / 3, "cuantitativo": 1 / 3, "sentimiento": 1 / 3}
FLOOR = 0.10


def _logit_p(score: float, k: float = 0.6) -> float:
    return 1 / (1 + math.exp(-k * score))


def _ok(x) -> bool:
    return x is not None and isinstance(x, (int, float, np.floating)) and math.isfinite(float(x))


def technical(P: dict, i: int) -> dict:
    c = P["close"][i]
    parts, s = [], 0.0
    rsi = P["rsi"][i]
    if _ok(rsi):
        v = 1.0 if rsi < 30 else -1.0 if rsi > 70 else (50 - rsi) / 40
        s += v
        parts.append(f"RSI Wilder {rsi:.1f} ({'sobreventa' if rsi < 30 else 'sobrecompra' if rsi > 70 else 'neutral'}) → {v:+.2f}")
    hst = P["macd_hist"][i]
    if _ok(hst):
        v = 1.0 if hst > 0 else -1.0
        s += v
        parts.append(f"MACD histograma {'positivo' if hst > 0 else 'negativo'} → {v:+.0f}")
    for n, w in (("sma50", 1.0), ("sma200", 1.0)):
        m = P[n][i]
        if _ok(m):
            v = w if c > m else -w
            s += v
            parts.append(f"cierre {'sobre' if c > m else 'bajo'} {n.upper()} → {v:+.0f}")
    vw = P["vwap"][i]
    if _ok(vw):
        v = 0.5 if c > vw else -0.5
        s += v
        parts.append(f"cierre {'sobre' if c > vw else 'bajo'} VWAP20 → {v:+.1f}")
    up, lo_ = P["bb_sup"][i], P["bb_inf"][i]
    if _ok(up) and _ok(lo_) and up > lo_:
        pb = (c - lo_) / (up - lo_)
        v = 0.5 if pb < 0.1 else -0.5 if pb > 0.9 else 0.0
        s += v
        parts.append(f"%B Bollinger {pb:.2f} → {v:+.1f}")
    return {"p": _logit_p(s), "puntaje": s, "evidencia": parts}


def quantitative(forecast: float | None, sigma: float | None, calib: dict | None = None) -> dict:
    if forecast is None or not _ok(forecast):
        return {"p": 0.5, "evidencia": ["sin pronóstico del modelo: neutral"]}
    sig = sigma if _ok(sigma) and sigma > 0 else 0.03
    z = forecast / sig
    p = 0.5 * (1 + math.erf(z / math.sqrt(2)))
    ev = [f"pronóstico {forecast * 100:+.3f} % / RMSE {sig * 100:.2f} % → z {z:+.2f} → Φ(z) {p:.3f}"]
    if calib and _ok(calib.get("a")) and _ok(calib.get("b")):
        p = 1 / (1 + math.exp(-(calib["a"] * z + calib["b"])))
        ev.append(f"recalibrado con Platt (a={calib['a']:.2f}, b={calib['b']:.2f}) → {p:.3f}")
    return {"p": float(min(0.95, max(0.05, p))), "evidencia": ev}


def sentiment(ctx: dict | None) -> dict:
    ctx = ctx or {}
    s, parts = 0.0, []
    reg = ctx.get("regimen_btc")
    if reg:
        v = {"alcista": 1.0, "bajista": -1.0}.get(reg, 0.0)
        s += v
        parts.append(f"régimen de BTC {reg} → {v:+.0f}")
    amp = ctx.get("amplitud_sobre_sma20")
    if _ok(amp):
        v = (amp - 0.5) * 2
        s += v
        parts.append(f"amplitud {amp * 100:.0f} % sobre SMA20 → {v:+.2f}")
    fg = (ctx.get("miedo_codicia") or {}).get("valor")
    if _ok(fg):
        v = 0.5 if fg < 25 else -0.5 if fg > 75 else 0.0  # contrario en los extremos
        s += v
        parts.append(f"miedo y codicia {fg} → {v:+.1f} (contrario en extremos)")
    if not parts:
        parts.append("sin datos de sentimiento: neutral")
    return {"p": _logit_p(s, 0.7), "puntaje": s, "evidencia": parts}


def coordinate(votes: dict[str, dict], weights: dict[str, float], has_position: bool, buy_thr: float, sell_thr: float) -> dict:
    w = {a: max(FLOOR, float(weights.get(a, 1 / 3))) for a in votes}
    tot = sum(w.values())
    p = sum(w[a] * votes[a]["p"] for a in votes) / tot
    side = "sube" if p >= 0.5 else "baja"
    agree = [a for a in votes if (votes[a]["p"] >= 0.5) == (p >= 0.5)]
    conflict = [a for a in votes if a not in agree and abs(votes[a]["p"] - 0.5) > 0.05]
    if not has_position and p >= buy_thr:
        action = "comprar"
    elif has_position and p < sell_thr:
        action = "vender"
    else:
        action = "mantener"
    return {"p": p, "accion": action, "lectura": side, "pesos": {a: w[a] / tot for a in w}, "acuerdos": agree, "conflictos": conflict,
            "formula": " + ".join(f"{w[a] / tot:.2f}·{votes[a]['p']:.3f}" for a in votes) + f" = {p:.3f}",
            "umbral_compra": buy_thr, "umbral_venta": sell_thr}


def update_weights(state: dict, votes_at_entry: dict[str, float], pnl: float, alpha: float = 0.1) -> dict:
    """Regla documentada: acierto EWM por agente contra el resultado real; peso = max(piso, acierto − 0.40)."""
    acc = dict(state.get("acierto") or {a: 0.5 for a in AGENTS})
    won = pnl > 0
    for a in AGENTS:
        if a in votes_at_entry:
            hit = (votes_at_entry[a] >= 0.5) == won
            acc[a] = (1 - alpha) * acc.get(a, 0.5) + alpha * (1.0 if hit else 0.0)
    raw = {a: max(FLOOR, acc[a] - 0.40) for a in AGENTS}
    tot = sum(raw.values())
    return {"acierto": acc, "pesos": {a: raw[a] / tot for a in AGENTS}, "operaciones": int(state.get("operaciones", 0)) + 1}


def fit_platt(z: np.ndarray, y: np.ndarray, iters: int = 500, lr: float = 0.5) -> dict:
    """Calibración de Platt: P(y=1) = σ(a·z + b), ajustada por descenso de gradiente (log-loss)."""
    a, b = 1.0, 0.0
    z, y = np.asarray(z, float), np.asarray(y, float)
    for _ in range(iters):
        q = 1 / (1 + np.exp(-(a * z + b)))
        g = q - y
        a -= lr * float(np.mean(g * z))
        b -= lr * float(np.mean(g))
    return {"a": a, "b": b}

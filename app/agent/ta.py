"""Indicadores técnicos de referencia (probados en tests/test_ta.py contra valores publicados y pandas).

Por qué cada uno:
- RSI de Wilder (14): sobrecompra/sobreventa con el suavizado ORIGINAL de Wilder (media exponencial con α = 1/14),
  no la media simple. Se usa como confirmación: no se compra un activo con RSI > 70 (agotamiento).
- MACD (12, 26, 9): diferencia de EMAs; el histograma positivo confirma impulso alcista.
- Bandas de Bollinger (20, 2σ poblacional): volatilidad y posición relativa del precio (%B).
- VWAP de 20 días: precio medio ponderado por volumen; cerrar sobre el VWAP indica que el comprador domina.
- ATR de Wilder (14): rango verdadero medio; fija la distancia del stop y del objetivo (SL/TP) en unidades de
  volatilidad del propio activo.
Todo se calcula solo con velas cerradas hasta la posición pedida (sin mirar el futuro).
"""
from __future__ import annotations

import numpy as np


def ema(x, n: int) -> np.ndarray:
    """EMA con α = 2/(n+1), iniciada con la media simple de los primeros n valores (como StockCharts)."""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    a = 2 / (n + 1)
    out[n - 1] = x[:n].mean()
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def wilder(x, n: int) -> np.ndarray:
    """Suavizado de Wilder: primera media simple de n valores y luego (prev·(n−1) + x)/n."""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    out[n - 1] = x[:n].mean()
    for i in range(n, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def rsi_wilder(close, n: int = 14) -> np.ndarray:
    c = np.asarray(close, float)
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    d = np.diff(c)
    g, l_ = wilder(np.maximum(d, 0), n), wilder(np.maximum(-d, 0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = g / l_
        r = np.where(l_ == 0, np.where(g == 0, 50.0, 100.0), 100 - 100 / (1 + rs))
    out[1:] = r
    return out


def macd(close, fast: int = 12, slow: int = 26, signal: int = 9):
    c = np.asarray(close, float)
    line = ema(c, fast) - ema(c, slow)
    sig = np.full(len(c), np.nan)
    ok = np.where(np.isfinite(line))[0]
    if len(ok) >= signal:
        sig[ok] = ema(line[ok], signal)
    return line, sig, line - sig


def bollinger(close, n: int = 20, k: float = 2.0):
    c = np.asarray(close, float)
    mid, up, lo = (np.full(len(c), np.nan) for _ in range(3))
    for i in range(n - 1, len(c)):
        w = c[i - n + 1: i + 1]
        m, s = w.mean(), w.std()  # σ poblacional, como la definición de Bollinger
        mid[i], up[i], lo[i] = m, m + k * s, m - k * s
    return mid, up, lo


def vwap(high, low, close, volume, n: int = 20) -> np.ndarray:
    """VWAP móvil de n velas con precio típico (H+L+C)/3."""
    tp = (np.asarray(high, float) + np.asarray(low, float) + np.asarray(close, float)) / 3
    v = np.asarray(volume, float)
    out = np.full(len(tp), np.nan)
    for i in range(n - 1, len(tp)):
        vs = v[i - n + 1: i + 1].sum()
        if vs > 0:
            out[i] = (tp[i - n + 1: i + 1] * v[i - n + 1: i + 1]).sum() / vs
    return out


def atr_wilder(high, low, close, n: int = 14) -> np.ndarray:
    h, lo, c = (np.asarray(a, float) for a in (high, low, close))
    tr = np.full(len(c), np.nan)
    tr[0] = h[0] - lo[0]
    tr[1:] = np.maximum(h[1:] - lo[1:], np.maximum(abs(h[1:] - c[:-1]), abs(lo[1:] - c[:-1])))
    return wilder(tr, n)


def sma(x, n: int) -> np.ndarray:
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def panel(velas: list[dict]) -> dict:
    """Todos los indicadores de una serie de velas diarias cerradas (arrays alineados con las velas)."""
    o = np.array([v["open"] for v in velas], float)
    h = np.array([v["high"] for v in velas], float)
    lo = np.array([v["low"] for v in velas], float)
    c = np.array([v["close"] for v in velas], float)
    vol = np.array([v.get("volume") or 0.0 for v in velas], float)
    m, s, hist = macd(c)
    bm, bu, bl = bollinger(c)
    return {"open": o, "high": h, "low": lo, "close": c, "volume": vol, "rsi": rsi_wilder(c), "macd": m, "macd_senal": s, "macd_hist": hist,
            "bb_mid": bm, "bb_sup": bu, "bb_inf": bl, "vwap": vwap(h, lo, c, vol), "atr": atr_wilder(h, lo, c),
            "sma20": sma(c, 20), "sma50": sma(c, 50), "sma200": sma(c, 200), "fechas": [v["fecha"] for v in velas]}

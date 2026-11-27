"""Variables de entrada calculadas SOLO con velas cerradas hasta el instante de la predicción.

Todas las ventanas son de longitud fija (medias simples, RSI de medias simples, ATR simple, mínimos y
máximos móviles), de modo que el valor en vivo y el valor en el histórico son idénticos para la misma
vela: no dependen de cuántas velas anteriores se hayan cargado. Las filas cuya ventana cruza un hueco
de datos se marcan inválidas: no se rellenan huecos.

Versión 2 (30 variables), en 6 familias:
  tendencia   rendimientos logarítmicos a 1, 3, 6, 12, 24, 48 y 96 velas (5 min … 8 h)
  volatilidad desviación de rendimientos 12/48, su cociente, rango alto-bajo, ATR relativo
  forma       cuerpo de la vela y mechas superior/inferior
  flujo       volumen z-score, nº de operaciones z-score (Binance), presión compradora (taker buy)
  posición    distancia a medias 20/50/100, cruce de medias 12/26, banda de Bollinger, posición en el
              rango de 48 velas, RSI 14
  calendario  hora del día y día de la semana (seno/coseno)
"""
from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

FEATURE_VERSION = 2
LOOKBACK = 110  # velas necesarias antes de la primera fila válida
FEATURE_NAMES = [
    "ret_1", "ret_3", "ret_6", "ret_12", "ret_24", "ret_48", "ret_96",
    "volat_12", "volat_48", "volat_cociente", "rango_hl", "atr14_rel",
    "cuerpo", "mecha_sup", "mecha_inf",
    "volumen_z48", "operaciones_z48", "presion_compra", "presion_compra_12",
    "dist_sma20", "dist_sma50", "dist_sma100", "cruce_sma12_26", "bollinger_z20", "pos_rango48", "rsi14",
    "hora_sin", "hora_cos", "dia_sin", "dia_cos",
]
FAMILIES = {
    "tendencia": ["ret_1", "ret_3", "ret_6", "ret_12", "ret_24", "ret_48", "ret_96"],
    "volatilidad": ["volat_12", "volat_48", "volat_cociente", "rango_hl", "atr14_rel"],
    "forma": ["cuerpo", "mecha_sup", "mecha_inf"],
    "flujo": ["volumen_z48", "operaciones_z48", "presion_compra", "presion_compra_12"],
    "posicion": ["dist_sma20", "dist_sma50", "dist_sma100", "cruce_sma12_26", "bollinger_z20", "pos_rango48", "rsi14"],
    "calendario": ["hora_sin", "hora_cos", "dia_sin", "dia_cos"],
}
CANDLE_COLS = ["open_time", "open", "high", "low", "close", "volume", "trades", "taker_buy"]


def _sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan, dtype=float)
    if len(x) >= n:
        cs = np.cumsum(np.insert(np.asarray(x, float), 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def _rolling_std(x: np.ndarray, n: int) -> np.ndarray:
    m = _sma(x, n)
    m2 = _sma(x * x, n)
    return np.sqrt(np.maximum(m2 - m * m, 0.0))


def _rolling(x: np.ndarray, n: int, fn) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = fn(sliding_window_view(x, n), axis=1)
    return out


def _z(x: np.ndarray, n: int) -> np.ndarray:
    return (x - _sma(x, n)) / (_rolling_std(x, n) + 1e-9)


def contiguous_run(times: np.ndarray, iv_ms: int) -> np.ndarray:
    """run[i] = cuántas velas consecutivas (sin hueco) terminan en i, incluida i."""
    run = np.ones(len(times), dtype=int)
    if len(times) > 1:
        brk = np.diff(times) != iv_ms
        idx = np.arange(len(times))
        last_break = np.maximum.accumulate(np.where(np.concatenate([[True], brk]), idx, 0))
        run = idx - last_break + 1
    return run


def atr_simple(h, l, c, n=14) -> np.ndarray:
    prev = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev), np.abs(l - prev)))
    tr[0] = h[0] - l[0]
    return _sma(tr, n)


def compute(candles: dict, iv_ms: int) -> tuple[np.ndarray, np.ndarray]:
    """candles: dict de arrays 'open_time','open','high','low','close','volume' y, si existen,
    'trades' y 'taker_buy' (Binance). Devuelve (X [n, f], valid [n] bool)."""
    t = np.asarray(candles["open_time"], dtype=np.int64)
    o = np.asarray(candles["open"], float)
    h = np.asarray(candles["high"], float)
    l = np.asarray(candles["low"], float)
    c = np.asarray(candles["close"], float)
    v = np.asarray(candles["volume"], float)
    n = len(c)
    X = np.full((n, len(FEATURE_NAMES)), np.nan)
    if n == 0:
        return X, np.zeros(0, bool)
    col = {name: j for j, name in enumerate(FEATURE_NAMES)}
    lc = np.log(c)
    r1 = np.concatenate([[0.0], np.diff(lc)])
    for k in (1, 3, 6, 12, 24, 48, 96):
        if n > k:
            X[k:, col[f"ret_{k}"]] = lc[k:] - lc[:-k]
    v12, v48 = _rolling_std(r1, 12), _rolling_std(r1, 48)
    X[:, col["volat_12"]] = v12
    X[:, col["volat_48"]] = v48
    X[:, col["volat_cociente"]] = np.log((v12 + 1e-9) / (v48 + 1e-9))
    X[:, col["rango_hl"]] = (h - l) / c
    X[:, col["atr14_rel"]] = atr_simple(h, l, c, 14) / c
    X[:, col["cuerpo"]] = (c - o) / c
    X[:, col["mecha_sup"]] = (h - np.maximum(o, c)) / c
    X[:, col["mecha_inf"]] = (np.minimum(o, c) - l) / c
    X[:, col["volumen_z48"]] = _z(np.log1p(v), 48)
    # Flujo de órdenes de Binance. Si una vela no lo trae (fuente sin ese dato) se usa el valor neutro 0.
    tr = np.asarray(candles.get("trades", np.full(n, np.nan)), float)
    tb = np.asarray(candles.get("taker_buy", np.full(n, np.nan)), float)
    has_tr = np.isfinite(tr)
    X[:, col["operaciones_z48"]] = np.where(has_tr, np.nan_to_num(_z(np.log1p(np.nan_to_num(tr)), 48)), 0.0)
    has_tb = np.isfinite(tb) & (v > 0)
    pc = np.where(has_tb, np.nan_to_num(tb) / np.where(v > 0, v, 1.0) - 0.5, 0.0)
    X[:, col["presion_compra"]] = pc
    X[:, col["presion_compra_12"]] = _sma(pc, 12)
    s20, s50, s100 = _sma(c, 20), _sma(c, 50), _sma(c, 100)
    X[:, col["dist_sma20"]] = c / s20 - 1
    X[:, col["dist_sma50"]] = c / s50 - 1
    X[:, col["dist_sma100"]] = c / s100 - 1
    X[:, col["cruce_sma12_26"]] = (_sma(c, 12) - _sma(c, 26)) / c
    X[:, col["bollinger_z20"]] = (c - s20) / (_rolling_std(c, 20) + 1e-12)
    lo48, hi48 = _rolling(l, 48, np.min), _rolling(h, 48, np.max)
    X[:, col["pos_rango48"]] = (c - lo48) / (hi48 - lo48 + 1e-12) - 0.5
    d = np.concatenate([[0.0], np.diff(c)])
    gain = _sma(np.maximum(d, 0), 14)
    loss = _sma(np.maximum(-d, 0), 14)
    X[:, col["rsi14"]] = (100 - 100 / (1 + gain / (loss + 1e-12))) / 100 - 0.5
    close_time = (t + iv_ms) / 1000.0
    hour = (close_time % 86400) / 3600.0
    X[:, col["hora_sin"]] = np.sin(2 * np.pi * hour / 24)
    X[:, col["hora_cos"]] = np.cos(2 * np.pi * hour / 24)
    dow = ((close_time // 86400) + 3) % 7  # 1970-01-01 fue jueves → 0 = lunes
    X[:, col["dia_sin"]] = np.sin(2 * np.pi * dow / 7)
    X[:, col["dia_cos"]] = np.cos(2 * np.pi * dow / 7)
    run = contiguous_run(t, iv_ms)
    valid = (run >= LOOKBACK) & np.all(np.isfinite(X), axis=1)
    return X, valid


def labels(candles: dict, iv_ms: int, horizon: int, threshold: float):
    """Eventos estimados: cierre a 'horizon' velas por encima de +threshold (sube) o por debajo de
    -threshold (baja). Solo válidos si existen las velas futuras sin huecos. Se usan para entrenar
    y para evaluar; NUNCA como entrada."""
    t = np.asarray(candles["open_time"], dtype=np.int64)
    c = np.asarray(candles["close"], float)
    n = len(c)
    y_up = np.zeros(n, dtype=float)
    y_dn = np.zeros(n, dtype=float)
    ok = np.zeros(n, dtype=bool)
    if n > horizon:
        fwd = c[horizon:] / c[:-horizon] - 1
        y_up[:-horizon] = (fwd > threshold).astype(float)
        y_dn[:-horizon] = (fwd < -threshold).astype(float)
        cont = (t[horizon:] - t[:-horizon]) == horizon * iv_ms
        ok[:-horizon] = cont
    return y_up, y_dn, ok


def rows_to_arrays(rows: list[dict]) -> dict:
    out = {}
    for k in CANDLE_COLS:
        if k == "open_time":
            out[k] = np.array([r[k] for r in rows], dtype=np.int64)
        elif k in ("trades", "taker_buy"):
            out[k] = np.array([np.nan if r.get(k) is None else r[k] for r in rows], dtype=float)
        else:
            out[k] = np.array([r[k] for r in rows], dtype=float)
    return out

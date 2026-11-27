"""Más información para el agente: contexto de mercado, historial del modelo y tamaño de posición por volatilidad.

Todo se calcula SOLO con velas cerradas hasta la vela de la decisión (sin mirar el futuro). Estos datos se
entregan al LLM y a la interfaz; las reglas de riesgo deterministas siguen decidiendo. Los textos externos
(índice de miedo y codicia) se tratan como datos, nunca como instrucciones.
"""
from __future__ import annotations

import json
import math
import time

import httpx
import numpy as np


def _r(x, n=6):
    return round(float(x), n) if x is not None and math.isfinite(float(x)) else None


def extended(velas: list[dict], i: int | None = None) -> dict:
    """Indicadores ampliados de un activo con historia hasta la vela i (incluida)."""
    i = len(velas) - 1 if i is None else i
    v = velas[: i + 1]
    c = np.array([x["close"] for x in v], float)
    h = np.array([x["high"] for x in v], float)
    lo = np.array([x["low"] for x in v], float)
    vol = np.array([x.get("volume") or 0.0 for x in v], float)
    out: dict = {}
    for n in (1, 7, 30, 90):
        out[f"rend_{n}d"] = _r(c[-1] / c[-1 - n] - 1) if len(c) > n else None
    for n in (50, 200):
        out[f"dist_sma{n}"] = _r(c[-1] / c[-n:].mean() - 1) if len(c) >= n else None
    if len(c) >= 200:
        out["tendencia_larga"] = "alcista" if c[-50:].mean() > c[-200:].mean() else "bajista"
    if len(c) >= 90:
        out["caida_desde_max_90d"] = _r(c[-1] / c[-90:].max() - 1)
    if len(c) >= 15:
        tr = np.maximum(h[1:] - lo[1:], np.maximum(abs(h[1:] - c[:-1]), abs(lo[1:] - c[:-1])))
        out["atr14_pct"] = _r(tr[-14:].mean() / c[-1])
    if len(vol) >= 21 and vol[-21:-1].mean() > 0:
        out["volumen_relativo_20d"] = _r(vol[-1] / vol[-21:-1].mean(), 3)
    if len(c) >= 120:
        r = np.diff(np.log(c))
        v20 = np.array([r[k - 20:k].std(ddof=1) for k in range(20, len(r) + 1)])
        out["percentil_volatilidad_1a"] = _r((v20[-365:] <= v20[-1]).mean(), 3)
        out["regimen_volatilidad"] = "alta" if out["percentil_volatilidad_1a"] > 0.8 else "baja" if out["percentil_volatilidad_1a"] < 0.2 else "normal"
    return out


def closes(db, source: str, symbol: str, limit: int = 260) -> np.ndarray:
    rows = db.query("SELECT close FROM agent_candles WHERE source=? AND symbol=? ORDER BY fecha DESC LIMIT ?", (source, symbol, limit))
    return np.array([r["close"] for r in rows][::-1], float)


def daily_vol(db, source: str, symbol: str, n: int = 20) -> float | None:
    c = closes(db, source, symbol, n + 1)
    if len(c) < n + 1 or (c <= 0).any():
        return None
    s = float(np.diff(np.log(c)).std(ddof=1))
    return s if s > 0 else None


def vol_weights(db, source: str, symbols: list[str], cap: float = 2.0) -> dict[str, float]:
    """Pesos inversos a la volatilidad (suman 1). Sin datos: reparto igual. Cada peso se limita a `cap` veces
    el reparto igual, para no concentrar la cartera en un solo activo."""
    n = max(1, len(symbols))
    vols = {s: daily_vol(db, source, s) for s in symbols}
    known = {s: v for s, v in vols.items() if v}
    if len(known) < 2:
        return {s: 1 / n for s in symbols}
    med = float(np.median(list(known.values())))
    inv = {s: 1 / (vols[s] or med) for s in symbols}
    top, w, free = cap / n, {}, dict(inv)
    left = 1.0
    while free:  # reparto con tope: lo que excede el tope se redistribuye entre los demás
        tot = sum(free.values())
        over = {s for s, x in free.items() if left * x / tot > top}
        if not over:
            w.update({s: left * x / tot for s, x in free.items()})
            break
        for s in over:
            w[s] = top
            free.pop(s)
        left = 1.0 - sum(w.values())
    return w


def market(db, source: str, symbols: list[str], fng: dict | None = None) -> dict:
    """Contexto de todo el mercado: régimen de BTC, amplitud de los activos vigilados y miedo/codicia."""
    out: dict = {}
    b = closes(db, source, "BTCUSDT", 260)
    if len(b) >= 200:
        out["btc_rend_30d"] = _r(b[-1] / b[-31] - 1)
        out["btc_dist_sma200"] = _r(b[-1] / b[-200:].mean() - 1)
        out["regimen_btc"] = "alcista" if b[-1] > b[-200:].mean() and b[-50:].mean() > b[-200:].mean() else \
            "bajista" if b[-1] < b[-200:].mean() and b[-50:].mean() < b[-200:].mean() else "lateral"
    up20 = up200 = n = 0
    for s in symbols:
        c = closes(db, source, s, 200)
        if len(c) >= 20:
            n += 1
            up20 += c[-1] > c[-20:].mean()
            up200 += len(c) >= 200 and c[-1] > c.mean()
    if n:
        out["amplitud_sobre_sma20"] = _r(up20 / n, 3)
        out["amplitud_sobre_sma200"] = _r(up200 / n, 3)
        out["activos_medidos"] = n
    if fng:
        out["miedo_codicia"] = fng
    return out


class FearGreed:
    """Índice público de miedo y codicia de cripto (alternative.me), con caché de 1 hora. Si falla, None."""
    URL = "https://api.alternative.me/fng/?limit=1"

    def __init__(self, transport: httpx.BaseTransport | None = None, clock=time.time):
        self.transport, self.clock = transport, clock
        self._v, self._t = None, -1e18

    def get(self) -> dict | None:
        if self.clock() - self._t < 3600:
            return self._v
        self._t = self.clock()
        try:
            with httpx.Client(timeout=6, transport=self.transport) as h:
                d = h.get(self.URL).json()["data"][0]
            val = int(d["value"])
            self._v = {"valor": val, "clasificacion": str(d.get("value_classification", ""))[:40], "fuente": "alternative.me"}
        except Exception:  # noqa: BLE001
            self._v = None
        return self._v


def track_record(db, symbol: str) -> dict | None:
    """Historial del modelo aprobado de este activo (de su práctica) y de las decisiones recientes del agente."""
    r = db.one("SELECT data FROM agent_reports WHERE kind='practica' AND symbol=? ORDER BY id DESC LIMIT 1", (symbol,))
    out: dict = {}
    if r:
        d = json.loads(r["data"])
        sim = d.get("simulacion_TE") or {}
        e, bh = sim.get("estrategia") or {}, sim.get("comprar_y_mantener") or {}
        cfg = d.get("configuracion_congelada") or {}
        mf = d.get("metricas_finales") or {}
        chosen = next((v for k, v in mf.items() if "elegido" in k), {}) or {}
        out["practica"] = {"modelo": cfg.get("modelo"), "regla": cfg.get("regla"),
                           "rend_prueba_pct": _r(e.get("rendimiento_neto_pct"), 2), "rend_comprar_mantener_pct": _r(bh.get("rendimiento_neto_pct"), 2),
                           "drawdown_prueba_pct": _r(e.get("max_drawdown_pct"), 2), "win_rate_prueba": _r(e.get("win_rate"), 3),
                           "precision_direccional_prueba": _r((chosen.get("TE") or {}).get("precision_direccional"), 3)}
    rows = db.query("SELECT fecha, accion_final, pronostico FROM agent_cycles WHERE run_id='live' AND symbol=? AND status='completado' "
                    "ORDER BY fecha DESC LIMIT 5", (symbol,))
    if rows:
        out["decisiones_recientes"] = [{"fecha": x["fecha"], "accion": x["accion_final"], "pronostico": _r(x["pronostico"])} for x in rows]
    return out or None

"""Políticas de decisión.

1) RulesPolicy — ESTRATEGIA DE REGLAS de referencia, transparente: cruce de medias simples con
   filtro de precio y stops/objetivos por ATR. Sirve para comprobar el sistema, no promete ganancias.
2) NeuralPolicy — usa las probabilidades calibradas de un modelo versionado. Si no hay modelo
   activo, no emite probabilidades: el sistema lo reporta como 'modelo no preparado'.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import features as F


@dataclass
class Signal:
    direction: str               # 'long' | 'short' | 'flat'
    strength: float
    entry: bool                  # si la señal habilita una entrada en esta vela
    stop_dist: float | None      # distancia de stop en precio
    target_dist: float | None
    policy: str
    model_version: int | None = None
    details: dict = field(default_factory=dict)
    prediction: dict | None = None


def _sma_last(x: np.ndarray, n: int, idx: int) -> float:
    if idx + 1 < n:
        return float("nan")
    return float(np.mean(x[idx + 1 - n: idx + 1]))


def window_contiguous(times, idx: int, n: int) -> bool:
    """True si las últimas n velas hasta idx no tienen huecos."""
    if idx + 1 < n or n < 2:
        return idx + 1 >= n
    w = np.asarray(times[idx + 1 - n: idx + 1], dtype=np.int64)
    d = np.diff(w)
    return bool(np.all(d == d[0]) and d[0] > 0)


def atr_at(h, l, c, idx: int, n: int) -> float:
    """ATR simple de n velas que terminan en idx (solo usa velas <= idx)."""
    if idx + 1 < n:
        return float("nan")
    s = idx - n + 1
    hh, ll = h[s: idx + 1], l[s: idx + 1]
    prev = c[s - 1: idx] if s > 0 else np.concatenate([[c[0]], c[:idx]])
    tr = np.maximum(hh - ll, np.maximum(np.abs(hh - prev), np.abs(ll - prev)))
    if s == 0:
        tr[0] = hh[0] - ll[0]
    return float(tr.mean())


class RulesPolicy:
    name = "rules"
    label = "Estrategia de reglas (cruce de medias simples + ATR)"

    def __init__(self, cfg: dict):
        self.fast = int(cfg.get("ma_fast", 12))
        self.slow = int(cfg.get("ma_slow", 48))
        self.atr_n = int(cfg.get("atr_period", 14))
        self.stop_atr = float(cfg.get("stop_atr", 1.5))
        self.target_atr = float(cfg.get("target_atr", 2.5))

    def min_bars(self) -> int:
        return max(self.slow, self.atr_n) + 2

    def _direction(self, c: np.ndarray, idx: int) -> tuple[str, float, float]:
        f, s = _sma_last(c, self.fast, idx), _sma_last(c, self.slow, idx)
        if not np.isfinite(f) or not np.isfinite(s):
            return "flat", f, s
        if f > s and c[idx] > f:
            return "long", f, s
        if f < s and c[idx] < f:
            return "short", f, s
        return "flat", f, s

    def evaluate(self, arr: dict, idx: int, market: str) -> Signal | None:
        c, h, l = arr["close"], arr["high"], arr["low"]
        if idx + 1 < self.min_bars():
            return None
        if not window_contiguous(arr["open_time"], idx, self.min_bars()):
            return None  # hay un hueco reciente: no se decide con datos incompletos
        d_now, f, s = self._direction(c, idx)
        d_prev, _, _ = self._direction(c, idx - 1)
        if market == "spot" and d_now == "short":
            d_now = "flat"  # en spot no hay cortos
        if market == "spot" and d_prev == "short":
            d_prev = "flat"
        atr = atr_at(h, l, c, idx, self.atr_n)
        strength = float((f - s) / atr) if atr and np.isfinite(f) else 0.0
        return Signal(
            direction=d_now, strength=strength, entry=(d_now != "flat" and d_now != d_prev),
            stop_dist=float(self.stop_atr * atr), target_dist=float(self.target_atr * atr),
            policy=self.name,
            details={"sma_rapida": f, "sma_lenta": s, "atr": float(atr), "cierre": float(c[idx]),
                     "direccion_previa": d_prev, "regla": f"SMA{self.fast} vs SMA{self.slow}"},
        )


class NeuralPolicy:
    name = "neural"

    def __init__(self, model, cfg_strategy: dict, cfg_model: dict):
        self.model = model
        tuned = (model.meta or {}).get("politica") or {}
        self.p_enter = float(cfg_model.get("p_enter", 0.55))
        self.p_margin = float(cfg_model.get("p_margin", 0.10))
        if tuned.get("origen") == "ajustado en validación" and not cfg_model.get("_grid"):
            self.p_enter, self.p_margin = float(tuned["p_enter"]), float(tuned["p_margin"])
        self.stop_atr = float(cfg_strategy.get("stop_atr", 1.5))
        self.target_atr = float(cfg_strategy.get("target_atr", 2.5))
        from .nn import MODEL_LABELS
        self.label = f"{MODEL_LABELS.get(getattr(model, 'kind', ''), 'Red neuronal')} v{model.version}"

    def min_bars(self) -> int:
        return F.LOOKBACK + 1

    def evaluate(self, arr: dict, idx: int, market: str, X=None, valid=None) -> Signal | None:
        if X is None:
            iv = int(arr["open_time"][1] - arr["open_time"][0])
            X, valid = F.compute(arr, iv)
        if idx >= len(valid) or not valid[idx]:
            return None
        # Predicción por lotes: se calcula una vez para toda la matriz X y se reutiliza (mismo resultado
        # que fila a fila; acelera mucho los bosques y el boosting en simulaciones históricas).
        cache = self.__dict__.setdefault("_pcache", {})
        hit = cache.get(id(X))
        if hit is None or hit[0] is not X:
            if len(cache) >= 8:
                cache.clear()
            hit = cache[id(X)] = (X, self.model.predict_proba(X))
        p = hit[1][idx]
        p_up, p_dn = float(p[0]), float(p[1])
        direction = "flat"
        if p_up >= self.p_enter and p_up - p_dn >= self.p_margin:
            direction = "long"
        elif market == "futures" and p_dn >= self.p_enter and p_dn - p_up >= self.p_margin:
            direction = "short"
        c, h, l = arr["close"], arr["high"], arr["low"]
        atr = atr_at(h, l, c, idx, 14)
        return Signal(
            direction=direction, strength=p_up - p_dn, entry=direction != "flat",
            stop_dist=float(self.stop_atr * atr), target_dist=float(self.target_atr * atr),
            policy=self.name, model_version=self.model.version,
            details={"p_sube": p_up, "p_baja": p_dn, "umbral_entrada": self.p_enter,
                     "margen_minimo": self.p_margin, "atr": float(atr),
                     "evento": f"cierre a {self.model.horizon} velas > ±{self.model.threshold*100:.2f}%"},
            prediction={"p_up": p_up, "p_down": p_dn, "features": X[idx].tolist(),
                        "horizon_bars": self.model.horizon, "threshold": self.model.threshold},
        )

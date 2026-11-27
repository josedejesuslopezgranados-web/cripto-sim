"""Modelo predictivo del agente según el protocolo de la práctica (capítulos 7–11).

Objetivo:   y_t = P_{t+1} / P_t − 1   (rendimiento del día siguiente, emitido al cierre de t)
Entradas:   los 20 rendimientos diarios más recientes hasta t (rezagos) y, en la versión con indicadores,
            distancia a la SMA de 20 cierres (P_t / SMA20_t − 1) y volatilidad de 20 rendimientos
            (desviación estándar muestral, ddof=1, sin anualizar). Todo con historia disponible hasta t.
Partición:  70 % TR / 15 % VA / 15 % TE por FECHA OBJETIVO (nunca aleatoria). Escalador ajustado solo con TR.
Selección:  modelo y umbral δ con VA; TE se evalúa una vez con la configuración congelada.
Regla:      mantener posición comprada si pronóstico > δ y cierre > SMA20; si no, efectivo.

La práctica completa (app/agent/practice.py) entrena MLP y LSTM, elige con VA y exporta el modelo aprobado con
su contrato de variables (versión 1) y escalador; el agente lo carga y lo evalúa con numpy. Si un activo aún no
tiene modelo aprobado, el agente entrena una versión rápida (regresión lineal y MLP) con el mismo protocolo.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

CONTRACT_VERSION = 1
WINDOW = 20
DELTAS = [0.0005, 0.001, 0.002, 0.003, 0.005]  # umbrales positivos predefinidos (se elige uno con VA)


class ModelError(Exception):
    pass


# ================================================================ variables
def returns(close: np.ndarray) -> np.ndarray:
    r = np.full(len(close), np.nan)
    r[1:] = close[1:] / close[:-1] - 1
    return r


def build_features(velas: list[dict], with_indicators: bool = True, window: int = WINDOW) -> dict:
    """Devuelve matrices para MLP (plana) y LSTM (secuencia) + objetivo y fechas.
    Fila t válida si: 20 rendimientos consecutivos sin hueco de calendario y SMA20 completa."""
    c = np.array([v["close"] for v in velas], float)
    t = np.array([v["open_time"] for v in velas], np.int64)
    n = len(c)
    if n < window + 2:
        raise ModelError(f"Ventanas insuficientes: hay {n} velas y se necesitan al menos {window + 2}")
    r = returns(c)
    contig = np.zeros(n, bool)
    contig[1:] = np.diff(t) == 86_400_000
    r[~contig] = np.nan  # un rendimiento que cruza un hueco no es válido (no se rellena)
    sma = np.full(n, np.nan)
    vol = np.full(n, np.nan)
    for i in range(window - 1, n):
        sma[i] = c[i - window + 1: i + 1].mean()
    for i in range(window, n):
        w = r[i - window + 1: i + 1]
        if np.all(np.isfinite(w)):
            vol[i] = w.std(ddof=1)
    dist = c / sma - 1
    # lags[i, k] = r_{i-k}
    lags = np.full((n, window), np.nan)
    for k in range(window):
        lags[k:, k] = r[: n - k]
    names = [f"r_t-{k}" if k else "r_t" for k in range(window)]
    flat = lags
    step_feats = [r]
    step_names = ["rend"]
    if with_indicators:
        flat = np.column_stack([lags, dist, vol])
        names = names + ["dist_sma20", "vol20"]
        step_feats = [r, dist, vol]
        step_names = ["rend", "dist_sma20", "vol20"]
    seq = np.full((n, window, len(step_feats)), np.nan)
    for i in range(window - 1, n):
        for j, f in enumerate(step_feats):
            seq[i, :, j] = f[i - window + 1: i + 1]
    y = np.full(n, np.nan)
    y[:-1] = c[1:] / c[:-1] - 1
    y[:-1][~contig[1:]] = np.nan
    valid_x = np.all(np.isfinite(flat), axis=1) & np.all(np.isfinite(seq.reshape(n, -1)), axis=1)
    return {"X": flat, "S": seq, "y": y, "valid_x": valid_x, "valid_y": np.isfinite(y), "names": names, "step_names": step_names,
            "fechas": [v["fecha"] for v in velas], "close": c, "open": np.array([v["open"] for v in velas], float),
            "sma20": sma, "dist": dist, "vol": vol, "open_time": t}


def split_by_target(fb: dict, tr=0.70, va=0.15) -> dict:
    idx = np.where(fb["valid_x"] & fb["valid_y"])[0]
    if len(idx) < 60:
        raise ModelError(f"Muy pocos ejemplos válidos ({len(idx)}) para separar TR/VA/TE")
    n = len(idx)
    a, b = int(n * tr), int(n * (tr + va))
    parts = {"TR": idx[:a], "VA": idx[a:b], "TE": idx[b:]}
    f = fb["fechas"]
    tgt = lambda i: f[i + 1]  # fecha objetivo = día siguiente
    info = {k: {"n": int(len(v)), "emision_desde": f[v[0]], "emision_hasta": f[v[-1]], "objetivo_desde": tgt(v[0]), "objetivo_hasta": tgt(v[-1])}
            for k, v in parts.items()}
    assert tgt(parts["TR"][-1]) < tgt(parts["VA"][0]) and tgt(parts["VA"][-1]) < tgt(parts["TE"][0]), "solapamiento temporal"
    return {"idx": parts, "info": info}


class Scaler:
    def __init__(self, mean=None, std=None):
        self.mean, self.std = (np.asarray(mean) if mean is not None else None), (np.asarray(std) if std is not None else None)

    def fit(self, X):
        self.mean = X.mean(axis=0)
        self.std = X.std(axis=0) + 1e-12
        return self

    def transform(self, X):
        return (X - self.mean) / self.std


# ================================================================ métricas y simulación
def metrics(y, p) -> dict:
    """error = estimado − real. Precisión direccional: aciertos de signo excluyendo los casos con real = 0 o
    estimado = 0 (sin dirección); si el denominador queda en cero, la métrica es no definida (None)."""
    e = p - y
    nz = (y != 0) & (p != 0)
    return {"n": int(len(y)), "mae": float(np.mean(np.abs(e))), "rmse": float(np.sqrt(np.mean(e ** 2))),
            "precision_direccional": float(np.mean(np.sign(p[nz]) == np.sign(y[nz]))) if nz.any() else None,
            "ceros_excluidos": int((~nz).sum())}


def simulate(fb: dict, idx: np.ndarray, forecast: np.ndarray, delta: float, capital: float, cost: float,
             use_filter: bool = True) -> dict:
    """Señal emitida al cierre de t → ejecución a la apertura de t+1 (posición 100 % o 0 %, sin corto ni
    apalancamiento). Patrimonio valorado al cierre. Costo por compra y por venta sobre el monto negociado.
    Al final se liquida al último cierre con su costo. idx: filas de emisión consecutivas del periodo."""
    c, o, sma, f = fb["close"], fb["open"], fb["sma20"], fb["fechas"]
    cash, qty, costs, trades, curve, entry_val = capital, 0.0, 0.0, [], [], None
    rows = []
    for k, i in enumerate(idx):
        if i + 1 >= len(c):
            break
        sig = bool(forecast[k] > delta and (c[i] > sma[i] if use_filter else True))
        px = o[i + 1]
        if sig and qty == 0:
            fee = cash * cost / (1 + cost)
            qty = (cash - fee) / px
            costs += fee
            entry_val, cash = cash, 0.0
            trades.append({"compra": f[i + 1], "precio_compra": px})
        elif not sig and qty > 0:
            gross = qty * px
            fee = gross * cost
            cash, qty = gross - fee, 0.0
            costs += fee
            trades[-1].update({"venta": f[i + 1], "precio_venta": px, "neto": cash - entry_val})
        eq = cash + qty * c[i + 1]
        curve.append(eq)
        rows.append({"fecha": f[i + 1], "precio_ejecucion": px, "senal": "comprar" if sig else "efectivo", "posicion": qty,
                     "efectivo": cash, "costos_acumulados": costs, "patrimonio": eq})
    if qty > 0:
        last_i = min(idx[-1] + 1, len(c) - 1)
        gross = qty * c[last_i]
        fee = gross * cost
        cash, qty = gross - fee, 0.0
        costs += fee
        trades[-1].update({"venta": f[last_i] + " (liquidación al cierre)", "precio_venta": c[last_i], "neto": cash - entry_val})
        if curve:
            curve[-1] = cash
            rows[-1]["patrimonio"] = cash
    eqs = np.array(curve) if curve else np.array([capital])
    peak = np.maximum.accumulate(eqs)
    closed = [t for t in trades if "neto" in t]
    return {"patrimonio_final": float(eqs[-1]), "rendimiento_neto_pct": float((eqs[-1] / capital - 1) * 100),
            "max_drawdown_pct": float(((eqs - peak) / peak).min() * 100), "operaciones": len(closed),
            "win_rate": (sum(1 for t in closed if t["neto"] > 0) / len(closed)) if closed else None,
            "costos_totales": float(costs), "curva": eqs.tolist(), "filas": rows, "operaciones_detalle": trades}


def buy_and_hold(fb: dict, idx: np.ndarray, capital: float, cost: float) -> dict:
    return simulate(fb, idx, np.full(len(idx), 1.0), -1.0, capital, cost, use_filter=False)


def choose_delta(fb, idx_va, f_va, capital=100_000.0, cost=0.001) -> dict:
    tabla = []
    for d in DELTAS:
        s = simulate(fb, idx_va, f_va, d, capital, cost)
        tabla.append({"delta": d, "rendimiento_neto_pct": s["rendimiento_neto_pct"], "max_drawdown_pct": s["max_drawdown_pct"], "operaciones": s["operaciones"]})
    best = max(tabla, key=lambda x: (round(x["rendimiento_neto_pct"], 9), x["max_drawdown_pct"]))
    return {"delta": best["delta"], "tabla": tabla, "criterio": "mayor rendimiento neto en VA; empate → menor drawdown"}


# ================================================================ modelos
class LinearModel:
    kind = "lineal"

    def fit(self, X, y):
        A = np.column_stack([X, np.ones(len(X))])
        self.w, *_ = np.linalg.lstsq(A, y, rcond=None)
        return self

    def predict(self, X):
        return np.column_stack([X, np.ones(len(X))]) @ self.w


class RegMLP:
    """MLP de regresión (MSE) en numpy, ReLU, Adam, parada temprana con VA restaurando los mejores pesos."""
    kind = "mlp"

    def __init__(self, sizes, seed=0):
        rng = np.random.default_rng(seed)
        self.sizes = list(sizes)
        self.W = [rng.normal(0, np.sqrt(2.0 / a), (a, b)) for a, b in zip(sizes[:-1], sizes[1:])]
        self.b = [np.zeros(b) for b in sizes[1:]]

    def forward(self, X, keep=False):
        acts, h = [X], X
        for k in range(len(self.W)):
            z = h @ self.W[k] + self.b[k]
            h = np.maximum(z, 0) if k < len(self.W) - 1 else z
            acts.append(h)
        return (h, acts) if keep else h

    def predict(self, X):
        return self.forward(X)[:, 0]

    def fit(self, X, y, Xv, yv, epochs=300, lr=1e-3, batch=64, patience=25, l2=1e-4, seed=0, y_scale=1.0):
        rng = np.random.default_rng(seed)
        Y, Yv = (y / y_scale)[:, None], (yv / y_scale)[:, None]
        ps = self.W + self.b
        m = [np.zeros_like(p) for p in ps]
        v = [np.zeros_like(p) for p in ps]
        step, best, best_state, wait, hist = 0, np.inf, None, 0, []
        for ep in range(epochs):
            idx = rng.permutation(len(X))
            for s in range(0, len(X), batch):
                bi = idx[s: s + batch]
                out, acts = self.forward(X[bi], keep=True)
                delta = 2 * (out - Y[bi]) / len(bi)
                gW, gb = [None] * len(self.W), [None] * len(self.W)
                for k in range(len(self.W) - 1, -1, -1):
                    gW[k] = acts[k].T @ delta + l2 * self.W[k]
                    gb[k] = delta.sum(0)
                    if k > 0:
                        delta = (delta @ self.W[k].T) * (acts[k] > 0)
                step += 1
                for i, (p, g) in enumerate(zip(self.W + self.b, gW + gb)):
                    m[i] = 0.9 * m[i] + 0.1 * g
                    v[i] = 0.999 * v[i] + 0.001 * g * g
                    p -= lr * (m[i] / (1 - 0.9 ** step)) / (np.sqrt(v[i] / (1 - 0.999 ** step)) + 1e-8)
            tr = float(np.mean((self.forward(X) - Y) ** 2))
            va = float(np.mean((self.forward(Xv) - Yv) ** 2))
            if not (math.isfinite(tr) and math.isfinite(va)):
                raise ModelError("Pérdida no finita: revisa escalas, datos e hiperparámetros")
            hist.append({"epoca": ep + 1, "perdida_tr": tr, "perdida_va": va})
            if va < best - 1e-9:
                best, wait, best_state = va, 0, ([w.copy() for w in self.W], [b.copy() for b in self.b], ep + 1)
            else:
                wait += 1
                if wait >= patience:
                    break
        self.W, self.b, best_ep = best_state
        self.y_scale = y_scale
        self.W[-1] = self.W[-1] * y_scale
        self.b[-1] = self.b[-1] * y_scale
        return {"historial": hist, "mejor_epoca": best_ep}

    def n_params(self):
        return int(sum(w.size + b.size for w, b in zip(self.W, self.b)))


class ExportedModel:
    """Modelo aprobado y exportado (MLP, LSTM, lineal o cero; pesos con formato Keras) evaluado con numpy."""

    def __init__(self, contract: dict, arrays: dict):
        self.c, self.a = contract, arrays
        self.kind = contract["tipo"]

    @staticmethod
    def _act(name, z):
        return {"relu": lambda x: np.maximum(x, 0), "tanh": np.tanh, "linear": lambda x: x, "sigmoid": lambda x: 1 / (1 + np.exp(-x))}[name](z)

    def predict(self, X=None, S=None):
        if self.kind == "lstm":
            sp = self.c["lstm"]
            k, rk, b = self.a[sp["kernel"]], self.a[sp["recurrent"]], self.a[sp["bias"]]
            u = rk.shape[0]
            hs = np.zeros((len(S), u))
            cs = np.zeros((len(S), u))
            sig = lambda x: 1 / (1 + np.exp(-x))
            for t in range(S.shape[1]):
                z = S[:, t, :] @ k + hs @ rk + b
                i, f, g, o = sig(z[:, :u]), sig(z[:, u:2 * u]), np.tanh(z[:, 2 * u:3 * u]), sig(z[:, 3 * u:])
                cs = f * cs + i * g
                hs = o * np.tanh(cs)
            h = hs
        else:
            h = X
        for layer in self.c["densas"]:
            h = self._act(layer["activacion"], h @ self.a[layer["W"]] + self.a[layer["b"]])
        return h[:, 0] * float(self.c.get("escala_objetivo", 1.0))


# ================================================================ entrenamiento local / carga
def models_dir(data_dir: Path, symbol: str) -> Path:
    return Path(data_dir) / "agente_modelos" / symbol


def load_exported(data_dir: Path, symbol: str):
    d = models_dir(data_dir, symbol)
    cf = d / "contrato.json"
    if not cf.exists():
        return None
    c = json.loads(cf.read_text(encoding="utf-8"))
    if int(c.get("version_contrato", 0)) != CONTRACT_VERSION:
        raise ModelError(f"El contrato de variables del modelo de {symbol} es v{c.get('version_contrato')} y el agente usa v{CONTRACT_VERSION}")
    arrays = dict(np.load(d / c.get("pesos", "pesos.npz")))
    return c, ExportedModel(c, arrays)


def predict_rows(model, scaler, fb, rows, contract=None):
    if isinstance(model, ExportedModel):
        ci = bool(contract.get("con_indicadores", True))
        if model.kind == "lstm":
            S = fb["S"][rows] if ci else fb["S"][rows][:, :, :1]
            Ss = (S - np.asarray(contract["escalador_secuencia"]["media"])) / np.asarray(contract["escalador_secuencia"]["desv"])
            return model.predict(S=Ss)
        X = fb["X"][rows] if ci else fb["X"][rows][:, :WINDOW]
        return model.predict(X=(X - np.asarray(contract["escalador"]["media"])) / np.asarray(contract["escalador"]["desv"]))
    return model.predict(scaler.transform(fb["X"][rows]))


def train_local(fb: dict, seed: int = 42, capital=100_000.0, cost=0.001) -> dict:
    """Versión CPU del protocolo para cualquier activo: cero, lineal y MLP (3 configuraciones), elección con VA."""
    sp = split_by_target(fb)
    I = sp["idx"]
    sc = Scaler().fit(fb["X"][I["TR"]])
    Xtr, Xva = sc.transform(fb["X"][I["TR"]]), sc.transform(fb["X"][I["VA"]])
    ytr, yva = fb["y"][I["TR"]], fb["y"][I["VA"]]
    exps = [{"modelo": "cero", "config": "-", "TR": metrics(ytr, np.zeros_like(ytr)), "VA": metrics(yva, np.zeros_like(yva))}]
    lin = LinearModel().fit(Xtr, ytr)
    exps.append({"modelo": "lineal", "config": "MCO", "TR": metrics(ytr, lin.predict(Xtr)), "VA": metrics(yva, lin.predict(Xva))})
    cands = {"cero": None, "lineal": lin}
    ys = float(np.std(ytr)) or 1.0
    best_mlp, best_rmse = None, np.inf
    for hid, lr in (([32, 16], 1e-3), ([64, 32], 1e-3), ([32, 16], 3e-4)):
        m = RegMLP([Xtr.shape[1], *hid, 1], seed=seed)
        info = m.fit(Xtr, ytr, Xva, yva, lr=lr, seed=seed, y_scale=ys)
        e = {"modelo": "mlp", "config": f"{'-'.join(map(str, hid))} lr={lr}", "parametros": m.n_params(), "mejor_epoca": info["mejor_epoca"],
             "TR": metrics(ytr, m.predict(Xtr)), "VA": metrics(yva, m.predict(Xva)), "historial": info["historial"][-120:]}
        exps.append(e)
        if e["VA"]["rmse"] < best_rmse:
            best_rmse, best_mlp = e["VA"]["rmse"], m
    cands["mlp"] = best_mlp
    va_rmse = {"cero": exps[0]["VA"]["rmse"], "lineal": exps[1]["VA"]["rmse"], "mlp": best_rmse}
    chosen = min(va_rmse, key=va_rmse.get)
    model = cands[chosen]
    pred = (lambda rows: np.zeros(len(rows))) if model is None else (lambda rows: model.predict(sc.transform(fb["X"][rows])))
    dsel = choose_delta(fb, I["VA"], pred(I["VA"]), capital, cost)
    te_pred = pred(I["TE"])
    te = {"metricas": metrics(fb["y"][I["TE"]], te_pred),
          "lineal": metrics(fb["y"][I["TE"]], lin.predict(sc.transform(fb["X"][I["TE"]]))),
          "cero": metrics(fb["y"][I["TE"]], np.zeros(len(I["TE"]))),
          "simulacion": {k: v for k, v in simulate(fb, I["TE"], te_pred, dsel["delta"], capital, cost).items() if k not in ("filas", "curva", "operaciones_detalle")},
          "comprar_y_mantener": {k: v for k, v in buy_and_hold(fb, I["TE"], capital, cost).items() if k not in ("filas", "curva", "operaciones_detalle")}}
    return {"modelo": model, "escalador": sc, "elegido": chosen, "experimentos": exps, "particion": sp["info"], "delta": dsel, "TE": te,
            "origen": "entrenamiento rápido del agente en CPU (lineal y MLP); ejecuta la Práctica para aprobar MLP/LSTM con el protocolo completo"}

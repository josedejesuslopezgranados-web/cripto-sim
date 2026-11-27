"""Modelos de predicción para velas de criptomonedas.

Entradas: las variables de features.FEATURE_NAMES (solo información pasada).
Salidas: dos probabilidades independientes para el horizonte H:
  p_sube = P(cierre[t+H] / cierre[t] - 1 > +umbral)
  p_baja = P(cierre[t+H] / cierre[t] - 1 < -umbral)

Familia de modelos ("zoológico"), todos con la misma entrada estandarizada y calibración Platt
ajustada en VALIDACIÓN (nunca en prueba):
  logistica          regresión logística (referencia simple)
  red_profunda       conjunto (ensemble) de redes multicapa tanh con dropout, p. ej. 30-64-32-16-2,
                     entrenadas con semillas distintas; se promedian sus logits
  bosque_aleatorio   RandomForest de scikit-learn (un bosque por evento)
  gradient_boosting  HistGradientBoosting de scikit-learn (un modelo por evento)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------- métricas
def log_loss(y, p, eps=1e-7):
    p = np.clip(p, eps, 1 - eps)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier(y, p):
    return float(np.mean((p - y) ** 2))


def auc(y, p):
    y = np.asarray(y)
    pos, neg = int(y.sum()), int(len(y) - y.sum())
    if pos == 0 or neg == 0:
        return None
    order = np.argsort(p, kind="mergesort")
    ranks = np.empty(len(p))
    sp = np.asarray(p)[order]
    i = 0
    r = np.arange(1, len(p) + 1, dtype=float)
    while i < len(sp):  # rangos promedio para empates
        j = i
        while j + 1 < len(sp) and sp[j + 1] == sp[i]:
            j += 1
        r[i: j + 1] = (i + j + 2) / 2
        i = j + 1
    ranks[order] = r
    return float((ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def ece(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    tot = 0.0
    for a, b in zip(edges[:-1], edges[1:]):
        m = (p >= a) & (p < b if b < 1 else p <= b)
        if m.any():
            tot += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(tot)


def metric_block(y, p):
    return {"n": int(len(y)), "prevalencia": float(np.mean(y)) if len(y) else None,
            "log_loss": log_loss(y, p), "brier": brier(y, p), "auc": auc(y, p), "ece": ece(y, p)}


# ---------------------------------------------------------------- red
def _sig(z):
    return 1 / (1 + np.exp(-np.clip(z, -40, 40)))


def _logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


MODEL_LABELS = {
    "logistica": "Regresión logística",
    "red_profunda": "Red neuronal profunda (ensemble)",
    "bosque_aleatorio": "Bosque aleatorio",
    "gradient_boosting": "Gradient boosting",
}


class MLP:
    def __init__(self, sizes: list[int], seed: int = 0):
        rng = np.random.default_rng(seed)
        self.sizes = list(sizes)
        self.W, self.b = [], []
        for a, b in zip(sizes[:-1], sizes[1:]):
            self.W.append(rng.normal(0, np.sqrt(1.0 / a), (a, b)))
            self.b.append(np.zeros(b))

    def forward(self, X, keep=False, dropout=0.0, rng=None):
        acts, masks = [X], []
        h = X
        for k in range(len(self.W)):
            z = h @ self.W[k] + self.b[k]
            if k < len(self.W) - 1:
                h = np.tanh(z)
                if dropout > 0 and rng is not None:
                    m = (rng.random(h.shape) >= dropout) / (1 - dropout)
                    h = h * m
                    masks.append(m)
                else:
                    masks.append(None)
            else:
                h = z
            acts.append(h)
        if keep:
            return h, acts, masks
        return h

    def fit(self, X, Y, Xv, Yv, epochs=150, lr=3e-3, l2=1e-4, batch=256, patience=15, seed=0,
            progress=None, dropout=0.0, label="red"):
        rng = np.random.default_rng(seed)
        m = [np.zeros_like(p) for p in self.W + self.b]
        v = [np.zeros_like(p) for p in self.W + self.b]
        b1, b2, step = 0.9, 0.999, 0
        best, best_state, wait, hist = np.inf, None, 0, []
        L = len(self.W)
        for ep in range(epochs):
            idx = rng.permutation(len(X))
            for s in range(0, len(X), batch):
                bi = idx[s: s + batch]
                out, acts, masks = self.forward(X[bi], keep=True, dropout=dropout, rng=rng)
                delta = (_sig(out) - Y[bi]) / (len(bi) * Y.shape[1])
                gW, gb = [None] * L, [None] * L
                for k in range(L - 1, -1, -1):
                    gW[k] = acts[k].T @ delta + l2 * self.W[k]
                    gb[k] = delta.sum(0)
                    if k > 0:
                        back = delta @ self.W[k].T
                        mk = masks[k - 1]
                        if mk is not None:  # acts[k] ya incluye la máscara: tanh' = 1 - tanh²
                            pre = acts[k] / np.where(mk == 0, 1, mk)
                            delta = back * mk * (1 - pre ** 2)
                        else:
                            delta = back * (1 - acts[k] ** 2)
                params = self.W + self.b
                grads = gW + gb
                step += 1
                for i, (p, g) in enumerate(zip(params, grads)):
                    m[i] = b1 * m[i] + (1 - b1) * g
                    v[i] = b2 * v[i] + (1 - b2) * g * g
                    mh = m[i] / (1 - b1 ** step)
                    vh = v[i] / (1 - b2 ** step)
                    p -= lr * mh / (np.sqrt(vh) + 1e-8)
            tr = self.loss(X, Y)
            va = self.loss(Xv, Yv)
            hist.append({"epoca": ep + 1, "perdida_entrenamiento": tr, "perdida_validacion": va})
            if progress and ep % 5 == 0:
                progress(f"{label}: época {ep + 1}/{epochs} pérdida val {va:.4f}")
            if va < best - 1e-6:
                best, wait = va, 0
                best_state = ([w.copy() for w in self.W], [b.copy() for b in self.b], ep + 1)
            else:
                wait += 1
                if wait >= patience:
                    break
        if best_state:
            self.W, self.b, best_ep = best_state[0], best_state[1], best_state[2]
        else:
            best_ep = len(hist)
        return {"historial": hist, "mejor_epoca": best_ep, "perdida_val_min": float(best)}

    def loss(self, X, Y):
        p = _sig(self.forward(X))
        return float(np.mean([log_loss(Y[:, j], p[:, j]) for j in range(Y.shape[1])]))

    def n_params(self) -> int:
        return int(sum(w.size for w in self.W) + sum(b.size for b in self.b))


def fit_platt(logits: np.ndarray, y: np.ndarray, iters: int = 50) -> tuple[float, float]:
    """Calibración Platt (a*logit + b) por Newton con pequeña regularización."""
    a, b = 1.0, 0.0
    for _ in range(iters):
        p = _sig(a * logits + b)
        g_a = np.mean((p - y) * logits) + 1e-4 * (a - 1)
        g_b = np.mean(p - y)
        w = p * (1 - p)
        h_aa = np.mean(w * logits * logits) + 1e-4
        h_ab = np.mean(w * logits)
        h_bb = np.mean(w) + 1e-6
        det = h_aa * h_bb - h_ab * h_ab
        if det <= 1e-12:
            break
        da = (h_bb * g_a - h_ab * g_b) / det
        db = (h_aa * g_b - h_ab * g_a) / det
        a, b = a - da, b - db
        if abs(da) + abs(db) < 1e-8:
            break
    return float(a), float(b)


class NeuralModel:
    """Modelo versionado: estandarizador + predictor + calibradores, todo ajustado sin datos de prueba.

    kind = 'logistica' | 'red_profunda' (nets = conjunto de redes) | 'bosque_aleatorio' |
    'gradient_boosting' (sk = un estimador de scikit-learn por evento).
    viz = (red, platt) que se dibuja en la vista 3D con activaciones reales; si el modelo que decide
    no es una red, se dibuja la red profunda entrenada con los mismos datos y se indica."""

    def __init__(self, nets, mean, std, platt, meta: dict, sk=None, viz=None, kind=None):
        if isinstance(nets, MLP):
            nets = [nets]
        self.nets = list(nets or [])
        self.sk = sk
        self.mean, self.std, self.platt, self.meta = np.asarray(mean), np.asarray(std), [tuple(p) for p in platt], meta
        self.kind = kind or meta.get("arquitectura_elegida") or ("logistica" if self.nets and len(self.nets[0].sizes) == 2 else "red_profunda")
        self.viz = viz or ((self.nets[0], self.platt) if self.nets else None)
        self.version = meta.get("version")
        self.horizon = meta["horizon_bars"]
        self.threshold = meta["event_threshold"]

    @property
    def mlp(self) -> MLP | None:
        return self.viz[0] if self.viz else None

    def standardize(self, X):
        return np.clip((np.nan_to_num(X) - self.mean) / self.std, -6, 6)

    def logits(self, X):
        Z = self.standardize(X)
        if self.sk is not None:
            return np.column_stack([_logit(e.predict_proba(Z)[:, 1]) for e in self.sk])
        return np.mean([n.forward(Z) for n in self.nets], axis=0)

    def predict_proba(self, X):
        z = self.logits(np.atleast_2d(X))
        out = np.empty_like(z)
        for j, (a, b) in enumerate(self.platt):
            out[:, j] = _sig(a * z[:, j] + b)
        return out

    def activations(self, x_row) -> dict:
        x = np.asarray(x_row, float).reshape(1, -1)
        res = {"entrada_cruda": list(map(float, x.ravel())), "modelo_que_decide": self.kind,
               "probabilidades_modelo": [float(p) for p in self.predict_proba(x)[0]]}
        if self.viz:
            net, vplatt = self.viz
            out, acts, _ = net.forward(self.standardize(x), keep=True)
            res["capas"] = [a[0].tolist() for a in acts]
            res["probabilidades_calibradas"] = [float(_sig(a * out[0, j] + b)) for j, (a, b) in enumerate(vplatt)]
            res["red_dibujada"] = ("la misma red que decide" if self.kind in ("logistica", "red_profunda")
                                   else "red profunda de referencia (decide " + MODEL_LABELS.get(self.kind, self.kind) + ")")
        return res

    def describe(self) -> dict:
        d = {"tipo": self.kind, "nombre": MODEL_LABELS.get(self.kind, self.kind)}
        if self.nets:
            d.update({"redes": len(self.nets), "capas": self.nets[0].sizes, "parametros": sum(n.n_params() for n in self.nets)})
        if self.sk is not None:
            e = self.sk[0]
            d["estimador"] = type(e).__name__
            d["hiperparametros"] = {k: v for k, v in e.get_params().items()
                                    if k in ("n_estimators", "max_depth", "min_samples_leaf", "max_iter", "learning_rate",
                                             "max_leaf_nodes", "l2_regularization", "max_features")}
        return d

    def save(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays = {"mean": self.mean, "std": self.std, "platt": np.array(self.platt)}
        for k, net in enumerate(self.nets):
            for i, (w, b) in enumerate(zip(net.W, net.b)):
                arrays[f"n{k}_W{i}"], arrays[f"n{k}_b{i}"] = w, b
        viz_sizes = None
        if self.viz and (not self.nets or self.viz[0] is not self.nets[0]):
            net, vplatt = self.viz
            viz_sizes = net.sizes
            arrays["viz_platt"] = np.array(vplatt)
            for i, (w, b) in enumerate(zip(net.W, net.b)):
                arrays[f"viz_W{i}"], arrays[f"viz_b{i}"] = w, b
        np.savez(path.with_suffix(".npz"), **arrays)
        if self.sk is not None:
            import joblib
            joblib.dump(self.sk, path.with_suffix(".skl"))
        path.with_suffix(".json").write_text(json.dumps(
            {**self.meta, "kind": self.kind, "net_sizes": [n.sizes for n in self.nets], "viz_sizes": viz_sizes,
             "sizes": self.nets[0].sizes if self.nets else viz_sizes}, indent=2))

    @staticmethod
    def load(path: Path, version: int | None = None) -> "NeuralModel":
        path = Path(path)
        meta = json.loads(path.with_suffix(".json").read_text())
        z = np.load(path.with_suffix(".npz"))

        def net_from(prefix, sizes):
            n = MLP(sizes)
            n.W = [z[f"{prefix}W{i}"] for i in range(len(sizes) - 1)]
            n.b = [z[f"{prefix}b{i}"] for i in range(len(sizes) - 1)]
            return n

        if "net_sizes" in meta:
            nets = [net_from(f"n{k}_", s) for k, s in enumerate(meta["net_sizes"])]
        else:  # formato v1: una sola red
            nets = [net_from("", meta["sizes"])]
        sk = None
        if path.with_suffix(".skl").exists():
            import joblib
            sk = joblib.load(path.with_suffix(".skl"))
        platt = [tuple(r) for r in z["platt"]]
        viz = None
        if meta.get("viz_sizes"):
            viz = (net_from("viz_", meta["viz_sizes"]), [tuple(r) for r in z["viz_platt"]])
        if version is not None:
            meta["version"] = version
        return NeuralModel(nets, z["mean"], z["std"], platt, meta, sk=sk, viz=viz, kind=meta.get("kind"))

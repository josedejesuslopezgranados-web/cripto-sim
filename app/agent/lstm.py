"""LSTM de regresión en numpy (una capa + densa lineal), entrenada con retropropagación en el tiempo.

Mismo formato de pesos que Keras (kernel [variables, 4u], recurrent_kernel [u, 4u], bias [4u], compuertas
en orden i, f, c, o), de modo que el modelo se exporta con el mismo contrato que usa el agente.
Entrada: ejemplos × pasos temporales × variables (se verifica la forma antes de entrenar).
"""
from __future__ import annotations

import math

import numpy as np

from .model import ModelError


def check_shape(S: np.ndarray, steps: int, feats: int, what: str = "entrada LSTM"):
    if S.ndim != 3 or S.shape[1] != steps or S.shape[2] != feats:
        raise ModelError(f"Forma incorrecta en {what}: se esperaba (ejemplos, {steps}, {feats}) y se recibió {tuple(S.shape)}")
    if S.shape[0] == 0:
        raise ModelError(f"{what}: conjunto vacío")
    if not np.all(np.isfinite(S)):
        raise ModelError(f"{what}: contiene valores no finitos")


def _sig(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40, 40)))


class LSTMReg:
    kind = "lstm"

    def __init__(self, n_in: int, units: int, seed: int = 0):
        rng = np.random.default_rng(seed)
        lim = math.sqrt(6 / (n_in + 4 * units))
        self.K = rng.uniform(-lim, lim, (n_in, 4 * units))
        q, _ = np.linalg.qr(rng.normal(size=(4 * units, units)))
        self.R = q.T[:units, :4 * units] if q.shape[0] >= 4 * units else rng.normal(0, 1 / math.sqrt(units), (units, 4 * units))
        self.b = np.zeros(4 * units)
        self.b[units:2 * units] = 1.0  # sesgo de olvido inicial = 1 (como Keras)
        self.Wd = rng.normal(0, math.sqrt(1 / units), (units, 1))
        self.bd = np.zeros(1)
        self.u, self.n_in = units, n_in

    def params(self):
        return [self.K, self.R, self.b, self.Wd, self.bd]

    def n_params(self):
        return int(sum(p.size for p in self.params()))

    def forward(self, S, keep=False):
        n, T, _ = S.shape
        u = self.u
        h = np.zeros((n, u))
        c = np.zeros((n, u))
        cache = []
        for t in range(T):
            z = S[:, t, :] @ self.K + h @ self.R + self.b
            i, f, g, o = _sig(z[:, :u]), _sig(z[:, u:2 * u]), np.tanh(z[:, 2 * u:3 * u]), _sig(z[:, 3 * u:])
            c_new = f * c + i * g
            tc = np.tanh(c_new)
            h_new = o * tc
            if keep:
                cache.append((S[:, t, :], h, c, i, f, g, o, tc))
            h, c = h_new, c_new
        out = h @ self.Wd + self.bd
        return (out, h, cache) if keep else out

    def predict(self, S):
        return self.forward(S)[:, 0]

    def grads(self, S, Y):
        out, hT, cache = self.forward(S, keep=True)
        n = len(S)
        dout = 2 * (out - Y) / n
        gWd = hT.T @ dout
        gbd = dout.sum(0)
        dh = dout @ self.Wd.T
        dc = np.zeros_like(dh)
        gK, gR, gb = np.zeros_like(self.K), np.zeros_like(self.R), np.zeros_like(self.b)
        for x, h_prev, c_prev, i, f, g, o, tc in reversed(cache):
            do = dh * tc
            dct = dc + dh * o * (1 - tc ** 2)
            di, dg, df = dct * g, dct * i, dct * c_prev
            dz = np.concatenate([di * i * (1 - i), df * f * (1 - f), dg * (1 - g ** 2), do * o * (1 - o)], axis=1)
            gK += x.T @ dz
            gR += h_prev.T @ dz
            gb += dz.sum(0)
            dh = dz @ self.R.T
            dc = dct * f
        return [gK, gR, gb, gWd, gbd], float(np.mean((out - Y) ** 2))

    def fit(self, S, y, Sv, yv, epochs=200, lr=1e-3, batch=64, patience=20, l2=1e-5, seed=0, y_scale=1.0, clip=1.0):
        check_shape(S, S.shape[1], self.n_in, "entrenamiento LSTM")
        check_shape(Sv, S.shape[1], self.n_in, "validación LSTM")
        rng = np.random.default_rng(seed)
        Y, Yv = (y / y_scale)[:, None], (yv / y_scale)[:, None]
        m = [np.zeros_like(p) for p in self.params()]
        v = [np.zeros_like(p) for p in self.params()]
        step, best, best_state, wait, hist = 0, np.inf, None, 0, []
        for ep in range(epochs):
            idx = rng.permutation(len(S))
            for s in range(0, len(S), batch):
                bi = idx[s: s + batch]
                g, _ = self.grads(S[bi], Y[bi])
                g[0] += l2 * self.K
                g[1] += l2 * self.R
                norm = math.sqrt(sum(float((x ** 2).sum()) for x in g))
                if norm > clip:
                    g = [x * (clip / norm) for x in g]
                step += 1
                for k, (p, gk) in enumerate(zip(self.params(), g)):
                    m[k] = 0.9 * m[k] + 0.1 * gk
                    v[k] = 0.999 * v[k] + 0.001 * gk * gk
                    p -= lr * (m[k] / (1 - 0.9 ** step)) / (np.sqrt(v[k] / (1 - 0.999 ** step)) + 1e-8)
            tr = float(np.mean((self.forward(S) - Y) ** 2))
            va = float(np.mean((self.forward(Sv) - Yv) ** 2))
            if not (math.isfinite(tr) and math.isfinite(va)):
                raise ModelError("Pérdida no finita en la LSTM: revisa escalas, datos e hiperparámetros")
            hist.append({"epoca": ep + 1, "perdida_tr": tr, "perdida_va": va})
            if va < best - 1e-9:
                best, wait, best_state = va, 0, [p.copy() for p in self.params()] + [ep + 1]
            else:
                wait += 1
                if wait >= patience:
                    break
        self.K, self.R, self.b, self.Wd, self.bd, best_ep = best_state
        self.Wd = self.Wd * y_scale  # la escala del objetivo queda dentro de la capa densa
        self.bd = self.bd * y_scale
        return {"historial": hist, "mejor_epoca": best_ep}
